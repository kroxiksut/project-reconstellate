from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPageSize, QPainter, QPdfWriter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsView,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance
from reconstellate_core.raster import PixelPoint, ProfileSectionSide, RasterRegionRole
from reconstellate_core.serialization import (
    raster_digitisation_run_from_dict,
    raster_profile_candidate_from_dict,
)
from reconstellate_core.sources import SourceAvailability
from reconstellate_core.units import LengthUnit
from reconstellate_desktop import source_profile_workspace as workspace_module
from reconstellate_desktop.qt_source_adapters import qt_source_adapters
from reconstellate_desktop.shell.project_session import ProjectSessionToken
from reconstellate_desktop.shell.selection import SelectionContext, SelectionKind, SelectionStore
from reconstellate_desktop.source_profile_workspace import (
    CanvasLayerId,
    CanvasLayerRegistry,
    CanvasLayerState,
    CanvasViewportState,
    RasterCoordinateAdapter,
    SourceCanvas,
    SourceProfileWorkspace,
)
from reconstellate_services.automatic_raster_digitisation import (
    PreparedRasterDigitisation,
    RasterDigitisationCapability,
    RasterDigitisationDecodeError,
    RasterDigitisationUnavailableError,
    RasterParameterKind,
    RasterParameterSpec,
)
from reconstellate_services.source_workspace import (
    CandidateReviewStatus,
    SourcePageWorkspaceService,
)
from reconstellate_storage.migrations import apply_migrations
from reconstellate_storage.repositories import SQLiteSourceDocumentRepository

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    instance = QApplication.instance()
    if not isinstance(instance, QApplication):
        instance = QApplication([])
    return instance


def write_png(path: Path) -> None:
    image = QImage(120, 80, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(path), cast(bytes, "PNG"))


def write_two_page_pdf(path: Path) -> None:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QSizeF(200.0, 300.0), QPageSize.Unit.Point))
    painter = QPainter(writer)
    painter.drawLine(10, 10, 100, 200)
    assert writer.newPage()
    painter.drawEllipse(30, 30, 80, 160)
    painter.end()


def make_workspace(
    digitisation_port: Any = None,
    background_runner: Any = None,
    project_session_token: ProjectSessionToken | None = None,
) -> tuple[
    sqlite3.Connection,
    SQLiteSourceDocumentRepository,
    SourcePageWorkspaceService,
    SourceProfileWorkspace,
]:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    repository = SQLiteSourceDocumentRepository(connection)
    service = SourcePageWorkspaceService(repository, qt_source_adapters())
    return (
        connection,
        repository,
        service,
        SourceProfileWorkspace(
            service,
            digitisation_port=digitisation_port,
            background_runner=background_runner,
            project_session_token=project_session_token,
        ),
    )


def load_fixture(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeDigitisationPort:
    def __init__(self, outcome: str = "completed", *, fail_persistence: bool = False) -> None:
        self.outcome = outcome
        self.fail_persistence = fail_persistence
        self.prepared_snapshots = []
        self.persisted: list[PreparedRasterDigitisation] = []

    def capability(self) -> RasterDigitisationCapability:
        return RasterDigitisationCapability(
            "backend",
            "1.0.0",
            (
                RasterParameterSpec(
                    "cleanup",
                    "Cleanup",
                    "Remove isolated noise.",
                    RasterParameterKind.BOOLEAN,
                    True,
                    advanced=True,
                ),
                RasterParameterSpec(
                    "threshold",
                    "Threshold",
                    "Binary threshold.",
                    RasterParameterKind.INTEGER,
                    127,
                    0,
                    255,
                ),
            ),
        )

    def prepare(
        self, snapshot, report=None, cancellation_requested=None
    ) -> PreparedRasterDigitisation:
        self.prepared_snapshots.append(snapshot)
        if report is not None:
            report("test-stage", "raster.test", 1, 2)
        if self.outcome == "failed":
            raise RuntimeError("backend exploded")
        if self.outcome == "decode_failed":
            raise RasterDigitisationDecodeError("encoded bytes are invalid")
        if self.outcome == "unavailable":
            raise RasterDigitisationUnavailableError("OpenCV is not installed")
        if self.outcome == "source_unavailable":
            raise FileNotFoundError("source file disappeared")
        if self.outcome == "no_candidates":
            run = raster_digitisation_run_from_dict(
                load_fixture("raster_digitisation_run_no_candidates_v1.json")
            )
            run = replace(run, provenance=replace(run.provenance, parameters=snapshot.parameters))
            return PreparedRasterDigitisation(
                snapshot,
                run,
                (),
                diagnostics=("No connected contour met the minimum length.",),
            )
        if self.outcome == "ambiguous":
            run = raster_digitisation_run_from_dict(
                load_fixture("raster_digitisation_run_ambiguous_v1.json")
            )
            run = replace(run, provenance=replace(run.provenance, parameters=snapshot.parameters))
            candidates = (
                raster_profile_candidate_from_dict(
                    load_fixture("raster_profile_candidate_v1.json")
                ),
                raster_profile_candidate_from_dict(
                    load_fixture("raster_profile_candidate_rank2_v1.json")
                ),
            )
            return PreparedRasterDigitisation(snapshot, run, candidates, ambiguous=True)
        run = raster_digitisation_run_from_dict(load_fixture("raster_digitisation_run_v1.json"))
        run = replace(run, provenance=replace(run.provenance, parameters=snapshot.parameters))
        candidate = raster_profile_candidate_from_dict(
            load_fixture("raster_profile_candidate_v1.json")
        )
        return PreparedRasterDigitisation(snapshot, run, (candidate,))

    def persist(self, prepared: PreparedRasterDigitisation) -> None:
        if self.fail_persistence:
            raise OSError("database unavailable")
        self.persisted.append(prepared)


class DeferredRunner:
    def __init__(self) -> None:
        self.pending = []
        self.cancelled: list[str] = []

    def submit(self, key, operation, succeeded, failed) -> None:
        if key.startswith("digitisation-"):
            self.pending.append((key, operation, succeeded, failed))
            return
        try:
            result = operation()
        except Exception as error:
            failed(error)
        else:
            succeeded(result)

    def submit_with_progress(
        self,
        key,
        _owner_project_id,
        _owner_entity_id,
        operation,
        progressed,
        succeeded,
        failed,
    ) -> None:
        class Control:
            def __init__(self, runner) -> None:
                self._runner = runner

            def report(self, _stage, _message, _current=None, _total=None):
                return None

            def cancellation_requested(self) -> bool:
                return key in self._runner.cancelled

        self.submit(key, lambda: operation(Control(self)), succeeded, failed)

    def cancel(self, key: str) -> None:
        self.cancelled.append(key)

    def snapshot(self, _key: str):
        return None

    def finish(self) -> None:
        assert self.pending
        _key, operation, succeeded, failed = self.pending.pop(0)
        try:
            result = operation()
        except Exception as error:
            failed(error)
        else:
            succeeded(result)

    def finish_all(self) -> None:
        while self.pending:
            self.finish()


def prepare_digitisation_widget(tmp_path, port, runner=None, project_session_token=None):
    path = tmp_path / "digitisation.png"
    write_png(path)
    connection, repository, service, widget = make_workspace(port, runner, project_session_token)
    source = widget.register_path(path, (0,))
    assert source is not None
    page = service.list_pages(source.id)[0]
    region = service.create_region(
        page.id,
        RasterRegionRole.PROFILE,
        PixelPoint(5.0, 5.0),
        PixelPoint(110.0, 70.0),
        "Profile for digitisation",
    )
    service.define_axis(
        region,
        PixelPoint(55.0, 10.0),
        PixelPoint(55.0, 65.0),
        ProfileSectionSide.RIGHT,
        Provenance("manual.axis", "test", parent_ids=(region.revision_id,)),
    )
    widget.open_source(source.id)
    widget._select_region(region.region_id)  # noqa: SLF001
    pixel_index = widget._digitisation_mode.findData("pixel-only")  # noqa: SLF001
    widget._digitisation_mode.setCurrentIndex(pixel_index)  # noqa: SLF001
    widget._apply_digitisation_mode()  # noqa: SLF001
    return connection, repository, service, widget, source, page, region


def test_raster_coordinate_adapter_round_trips_and_clamps_authoritative_pixels() -> None:
    adapter = RasterCoordinateAdapter(1000.0, 500.0, 500.0, 250.0)

    scene = adapter.image_to_scene(PixelPoint(250.25, 125.75))
    restored = adapter.scene_to_image(scene)

    assert scene == QPointF(125.125, 62.875)
    assert restored.x == pytest.approx(250.25)
    assert restored.y == pytest.approx(125.75)
    assert adapter.scene_to_image(QPointF(-5.0, 300.0), clamp=True) == PixelPoint(0.0, 500.0)
    with pytest.raises(ValueError, match="dimensions"):
        RasterCoordinateAdapter(0.0, 1.0, 1.0, 1.0)


def test_canvas_layer_registry_has_deterministic_order_and_validated_state() -> None:
    layers = CanvasLayerRegistry()

    assert tuple(state.layer_id for state in layers.ordered()) == (
        CanvasLayerId.RASTER,
        CanvasLayerId.REGION,
        CanvasLayerId.AXIS,
        CanvasLayerId.CALIBRATION,
        CanvasLayerId.CANDIDATE,
    )
    assert layers.update(CanvasLayerId.REGION, opacity=0.4, visible=False) == CanvasLayerState(
        CanvasLayerId.REGION,
        30.0,
        visible=False,
        opacity=0.4,
        selectable=True,
    )
    with pytest.raises(ValueError, match="opacity"):
        layers.update(CanvasLayerId.RASTER, opacity=1.1)


def test_canvas_viewport_commands_bound_scale_and_restore_previous_view(tmp_path) -> None:
    path = tmp_path / "canvas.png"
    write_png(path)
    canvas = SourceCanvas()
    canvas.resize(400, 300)
    try:
        canvas.set_page(path.read_bytes(), 120, 80)
        canvas.actual_size()
        assert canvas.current_scale == pytest.approx(1.0)

        canvas.fit_selection(QRectF(10.0, 10.0, 20.0, 20.0))
        assert canvas.current_scale > 1.0
        canvas.previous_view()
        assert canvas.current_scale == pytest.approx(1.0)

        canvas.restore_viewport(CanvasViewportState(1000.0, 60.0, 40.0))
        assert canvas.current_scale == pytest.approx(SourceCanvas.MAX_SCALE)
        canvas.restore_viewport(CanvasViewportState(0.001, 60.0, 40.0))
        assert canvas.current_scale == pytest.approx(SourceCanvas.MIN_SCALE)

        QTest.keyPress(canvas, workspace_module.Qt.Key.Key_Space)
        assert canvas.dragMode() is QGraphicsView.DragMode.ScrollHandDrag
        QTest.keyRelease(canvas, workspace_module.Qt.Key.Key_Space)
    finally:
        canvas.deleteLater()


def test_roi_creation_preview_is_clamped_and_escape_cancels_without_emitting(tmp_path) -> None:
    path = tmp_path / "canvas.png"
    write_png(path)
    canvas = SourceCanvas()
    requested: list[tuple[object, object, object]] = []
    canvas.roi_requested.connect(lambda *args: requested.append(args))
    canvas.resize(400, 300)
    canvas.show()
    try:
        canvas.set_page(path.read_bytes(), 120, 80)
        canvas.set_roi_tool(RasterRegionRole.PROFILE)
        start = canvas.mapFromScene(QPointF(10.0, 10.0))
        outside = canvas.mapFromScene(QPointF(200.0, 100.0))

        QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(canvas.viewport(), outside)

        assert canvas._roi_preview is not None  # noqa: SLF001
        assert canvas._roi_preview.rect().bottomRight() == QPointF(120.0, 80.0)  # noqa: SLF001
        QTest.keyPress(canvas, Qt.Key.Key_Escape)
        assert canvas._roi_preview is None  # noqa: SLF001
        assert canvas._drag_start is None  # noqa: SLF001
        assert requested == []
    finally:
        canvas.deleteLater()


def test_workspace_restores_viewport_per_page(tmp_path) -> None:
    path = tmp_path / "catalogue.pdf"
    write_two_page_pdf(path)
    connection, _repository, _service, widget = make_workspace()
    try:
        source = widget.register_path(path, (0, 1))
        assert source is not None
        widget._canvas.restore_viewport(CanvasViewportState(2.0, 50.0, 60.0))  # noqa: SLF001

        widget._page_selector.setCurrentIndex(1)  # noqa: SLF001
        widget._canvas.restore_viewport(CanvasViewportState(3.0, 70.0, 80.0))  # noqa: SLF001
        widget._page_selector.setCurrentIndex(0)  # noqa: SLF001

        assert widget._canvas.current_scale == pytest.approx(2.0)  # noqa: SLF001
        assert len(widget._page_viewports) == 2  # noqa: SLF001
    finally:
        widget.deleteLater()
        connection.close()


def test_workspace_registers_raster_and_reloads_immutable_roi_revisions(
    tmp_path, monkeypatch
) -> None:
    path = tmp_path / "sheet.png"
    write_png(path)
    connection, repository, service, widget = make_workspace()
    try:
        source = widget.register_path(path, (0,))
        assert source is not None
        page = service.list_pages(source.id)[0]

        widget._create_region(  # noqa: SLF001 - exercises the presentation callback
            RasterRegionRole.PROFILE, QPointF(10.0, 10.0), QPointF(70.0, 60.0)
        )
        assert len(service.list_active_regions(page.id)) == 1
        assert widget._region_list.count() == 1  # noqa: SLF001
        assert widget._canvas.evidence_item_count() == 1  # noqa: SLF001

        widget._region_list.setCurrentRow(0)  # noqa: SLF001
        widget._section_side.setCurrentIndex(1)  # noqa: SLF001
        widget._create_axis(QPointF(40.0, 15.0), QPointF(40.0, 55.0))  # noqa: SLF001
        first_axis = service.list_current_axes(page.id)[0]
        assert first_axis.section_side is ProfileSectionSide.RIGHT

        widget._region_list.setCurrentRow(0)  # noqa: SLF001
        widget._bounds[2].setValue(75.0)  # noqa: SLF001
        widget._apply_bounds()  # noqa: SLF001
        revised = service.list_active_regions(page.id)[0]
        assert revised.revision == 2
        assert revised.bottom_right.x == 75.0

        widget._region_list.setCurrentRow(0)  # noqa: SLF001
        widget._section_side.setCurrentIndex(0)  # noqa: SLF001
        widget._create_axis(QPointF(42.0, 15.0), QPointF(42.0, 55.0))  # noqa: SLF001
        revised_axis = service.list_current_axes(page.id)[0]
        assert revised_axis.revision == 2
        assert revised_axis.profile_region_revision_id == revised.revision_id
        assert revised_axis.section_side is ProfileSectionSide.LEFT
        assert repository.list_axis_revisions(revised_axis.axis_id) == (
            first_axis,
            revised_axis,
        )
        assert widget._canvas.evidence_item_count() == 3  # noqa: SLF001

        widget._region_list.setCurrentRow(0)  # noqa: SLF001
        monkeypatch.setattr(widget, "_confirm_region_retirement", lambda *_args: True)
        widget._retire_selected()  # noqa: SLF001
        assert service.list_active_regions(page.id) == ()
        assert repository.is_region_retired(revised.region_id)
        with pytest.raises(ValueError, match="Retired"):
            service.revise_region(
                revised.revision_id, revised.top_left, revised.bottom_right, revised.label
            )
    finally:
        widget.deleteLater()
        connection.close()


def test_missing_source_clears_raster_keeps_overlays_and_relink_restores_alignment(
    tmp_path,
) -> None:
    path = tmp_path / "sheet.png"
    replacement = tmp_path / "archive" / "sheet.png"
    second_replacement = tmp_path / "archive-2" / "sheet.png"
    replacement.parent.mkdir()
    second_replacement.parent.mkdir()
    write_png(path)
    replacement.write_bytes(path.read_bytes())
    second_replacement.write_bytes(path.read_bytes())
    connection, _repository, service, widget = make_workspace()
    try:
        source = widget.register_path(path, (0,))
        assert source is not None
        page = service.list_pages(source.id)[0]
        widget._create_region(  # noqa: SLF001
            RasterRegionRole.PROFILE,
            QPointF(10.0, 10.0),
            QPointF(70.0, 60.0),
        )
        assert widget._canvas._pixmap_item is not None  # noqa: SLF001
        assert widget._canvas.evidence_item_count() == 1  # noqa: SLF001

        path.write_bytes(path.read_bytes() + b"changed")
        checked = widget.check_source(source.id)

        assert checked.availability is SourceAvailability.CHANGED
        assert widget._canvas._pixmap_item is None  # noqa: SLF001
        assert widget._canvas.sceneRect() == QRectF(0.0, 0.0, 120.0, 80.0)  # noqa: SLF001
        assert widget._canvas.evidence_item_count() == 1  # noqa: SLF001
        assert all(not control.isEnabled() for control in widget._raster_tool_controls)  # noqa: SLF001

        relinked = widget.relink_source(source.id, replacement)

        assert relinked.availability is SourceAvailability.AVAILABLE
        assert widget._canvas._pixmap_item is not None  # noqa: SLF001
        assert widget._canvas.evidence_item_count() == 1  # noqa: SLF001
        assert all(control.isEnabled() for control in widget._raster_tool_controls)  # noqa: SLF001

        replacement.unlink()
        missing = widget.check_source(source.id)

        assert missing.availability is SourceAvailability.MISSING
        assert widget._canvas._pixmap_item is None  # noqa: SLF001
        assert widget._canvas.evidence_item_count() == 1  # noqa: SLF001

        relinked = widget.relink_source(source.id, second_replacement)

        assert relinked.availability is SourceAvailability.AVAILABLE
        assert widget._canvas._pixmap_item is not None  # noqa: SLF001
        assert widget._canvas.evidence_item_count() == 1  # noqa: SLF001
        assert service.list_active_regions(page.id)[0].region_id == (
            widget._region_list.item(0).data(Qt.ItemDataRole.UserRole)  # noqa: SLF001
        )
    finally:
        widget.deleteLater()
        connection.close()


def test_workspace_roi_commands_auto_select_nudge_duplicate_navigate_and_guard_delete(
    tmp_path, monkeypatch
) -> None:
    path = tmp_path / "sheet.png"
    write_png(path)
    connection, _repository, service, widget = make_workspace()
    try:
        source = widget.register_path(path, (0,))
        assert source is not None
        page = service.list_pages(source.id)[0]
        widget._create_region(  # noqa: SLF001
            RasterRegionRole.PROFILE,
            QPointF(10.0, 10.0),
            QPointF(40.0, 50.0),
        )
        first = service.list_active_regions(page.id)[0]
        assert widget._region_list.currentItem().data(Qt.ItemDataRole.UserRole) == first.region_id  # noqa: SLF001

        widget._label.setText("Rim")  # noqa: SLF001
        widget._rename_selected()  # noqa: SLF001
        renamed = next(
            region
            for region in service.list_active_regions(page.id)
            if region.region_id == first.region_id
        )
        assert renamed.label == "Rim"

        QTest.keyPress(widget._canvas, Qt.Key.Key_Right)  # noqa: SLF001
        QTest.keyPress(
            widget._canvas,  # noqa: SLF001
            Qt.Key.Key_Down,
            Qt.KeyboardModifier.ShiftModifier,
        )
        nudged = next(
            region
            for region in service.list_active_regions(page.id)
            if region.region_id == first.region_id
        )
        assert nudged.top_left == PixelPoint(11.0, 20.0)

        widget._duplicate_selected()  # noqa: SLF001
        regions = service.list_active_regions(page.id)
        duplicate = next(region for region in regions if region.region_id != first.region_id)
        assert duplicate.label == "Rim copy"
        assert (
            widget._region_list.currentItem().data(Qt.ItemDataRole.UserRole)  # noqa: SLF001
            == duplicate.region_id
        )
        widget.previous_region()
        assert (
            widget._region_list.currentItem().data(Qt.ItemDataRole.UserRole)  # noqa: SLF001
            == first.region_id
        )
        widget.next_region()
        assert (
            widget._region_list.currentItem().data(Qt.ItemDataRole.UserRole)  # noqa: SLF001
            == duplicate.region_id
        )

        item = widget._canvas._entity_items[(SelectionKind.REGION, duplicate.region_id)]  # noqa: SLF001
        assert isinstance(item, workspace_module.RoiGraphicsItem)
        original = QRectF(item.rect())
        item._gesture_original_rect = QRectF(original)  # noqa: SLF001
        item.setRect(original.adjusted(0.0, 0.0, 10.0, 5.0))
        assert item.cancel_gesture()
        assert item.rect() == original

        confirmations: list[object] = []
        monkeypatch.setattr(
            widget,
            "_confirm_region_retirement",
            lambda _region, summary: confirmations.append(summary) and False,
        )
        widget._retire_selected()  # noqa: SLF001
        assert len(service.list_active_regions(page.id)) == 2
        assert len(confirmations) == 1
        monkeypatch.setattr(widget, "_confirm_region_retirement", lambda *_args: True)
        widget._retire_selected()  # noqa: SLF001
        assert len(service.list_active_regions(page.id)) == 1
    finally:
        widget.deleteLater()
        connection.close()


def test_canvas_and_region_list_publish_one_typed_selection_store(tmp_path) -> None:
    path = tmp_path / "sheet.png"
    write_png(path)
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    repository = SQLiteSourceDocumentRepository(connection)
    service = SourcePageWorkspaceService(repository, qt_source_adapters())
    selection = SelectionStore()
    project_id = EntityId("project-selection")
    selection.bind_project(project_id)
    widget = SourceProfileWorkspace(service, selection_store=selection)
    try:
        source = widget.register_path(path, (0,))
        assert source is not None
        widget._create_region(  # noqa: SLF001
            RasterRegionRole.PROFILE,
            QPointF(10.0, 10.0),
            QPointF(70.0, 60.0),
        )
        region = service.list_active_regions(service.list_pages(source.id)[0].id)[0]
        item = widget._canvas._entity_items[  # noqa: SLF001
            (SelectionKind.REGION, region.region_id)
        ]

        widget._canvas.scene().clearSelection()  # noqa: SLF001
        item.setSelected(True)

        assert selection.current is not None
        assert selection.current.kind is SelectionKind.REGION
        assert selection.current.primary_id == region.region_id
        assert selection.current.origin == "source-profile.canvas"
        assert (
            widget._region_list.currentItem().data(  # noqa: SLF001
                workspace_module.Qt.ItemDataRole.UserRole
            )
            == region.region_id
        )

        widget._raster_opacity.setValue(35)  # noqa: SLF001
        assert widget._canvas.layer_registry.state(  # noqa: SLF001
            CanvasLayerId.RASTER
        ).opacity == pytest.approx(0.35)
        widget._layer_toggles[CanvasLayerId.REGION].setChecked(False)  # noqa: SLF001
        assert not item.isVisible()
        widget._layer_toggles[CanvasLayerId.REGION].setChecked(True)  # noqa: SLF001
        assert item.isVisible()
        widget._canvas.set_layer_selectable(CanvasLayerId.REGION, False)  # noqa: SLF001
        assert not item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
        widget._canvas.set_layer_selectable(CanvasLayerId.REGION, True)  # noqa: SLF001
        assert item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable

        item.setSelected(False)
        item.setSelected(True)
        widget._canvas.scene().clearSelection()  # noqa: SLF001
        assert selection.current is None
        widget._region_list.setCurrentRow(-1)  # noqa: SLF001
        widget._region_list.setCurrentRow(0)  # noqa: SLF001
        assert selection.current is not None
        assert selection.current.primary_id == region.region_id
        assert selection.current.origin == "source-profile.region-list"
    finally:
        widget.deleteLater()
        connection.close()


def test_workspace_adds_unregistered_pdf_pages_without_duplicate_source(tmp_path) -> None:
    path = tmp_path / "catalogue.pdf"
    write_two_page_pdf(path)
    connection, repository, service, widget = make_workspace()
    try:
        source = widget.register_path(path, (0,))
        assert source is not None

        added = widget.add_pages((1,))

        assert [page.page_index for page in added] == [1]
        assert [page.page_index for page in service.list_pages(source.id)] == [0, 1]
        assert repository.list_ids() == (source.id,)
        with pytest.raises(ValueError, match="already registered"):
            widget.add_pages((1,))

        widget._create_region(  # noqa: SLF001
            RasterRegionRole.SCALE, QPointF(20.0, 20.0), QPointF(160.0, 90.0)
        )
        widget._region_list.setCurrentRow(0)  # noqa: SLF001
        widget._real_length.setValue(25.0)  # noqa: SLF001
        widget._length_unit.setCurrentIndex(0)  # noqa: SLF001
        widget._create_calibration(  # noqa: SLF001
            QPointF(30.0, 50.0), QPointF(130.0, 50.0)
        )
        active_page = service.list_pages(source.id)[0]
        calibration = service.list_current_calibrations(active_page.id)[0]
        assert calibration.real_length == 25.0
        assert calibration.unit is LengthUnit.MILLIMETRE
        assert calibration.units_per_pixel == pytest.approx(0.25)
    finally:
        widget.deleteLater()
        connection.close()


def test_calibration_editor_keeps_alternatives_and_draft_cancel_apply_duplicate(tmp_path) -> None:
    path = tmp_path / "sheet.png"
    write_png(path)
    connection, _repository, service, widget = make_workspace()
    try:
        source = widget.register_path(path, (0,))
        assert source is not None
        page = service.list_pages(source.id)[0]
        scale = service.create_region(
            page.id,
            RasterRegionRole.SCALE,
            PixelPoint(5.0, 5.0),
            PixelPoint(115.0, 70.0),
            "Shared scale",
        )
        first = service.define_calibration(
            scale,
            PixelPoint(10.0, 40.0),
            PixelPoint(110.0, 40.0),
            10.0,
            LengthUnit.CENTIMETRE,
            0.2,
        )
        second = service.define_calibration(
            scale,
            PixelPoint(10.0, 45.0),
            PixelPoint(110.0, 45.0),
            100.0,
            LengthUnit.MILLIMETRE,
        )
        widget.open_source(source.id)
        widget._select_region(scale.region_id)  # noqa: SLF001

        assert widget._calibration_selector.count() == 2  # noqa: SLF001
        first_index = widget._calibration_selector.findData(str(first.calibration_id))  # noqa: SLF001
        widget._calibration_selector.setCurrentIndex(first_index)  # noqa: SLF001
        assert widget._real_length.value() == pytest.approx(10.0)  # noqa: SLF001
        assert widget._length_uncertainty.value() == pytest.approx(0.2)  # noqa: SLF001

        widget._real_length.setValue(99.0)  # noqa: SLF001
        widget._length_uncertainty.setValue(1.0)  # noqa: SLF001
        widget._cancel_calibration_edit()  # noqa: SLF001
        assert widget._real_length.value() == pytest.approx(10.0)  # noqa: SLF001
        assert widget._length_uncertainty.value() == pytest.approx(0.2)  # noqa: SLF001
        assert service.list_calibration_revisions(first.calibration_id) == (first,)

        widget._real_length.setValue(12.0)  # noqa: SLF001
        widget._length_uncertainty.setValue(0.3)  # noqa: SLF001
        widget._apply_calibration_value()  # noqa: SLF001
        revised = service.list_calibration_revisions(first.calibration_id)[-1]
        assert revised.real_length == pytest.approx(12.0)
        assert revised.real_length_uncertainty == pytest.approx(0.3)
        assert (revised.pixel_start, revised.pixel_end) == (first.pixel_start, first.pixel_end)

        widget._duplicate_calibration()  # noqa: SLF001
        calibrations = service.list_current_calibrations(page.id)
        assert len(calibrations) == 3
        assert second in calibrations
        selected_id = widget._calibration_selector.currentData()  # noqa: SLF001
        assert selected_id not in {str(first.calibration_id), str(second.calibration_id)}
        assert "no candidates or results were copied" in widget._health.text()  # noqa: SLF001
    finally:
        widget.deleteLater()
        connection.close()


def test_numeric_segment_edit_and_explicit_calibration_reuse_linking(tmp_path) -> None:
    path = tmp_path / "linked-scale.png"
    write_png(path)
    connection, _repository, service, widget = make_workspace()
    try:
        source = widget.register_path(path, (0,))
        assert source is not None
        page = service.list_pages(source.id)[0]
        scale = service.create_region(
            page.id,
            RasterRegionRole.SCALE,
            PixelPoint(5.0, 5.0),
            PixelPoint(115.0, 30.0),
            "Shared scale",
        )
        calibration = service.define_calibration(
            scale,
            PixelPoint(10.0, 15.0),
            PixelPoint(110.0, 15.0),
            10.0,
            LengthUnit.CENTIMETRE,
        )
        profiles = tuple(
            service.create_region(
                page.id,
                RasterRegionRole.PROFILE,
                PixelPoint(left, 35.0),
                PixelPoint(left + 45.0, 75.0),
                f"Profile {index}",
            )
            for index, left in enumerate((5.0, 65.0), 1)
        )
        widget.open_source(source.id)
        widget._select_region(scale.region_id)  # noqa: SLF001

        start_x = widget._calibration_endpoints[0]  # noqa: SLF001
        start_x.setFocus()
        QTest.keyClick(start_x, Qt.Key.Key_Up)
        widget._apply_calibration_segment()  # noqa: SLF001
        revised = service.list_calibration_revisions(calibration.calibration_id)[-1]
        assert revised.pixel_start.x > calibration.pixel_start.x
        assert revised.revision == 2

        for profile in profiles:
            widget._select_region(profile.region_id)  # noqa: SLF001
            index = widget._digitisation_mode.findData(  # noqa: SLF001
                f"calibration:{calibration.calibration_id}"
            )
            widget._digitisation_mode.setCurrentIndex(index)  # noqa: SLF001
            assert "not linked yet" in widget._digitisation_link_summary.text()  # noqa: SLF001
            widget._apply_digitisation_mode()  # noqa: SLF001
            assert widget._calibration_links[profile.region_id].calibration_id == (  # noqa: SLF001
                calibration.calibration_id
            )
            assert widget._canvas.scene().selectedItems() == [  # noqa: SLF001
                widget._canvas._entity_items[  # noqa: SLF001
                    (SelectionKind.CALIBRATION, calibration.calibration_id)
                ]
            ]

        widget._select_region(profiles[0].region_id)  # noqa: SLF001
        assert "selected by 2 profile ROI(s)" in widget._digitisation_link_summary.text()  # noqa: SLF001
        widget._select_region(profiles[1].region_id)  # noqa: SLF001
        widget._unlink_digitisation_calibration()  # noqa: SLF001
        assert profiles[1].region_id not in widget._calibration_links  # noqa: SLF001
        assert "No calibration is linked" in widget._digitisation_link_summary.text()  # noqa: SLF001
    finally:
        widget.deleteLater()
        connection.close()


def test_digitisation_readiness_explains_missing_backend_without_fake_results(tmp_path) -> None:
    path = tmp_path / "sheet.png"
    write_png(path)
    connection, _repository, service, widget = make_workspace()
    try:
        source = widget.register_path(path, (0,))
        assert source is not None
        page = service.list_pages(source.id)[0]
        region = service.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(5.0, 5.0),
            PixelPoint(110.0, 70.0),
        )
        service.define_axis(
            region,
            PixelPoint(55.0, 10.0),
            PixelPoint(55.0, 65.0),
            ProfileSectionSide.LEFT,
            Provenance("manual.axis", "test", parent_ids=(region.revision_id,)),
        )
        widget.open_source(source.id)
        widget._select_region(region.region_id)  # noqa: SLF001
        widget._digitisation_mode.setCurrentIndex(  # noqa: SLF001
            widget._digitisation_mode.findData("pixel-only")  # noqa: SLF001
        )
        widget._apply_digitisation_mode()  # noqa: SLF001

        assert "No raster digitisation backend" in widget._digitisation_readiness.text()  # noqa: SLF001
        assert not widget._digitisation_run.isEnabled()  # noqa: SLF001
        assert widget._digitisation_candidates.count() == 0  # noqa: SLF001
    finally:
        widget.deleteLater()
        connection.close()


def test_digitisation_run_freezes_inputs_parameters_and_persists_before_listing(tmp_path) -> None:
    port = FakeDigitisationPort()
    connection, _repository, _service, widget, _source, _page, region = prepare_digitisation_widget(
        tmp_path, port
    )
    try:
        threshold = widget._digitisation_parameter_controls["threshold"]  # noqa: SLF001
        assert isinstance(threshold, QDoubleSpinBox)
        cleanup = widget._digitisation_parameter_controls["cleanup"]  # noqa: SLF001
        assert cleanup.isHidden()
        widget._digitisation_advanced.setChecked(True)  # noqa: SLF001
        assert not cleanup.isHidden()
        threshold.setValue(100)
        widget._reset_digitisation_parameters()  # noqa: SLF001
        assert threshold.value() == pytest.approx(127)
        threshold.setValue(100)

        widget._run_digitisation()  # noqa: SLF001

        assert len(port.prepared_snapshots) == 1
        snapshot = port.prepared_snapshots[0]
        assert snapshot.profile_region_id == region.region_id
        assert snapshot.profile_region_revision_id == region.revision_id
        assert snapshot.pixel_only
        assert snapshot.calibration_id is None
        assert snapshot.parameters == (
            workspace_module.Parameter("cleanup", True),
            workspace_module.Parameter("threshold", 100),
        )
        assert len(port.persisted) == 1
        assert widget._digitisation_candidates.count() == 1  # noqa: SLF001
        assert "none was accepted" in widget._digitisation_job_status.text()  # noqa: SLF001
        assert "score 0.75" in widget._digitisation_candidates.item(0).text()  # noqa: SLF001
        tooltip = widget._digitisation_candidates.item(0).toolTip()  # noqa: SLF001
        assert f"Candidate {port.persisted[0].candidates[0].id}" in tooltip
        assert f"Source {snapshot.source_id}" in tooltip
        assert "Effective parameters: cleanup=True, threshold=100" in tooltip
        assert f"Axis revision {snapshot.axis_revision_id}" in tooltip
        assert f"Technical side {snapshot.section_side.value}" in tooltip
        assert "Geometry:" in tooltip and "Unit/frame:" in tooltip
        assert "Review state: awaiting review" in tooltip
        job_tooltip = widget._digitisation_job_status.toolTip()  # noqa: SLF001
        assert f"Source {snapshot.source_id}" in job_tooltip
        assert f"ROI revision {snapshot.profile_region_revision_id}" in job_tooltip
        assert "Frozen parameters: cleanup=True, threshold=100" in job_tooltip

        widget._run_digitisation()  # noqa: SLF001
        assert len(port.persisted) == 2
        assert len(widget._digitisation_jobs) == 2  # noqa: SLF001
        assert widget._digitisation_jobs[0].job_id == "digitisation-1"  # noqa: SLF001
        assert widget._digitisation_jobs[1].job_id == "digitisation-2"  # noqa: SLF001
    finally:
        widget.deleteLater()
        connection.close()


def test_authoritative_refresh_updates_candidate_status_without_rerendering(
    tmp_path: Path,
) -> None:
    port = FakeDigitisationPort()
    connection, _repository, service, widget, _source, _page, region = prepare_digitisation_widget(
        tmp_path, port
    )
    try:
        widget._run_digitisation()  # noqa: SLF001
        candidate = port.persisted[0].candidates[0]
        request = port.prepared_snapshots[0].request
        assert request is not None
        current_status = [CandidateReviewStatus.AWAITING]
        record = SimpleNamespace(
            candidate=candidate,
            evidence=SimpleNamespace(
                profile_region_id=region.region_id,
                profile_region_revision_id=region.revision_id,
            ),
            coordinate_transform=request.coordinate_transform,
            status=current_status[0],
        )
        cast(Any, service).list_candidate_reviews = lambda *_args, **_kwargs: (
            SimpleNamespace(
                candidate=record.candidate,
                evidence=record.evidence,
                coordinate_transform=record.coordinate_transform,
                status=current_status[0],
            ),
        )
        raster_item = widget._canvas._pixmap_item  # noqa: SLF001
        widget.refresh_entities()
        selected = widget._region_list.currentItem()  # noqa: SLF001
        assert selected is not None
        assert "awaiting" in selected.text()

        current_status[0] = CandidateReviewStatus.REJECTED
        widget.refresh_entities()

        selected = widget._region_list.currentItem()  # noqa: SLF001
        assert selected is not None
        assert selected.data(Qt.ItemDataRole.UserRole) == region.region_id
        assert "rejected" in selected.text()
        assert widget._canvas._pixmap_item is raster_item  # noqa: SLF001
        candidate_item = cast(
            QGraphicsPathItem,
            widget._canvas._entity_items[  # noqa: SLF001
                (SelectionKind.CANDIDATE, candidate.id)
            ],
        )
        assert candidate_item.pen().color() == QColor("#94a3b8")
        assert candidate_item.pen().style() is Qt.PenStyle.DashLine
    finally:
        widget.deleteLater()
        connection.close()


@pytest.mark.parametrize(
    ("outcome", "fail_persistence", "expected_text", "candidate_count", "persisted"),
    (
        ("no_candidates", False, "no candidates", 0, 1),
        ("ambiguous", False, "ambiguous candidates", 2, 1),
        ("failed", False, "Backend failed", 0, 0),
        ("decode_failed", False, "Raster decode failed", 0, 0),
        ("unavailable", False, "Raster backend is unavailable", 0, 0),
        ("source_unavailable", False, "Source is unavailable", 0, 0),
        ("completed", True, "Persistence failed", 0, 0),
    ),
)
def test_digitisation_terminal_states_are_honest_and_actionable(
    tmp_path,
    outcome,
    fail_persistence,
    expected_text,
    candidate_count,
    persisted,
) -> None:
    port = FakeDigitisationPort(outcome, fail_persistence=fail_persistence)
    connection, _repository, _service, widget, *_rest = prepare_digitisation_widget(tmp_path, port)
    try:
        widget._run_digitisation()  # noqa: SLF001

        assert expected_text in widget._digitisation_job_status.text()  # noqa: SLF001
        assert widget._digitisation_candidates.count() == candidate_count  # noqa: SLF001
        assert len(port.persisted) == persisted
        if fail_persistence:
            assert "not shown as saved" in widget._digitisation_job_status.text()  # noqa: SLF001
        tooltip = widget._digitisation_job_status.toolTip()  # noqa: SLF001
        assert "ROI revision" in tooltip
        assert "Error type" in tooltip
        assert f"Result candidates {candidate_count}" in tooltip
    finally:
        widget.deleteLater()
        connection.close()


def test_digitisation_cancel_suppresses_late_result_and_persistence(tmp_path) -> None:
    port = FakeDigitisationPort()
    runner = DeferredRunner()
    connection, _repository, _service, widget, *_rest = prepare_digitisation_widget(
        tmp_path, port, runner
    )
    try:
        widget._run_digitisation()  # noqa: SLF001
        assert "running" in widget._digitisation_job_status.text()  # noqa: SLF001

        assert [item.operation_id for item in widget.active_operations()] == ["digitisation-1"]
        widget._cancel_digitisation()  # noqa: SLF001
        runner.finish()

        assert widget.active_operations() == ()
        assert runner.cancelled == ["digitisation-1"]
        assert "cancelled" in widget._digitisation_job_status.text().lower()  # noqa: SLF001
        assert port.persisted == []
        assert widget._digitisation_candidates.count() == 0  # noqa: SLF001
    finally:
        widget.deleteLater()
        connection.close()


def test_digitisation_result_keeps_frozen_owner_when_selection_changes(tmp_path) -> None:
    port = FakeDigitisationPort()
    runner = DeferredRunner()
    connection, _repository, service, widget, _source, page, first = prepare_digitisation_widget(
        tmp_path, port, runner
    )
    try:
        second = service.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(10.0, 10.0),
            PixelPoint(100.0, 60.0),
            "Second profile",
        )
        widget._reload_regions(page.id)  # noqa: SLF001
        widget._select_region(first.region_id)  # noqa: SLF001
        widget._digitisation_mode.setCurrentIndex(  # noqa: SLF001
            widget._digitisation_mode.findData("pixel-only")  # noqa: SLF001
        )
        widget._run_digitisation()  # noqa: SLF001

        widget._select_region(second.region_id)  # noqa: SLF001
        runner.finish()

        current_id = widget._region_list.currentItem().data(Qt.ItemDataRole.UserRole)  # noqa: SLF001
        assert current_id == second.region_id
        assert port.persisted[0].snapshot.profile_region_id == first.region_id
        assert str(first.region_id) in widget._digitisation_job_status.text()  # noqa: SLF001
    finally:
        widget.deleteLater()
        connection.close()


def test_homogeneous_batch_keeps_partial_success_grouped_and_retries_failed(tmp_path) -> None:
    class SelectivePort(FakeDigitisationPort):
        def __init__(self) -> None:
            super().__init__()
            self.failed_regions: set[EntityId] = set()

        def prepare(
            self, snapshot, report=None, cancellation_requested=None
        ) -> PreparedRasterDigitisation:
            if snapshot.profile_region_id in self.failed_regions:
                self.prepared_snapshots.append(snapshot)
                raise RuntimeError("selected child failed")
            return super().prepare(snapshot, report, cancellation_requested)

    port = SelectivePort()
    runner = DeferredRunner()
    connection, _repository, service, widget, _source, page, first = prepare_digitisation_widget(
        tmp_path, port, runner
    )
    try:
        second = service.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(60.0, 5.0),
            PixelPoint(115.0, 70.0),
            "Second profile",
        )
        service.define_axis(
            second,
            PixelPoint(85.0, 10.0),
            PixelPoint(85.0, 65.0),
            ProfileSectionSide.LEFT,
            Provenance("manual.axis", "test", parent_ids=(second.revision_id,)),
        )
        widget._reload_regions(page.id)  # noqa: SLF001
        widget._select_region(second.region_id)  # noqa: SLF001
        widget._digitisation_mode.setCurrentIndex(  # noqa: SLF001
            widget._digitisation_mode.findData("pixel-only")  # noqa: SLF001
        )
        widget._apply_digitisation_mode()  # noqa: SLF001
        port.failed_regions.add(second.region_id)

        items = {
            widget._region_list.item(row).data(Qt.ItemDataRole.UserRole):  # noqa: SLF001
            widget._region_list.item(row)  # noqa: SLF001
            for row in range(widget._region_list.count())  # noqa: SLF001
        }
        widget._region_list.clearSelection()  # noqa: SLF001
        items[first.region_id].setSelected(True)
        items[second.region_id].setSelected(True)
        widget._region_list.setCurrentItem(items[second.region_id])  # noqa: SLF001
        items[first.region_id].setSelected(True)
        widget._run_batch_digitisation()  # noqa: SLF001

        assert len(runner.pending) == 2
        assert len({job.snapshot.profile_region_id for job in widget._digitisation_jobs}) == 2  # noqa: SLF001
        runner.finish_all()

        assert len(port.persisted) == 1
        assert "2/2 finished" in widget._digitisation_job_status.text()  # noqa: SLF001
        assert "1 successful" in widget._digitisation_job_status.text()  # noqa: SLF001
        assert "1 failed" in widget._digitisation_job_status.text()  # noqa: SLF001
        assert widget._digitisation_candidates.count() == 3  # noqa: SLF001
        result_text = "\n".join(
            widget._digitisation_candidates.item(row).text()  # noqa: SLF001
            for row in range(widget._digitisation_candidates.count())  # noqa: SLF001
        )
        assert str(first.region_id) in result_text
        assert str(second.region_id) in result_text

        failed_job = next(  # noqa: SLF001
            job
            for job in widget._digitisation_jobs  # noqa: SLF001
            if job.state is workspace_module.DigitisationJobState.FAILED
        )
        port.failed_regions.clear()
        widget._retry_failed_digitisation()  # noqa: SLF001
        retry = widget._current_digitisation_job()  # noqa: SLF001
        assert retry is not None
        assert retry.previous_job_id == failed_job.job_id
        assert retry.snapshot == failed_job.snapshot
        runner.finish_all()
        assert len(port.persisted) == 2
    finally:
        widget.deleteLater()
        connection.close()


def test_project_teardown_cancels_jobs_and_rejects_late_persistence(tmp_path) -> None:
    port = FakeDigitisationPort()
    runner = DeferredRunner()
    token = ProjectSessionToken(EntityId("project-session-owner"), 7)
    connection, _repository, _service, widget, *_rest = prepare_digitisation_widget(
        tmp_path,
        port,
        runner,
        token,
    )
    try:
        widget._run_digitisation()  # noqa: SLF001
        job = widget._current_digitisation_job()  # noqa: SLF001
        assert job is not None
        assert (job.owner_project_id, job.owner_session_generation) == (
            token.project_id,
            token.generation,
        )

        assert [item.operation_id for item in widget.active_operations()] == [job.job_id]
        widget.teardown_project()
        runner.finish_all()

        assert widget.active_operations() == ()
        assert job.job_id in runner.cancelled
        assert port.persisted == []
        terminal_job = widget._current_digitisation_job()  # noqa: SLF001
        assert terminal_job is not None
        assert terminal_job.state is workspace_module.DigitisationJobState.CANCELLED
    finally:
        widget.deleteLater()
        connection.close()


def test_workspace_shows_missing_source_without_deleting_evidence(tmp_path) -> None:
    path = tmp_path / "sheet.png"
    write_png(path)
    connection, _repository, service, widget = make_workspace()
    try:
        source = widget.register_path(path, (0,))
        assert source is not None
        page = service.list_pages(source.id)[0]
        region = service.create_region(
            page.id,
            RasterRegionRole.SCALE,
            PixelPoint(5.0, 5.0),
            PixelPoint(40.0, 20.0),
            "Scale 1",
        )
        path.unlink()

        widget.open_source(source.id)

        assert "Render unavailable" in widget._health.text()  # noqa: SLF001
        assert widget._canvas._pixmap_item is None  # noqa: SLF001
        assert widget._canvas.sceneRect() == QRectF(0.0, 0.0, 120.0, 80.0)  # noqa: SLF001
        assert widget._canvas.evidence_item_count() == 1  # noqa: SLF001
        assert all(not control.isEnabled() for control in widget._raster_tool_controls)  # noqa: SLF001
        assert service.list_active_regions(page.id) == (region,)
    finally:
        widget.deleteLater()
        connection.close()


def test_workspace_reveals_page_region_and_calibration_from_typed_selection(tmp_path) -> None:
    path = tmp_path / "sheet.png"
    write_png(path)
    connection, _repository, service, widget = make_workspace()
    project_id = EntityId("project")
    try:
        source = widget.register_path(path, (0,))
        assert source is not None
        page = service.list_pages(source.id)[0]
        scale = service.create_region(
            page.id,
            RasterRegionRole.SCALE,
            PixelPoint(10.0, 10.0),
            PixelPoint(100.0, 50.0),
            "Scale 1",
        )
        calibration = service.define_calibration(
            scale,
            PixelPoint(20.0, 30.0),
            PixelPoint(80.0, 30.0),
            30.0,
            LengthUnit.MILLIMETRE,
        )

        widget.apply_selection(
            SelectionContext(
                project_id,
                SelectionKind.PAGE,
                (page.id,),
                page.id,
                "test",
            )
        )
        assert str(page.id) in widget._page_details.text()  # noqa: SLF001
        assert "120×80 px" in widget._page_details.text()  # noqa: SLF001

        widget.apply_selection(
            SelectionContext(
                project_id,
                SelectionKind.REGION,
                (scale.region_id,),
                scale.region_id,
                "test",
            )
        )
        assert (
            widget._region_list.currentItem().data(  # noqa: SLF001
                workspace_module.Qt.ItemDataRole.UserRole
            )
            == scale.region_id
        )

        widget.apply_selection(
            SelectionContext(
                project_id,
                SelectionKind.CALIBRATION,
                (calibration.calibration_id,),
                calibration.calibration_id,
                "test",
            )
        )
        assert (
            widget._region_list.currentItem().data(  # noqa: SLF001
                workspace_module.Qt.ItemDataRole.UserRole
            )
            == scale.region_id
        )
        assert widget._real_length.value() == pytest.approx(30.0)  # noqa: SLF001
        assert widget._canvas.scene().selectedItems() == [  # noqa: SLF001
            widget._canvas._entity_items[  # noqa: SLF001
                (SelectionKind.CALIBRATION, calibration.calibration_id)
            ]
        ]
        widget._update_coordinate_readout(PixelPoint(2.0, 4.0))  # noqa: SLF001
        assert "x=2.00 px" in widget._coordinate_readout.text()  # noqa: SLF001
        assert "1 mm" in widget._coordinate_readout.text()  # noqa: SLF001
    finally:
        widget.deleteLater()
        connection.close()


def test_async_source_inspection_registers_only_after_page_selection(tmp_path, monkeypatch) -> None:
    path = tmp_path / "sheet.png"
    write_png(path)
    connection, repository, _service, widget = make_workspace()
    completed = []
    errors: list[Exception] = []

    class UnexpectedPageSelection:
        def __init__(self, *_args, **_kwargs) -> None:
            raise AssertionError("single-page registration must not open a page dialog")

    monkeypatch.setattr(workspace_module, "PageSelectionDialog", UnexpectedPageSelection)
    try:
        widget.register_path_async(path, completed.append, errors.append)

        assert errors == []
        assert len(completed) == 1
        source = completed[0]
        assert source is not None
        assert repository.list_ids() == (source.id,)
    finally:
        widget.deleteLater()
        connection.close()


def test_multipage_registration_uses_explicit_page_selection(tmp_path, monkeypatch) -> None:
    path = tmp_path / "catalogue.pdf"
    write_two_page_pdf(path)
    connection, repository, service, widget = make_workspace()
    opened: list[int] = []

    class SelectSecondPage:
        def __init__(self, prepared, _parent=None, _excluded_indexes=frozenset()) -> None:
            opened.append(len(prepared.inspection.pages))

        def exec(self):
            return workspace_module.QDialog.DialogCode.Accepted

        def selected_indexes(self) -> tuple[int, ...]:
            return (1,)

    monkeypatch.setattr(workspace_module, "PageSelectionDialog", SelectSecondPage)
    try:
        source = widget.register_path(path)
        assert source is not None
        assert opened == [2]
        assert tuple(page.page_index for page in service.list_pages(source.id)) == (1,)
        assert repository.list_ids() == (source.id,)
    finally:
        widget.deleteLater()
        connection.close()
