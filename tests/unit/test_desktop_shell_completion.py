from __future__ import annotations

import ast
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDockWidget, QLabel, QPushButton, QWidget
from reconstellate_core.identifiers import EntityId
from reconstellate_core.raster import PixelPoint, RasterRegionRole
from reconstellate_core.sources import (
    ExternalSource,
    SourceAvailability,
    SourceFingerprint,
)
from reconstellate_desktop.composition.application import (
    ApplicationComposition,
    _workspace_registry,
)
from reconstellate_desktop.main import create_main_window
from reconstellate_desktop.shell.config import (
    JOB_STATUS_OBJECT_NAME,
    NAVIGATOR_OBJECT_NAME,
    PROJECT_STATUS_OBJECT_NAME,
    SELECTION_STATUS_OBJECT_NAME,
    WINDOW_SIZE,
    WORKSPACE_STATUS_OBJECT_NAME,
)
from reconstellate_desktop.shell.errors import DesktopErrorCode, map_desktop_error
from reconstellate_desktop.shell.panels import (
    InspectorHost,
    InspectorPresentation,
    InspectorPresenterRegistry,
    NavigatorItemPresentation,
    OperationPresentation,
    OperationsResultsPanel,
    ProjectNavigator,
    ResultPresentation,
)
from reconstellate_desktop.shell.preferences import UiPreferences
from reconstellate_desktop.shell.selection import SelectionContext, SelectionKind
from reconstellate_desktop.source_profile_workspace import CanvasLayerId
from reconstellate_services.operation_lifecycle import ProjectCloseChoice
from reconstellate_services.source_workspace import (
    DuplicateExternalSourceError,
    SourceIdentityMismatchError,
    UnknownExternalSourceError,
    UnsupportedSourceMediaError,
)
from reconstellate_storage.migrations import (
    CURRENT_SCHEMA_VERSION,
    FutureSchemaVersionError,
)
from reconstellate_storage.project_bootstrap import ProjectBootstrapper


def _source(identifier: str, path: str) -> ExternalSource:
    return ExternalSource(
        EntityId(identifier),
        path,
        SourceFingerprint("a" * 64, 10, datetime(2026, 10, 6, tzinfo=UTC)),
        "image/png",
        SourceAvailability.AVAILABLE,
    )


def _write_png(path: Path) -> None:
    image = QImage(12, 8, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(path), cast(bytes, "PNG"))


def test_navigator_filter_is_transient_and_preserves_source_identity() -> None:
    navigator = ProjectNavigator()
    first = _source("source-a", "C:/sheets/bowl.png")
    second = _source("source-b", "C:/sheets/cup.png")
    try:
        navigator.set_sources((first, second))
        assert navigator.has_source(first.id) and navigator.has_source(second.id)

        navigator.set_filter_text("bowl")
        assert navigator.has_source(first.id)
        assert not navigator.has_source(second.id)

        navigator.clear_filters()
        assert navigator.filter_text == ""
        assert navigator.has_source(first.id) and navigator.has_source(second.id)
    finally:
        navigator.deleteLater()


def test_navigator_renders_typed_source_hierarchy_and_preserves_matching_ancestors() -> None:
    navigator = ProjectNavigator()
    source_id = EntityId("source-a")
    page_id = EntityId("page-a")
    region_id = EntityId("region-a")
    calibration_id = EntityId("calibration-a")
    selected: list[tuple[SelectionKind, EntityId]] = []
    navigator.entity_selected.connect(lambda kind, entity_id: selected.append((kind, entity_id)))
    try:
        navigator.set_items(
            (
                NavigatorItemPresentation(source_id, SelectionKind.SOURCE, "Available · bowl.png"),
                NavigatorItemPresentation(
                    page_id, SelectionKind.PAGE, "Page 1 · 120×80 px", source_id
                ),
                NavigatorItemPresentation(
                    region_id, SelectionKind.REGION, "Scale ROI · Scale 1", page_id
                ),
                NavigatorItemPresentation(
                    calibration_id,
                    SelectionKind.CALIBRATION,
                    "Calibration · 10 mm",
                    region_id,
                    ("0.1 mm/px",),
                ),
            )
        )
        assert navigator.has_entity(SelectionKind.PAGE, page_id)
        assert navigator.has_entity(SelectionKind.REGION, region_id)
        assert navigator.has_entity(SelectionKind.CALIBRATION, calibration_id)

        navigator.set_filter_text("0.1 mm/px")

        assert navigator.has_source(source_id)
        assert navigator.has_entity(SelectionKind.PAGE, page_id)
        assert navigator.has_entity(SelectionKind.REGION, region_id)
        assert navigator.has_entity(SelectionKind.CALIBRATION, calibration_id)
        navigator.select_entity(SelectionKind.CALIBRATION, calibration_id)
        assert navigator.current_entity == (SelectionKind.CALIBRATION, calibration_id)
        assert selected[-1] == (SelectionKind.CALIBRATION, calibration_id)
    finally:
        navigator.deleteLater()


def test_main_window_routes_navigator_region_selection_to_source_workspace(tmp_path: Path) -> None:
    source_path = tmp_path / "source.png"
    _write_png(source_path)
    composition = ApplicationComposition.create_default()
    window = create_main_window(composition)
    try:
        window.create_project_at(tmp_path / "project", "Typed routing")
        window.register_source_path(source_path, (0,))
        session = window._session  # noqa: SLF001
        assert session is not None
        source = session.services.source_pages.list_sources()[0]
        page = session.services.source_pages.list_pages(source.id)[0]
        region = session.services.source_pages.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(1.0, 1.0),
            PixelPoint(8.0, 6.0),
            "Profile A",
        )
        window._refresh_sources()  # noqa: SLF001

        window._navigator.select_entity(SelectionKind.REGION, region.region_id)  # noqa: SLF001

        assert composition.selection.current is not None
        assert composition.selection.current.kind is SelectionKind.REGION
        assert composition.selection.current.primary_id == region.region_id
        assert window.active_workspace_id == "source-profile"
        source_widget = window._source_widget  # noqa: SLF001
        assert source_widget is not None
        region_list = getattr(source_widget, "_region_list")
        for _ in range(20):
            if region_list.currentItem() is not None:
                break
            QTest.qWait(50)
        assert region_list.currentItem().data(Qt.ItemDataRole.UserRole) == region.region_id

        second = session.services.source_pages.create_region(
            page.id,
            RasterRegionRole.SCALE,
            PixelPoint(2.0, 2.0),
            PixelPoint(10.0, 7.0),
            "Scale A",
        )
        window._refresh_sources()  # noqa: SLF001
        getattr(source_widget, "_reload_regions")(page.id)
        canvas = getattr(source_widget, "_canvas")
        second_item = canvas._entity_items[(SelectionKind.REGION, second.region_id)]  # noqa: SLF001
        canvas.scene().clearSelection()
        second_item.setSelected(True)

        assert composition.selection.current is not None
        assert composition.selection.current.primary_id == second.region_id
        assert window._navigator.current_entity == (  # noqa: SLF001
            SelectionKind.REGION,
            second.region_id,
        )
    finally:
        window.close()


def test_inspector_registry_rejects_duplicates_and_clears_stale_source_fields() -> None:
    registry = InspectorPresenterRegistry()
    registry.register(
        SelectionKind.SOURCE.value,
        lambda selection: InspectorPresentation("Custom source", str(selection.primary_id)),
    )
    with pytest.raises(ValueError, match="Duplicate"):
        registry.register(
            SelectionKind.SOURCE.value,
            lambda selection: InspectorPresentation("Duplicate", str(selection.primary_id)),
        )
    host = InspectorHost(registry=registry)
    project_id = EntityId("project")
    requested_actions: list[str] = []
    host.action_requested.connect(requested_actions.append)
    try:
        host.show_source(_source("source-a", "C:/private/source.png"))
        assert "C:/private/source.png" in host._details.text()  # noqa: SLF001
        assert host.visible_action_ids == ("source.check", "source.relink")
        assert host._action_buttons["source.check"].text() == "Check source"  # noqa: SLF001
        assert host._action_buttons["source.relink"].text() == "Relink source…"  # noqa: SLF001
        assert "fingerprint" in host._provenance.text()  # noqa: SLF001
        assert "matches" in host._validation.text()  # noqa: SLF001
        host._action_buttons["source.check"].click()  # noqa: SLF001
        assert requested_actions == ["source.check"]
        host.show_selection(
            SelectionContext(
                project_id,
                SelectionKind.SOURCE,
                (EntityId("source-b"),),
                EntityId("source-b"),
                "test",
            )
        )
        assert host._title.text() == "Custom source"  # noqa: SLF001
        assert "C:/private/source.png" not in host._details.text()  # noqa: SLF001
        assert host.visible_action_ids == ()
        host.show_selection(None)
        assert host._title.text() == "No selection"  # noqa: SLF001
    finally:
        host.deleteLater()


def test_operation_row_actions_publish_intent_and_reject_worker_internal_actions() -> None:
    panel = OperationsResultsPanel()
    requests: list[tuple[str, str]] = []
    result_requests: list[tuple[str, str]] = []
    panel.operation_action_requested.connect(lambda job, action: requests.append((job, action)))
    panel.result_action_requested.connect(
        lambda result, action: result_requests.append((result, action))
    )
    try:
        panel.upsert_operation(
            OperationPresentation("source-registration", "Inspect source", "running", ("cancel",))
        )
        panel.request_operation_action("source-registration", "cancel")
        assert requests == [("source-registration", "cancel")]
        cancel_button = panel.findChild(
            QPushButton,
            "operation.source-registration.cancel",
        )
        assert cancel_button is not None
        assert cancel_button.text() == "Cancel"
        cancel_button.click()
        assert requests == [
            ("source-registration", "cancel"),
            ("source-registration", "cancel"),
        ]
        with pytest.raises(ValueError, match="unavailable"):
            panel.request_operation_action("source-registration", "terminate-thread")
        panel.upsert_result(
            ResultPresentation("source:one", "Registered source", "persisted", ("open",))
        )
        open_button = panel.findChild(QPushButton, "result.source:one.open")
        assert open_button is not None
        assert open_button.text() == "Open"
        open_button.click()
        assert result_requests == [("source:one", "open")]
        panel.add_warning("Project requires attention", critical=True)
        assert panel.tabText(panel.currentIndex()) == "Warnings"
    finally:
        panel.deleteLater()


class _ControlledBackground:
    def __init__(self) -> None:
        self.cancelled: list[str] = []
        self.shutdown_called = False

    def submit(self, key, operation, succeeded, failed) -> None:
        self.pending = (key, operation, succeeded, failed)

    def submit_with_progress(
        self,
        key,
        owner_project_id,
        owner_entity_id,
        operation,
        progressed,
        succeeded,
        failed,
    ) -> None:
        self.pending_progress = (
            key,
            owner_project_id,
            owner_entity_id,
            operation,
            progressed,
            succeeded,
            failed,
        )

    def cancel(self, key: str) -> None:
        self.cancelled.append(key)

    def snapshot(self, key: str):
        del key
        return None

    def shutdown(self) -> None:
        self.shutdown_called = True


def test_job_row_cancel_and_project_close_use_background_boundary(
    tmp_path: Path, monkeypatch
) -> None:
    background = _ControlledBackground()
    base = ApplicationComposition.create_default()
    composition = ApplicationComposition(
        base.session_factory,
        base.selection,
        base.actions,
        _workspace_registry(background),
        background,
        UiPreferences(),
    )
    composition.close_guard_decider = lambda _presentation: ProjectCloseChoice.CLOSE_NOW
    window = create_main_window(composition)
    source_path = tmp_path / "source.png"
    source_path.write_bytes(b"inspection remains pending")
    from reconstellate_desktop.shell import main_window as main_window_module

    monkeypatch.setattr(
        main_window_module.QFileDialog,
        "getOpenFileName",
        lambda *_args, **_kwargs: (str(source_path), ""),
    )
    try:
        window.create_project_at(tmp_path / "project", "Jobs")
        window._choose_source()  # noqa: SLF001
        assert "source-registration" in window._active_job_ids  # noqa: SLF001
        window._operations.request_operation_action(  # noqa: SLF001
            "source-registration", "cancel"
        )
        assert background.cancelled == ["source-inspection"]
        window._choose_source()  # noqa: SLF001
        assert window.close_project()
        assert background.cancelled == ["source-inspection", "source-inspection"]
    finally:
        window.close()
    assert background.shutdown_called


class _CountingPreferences(UiPreferences):
    def __init__(self) -> None:
        super().__init__()
        self.save_count = 0

    def save(self) -> None:
        self.save_count += 1


def test_layout_changes_are_debounced_and_shutdown_flushes_preferences() -> None:
    composition = ApplicationComposition.create_default()
    preferences = _CountingPreferences()
    composition.preferences = preferences
    window = create_main_window(composition)
    try:
        window.show()
        QTest.qWait(400)
        preferences.save_count = 0
        window.resize(1000, 700)
        window.resize(1010, 710)
        window.resize(1020, 720)
        assert preferences.save_count == 0
        QTest.qWait(450)
        assert preferences.save_count == 1
    finally:
        window.close()
    assert preferences.save_count == 2


def test_dialog_controllers_create_cancel_open_without_native_dialog(
    tmp_path: Path, monkeypatch
) -> None:
    window = create_main_window(ApplicationComposition.create_default())
    project_root = tmp_path / "dialog-project"
    from reconstellate_desktop.shell import main_window as main_window_module

    try:
        monkeypatch.setattr(
            main_window_module.QFileDialog,
            "getExistingDirectory",
            lambda *_args, **_kwargs: "",
        )
        new_action = window.findChild(QAction, "project.new")
        open_action = window.findChild(QAction, "project.open")
        assert new_action is not None and open_action is not None
        new_action.trigger()
        assert window.project_summary is None

        monkeypatch.setattr(
            main_window_module.QFileDialog,
            "getExistingDirectory",
            lambda *_args, **_kwargs: str(project_root),
        )
        monkeypatch.setattr(
            main_window_module.QInputDialog,
            "getText",
            lambda *_args, **_kwargs: ("Dialog project", True),
        )
        new_action.trigger()
        created = window.project_summary
        assert created is not None
        assert window.close_project()
        open_action.trigger()
        assert window.project_summary is not None
        assert window.project_summary.project_id == created.project_id
    finally:
        window.close()


def test_duplicate_source_is_mapped_and_does_not_create_second_registration(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.png"
    _write_png(source_path)
    window = create_main_window(ApplicationComposition.create_default())
    try:
        window.create_project_at(tmp_path / "project", "Duplicate")
        window.register_source_path(source_path, (0,))
        with pytest.raises(DuplicateExternalSourceError) as captured:
            window.register_source_path(source_path, (0,))
        assert window.registered_source_count == 1
        mapped = map_desktop_error(captured.value)
        assert mapped.code is DesktopErrorCode.SOURCE_DUPLICATE
        assert "existing source" in mapped.recovery.casefold()
    finally:
        window.close()


def test_inspector_source_action_uses_canonical_registry_handler(tmp_path: Path) -> None:
    source_path = tmp_path / "source.png"
    _write_png(source_path)
    composition = ApplicationComposition.create_default()
    window = create_main_window(composition)
    invoked: list[str] = []
    try:
        window.create_project_at(tmp_path / "project", "Inspector actions")
        window.register_source_path(source_path, (0,))
        composition.actions.bind("source.check", lambda: invoked.append("source.check"))

        window._inspector._action_buttons["source.check"].click()  # noqa: SLF001

        assert invoked == ["source.check"]
        session = window._session  # noqa: SLF001
        assert session is not None
        source = session.services.source_pages.list_sources()[0]
        window._finish_source_registration(source)  # noqa: SLF001
        composition.selection.clear()
        result_button = window.findChild(
            QPushButton,
            f"result.source:{source.id}.open",
        )
        assert result_button is not None
        result_button.click()
        assert composition.selection.current is not None
        assert composition.selection.current.primary_id == source.id
        assert window.close_project()
        assert window._inspector.visible_action_ids == ()  # noqa: SLF001
    finally:
        window.close()


def test_project_open_does_not_silently_hash_registered_sources(tmp_path: Path) -> None:
    source_path = tmp_path / "source.png"
    _write_png(source_path)
    project_root = tmp_path / "project"
    window = create_main_window(ApplicationComposition.create_default())
    try:
        window.create_project_at(project_root, "Explicit checks")
        window.register_source_path(source_path, (0,))
        source_widget = window._source_widget  # noqa: SLF001
        assert source_widget is not None
        source = source_widget.source
        assert source is not None
        assert window.close_project()
        source_path.write_bytes(b"changed outside the project")

        window.open_project_at(project_root)
        session = window._session  # noqa: SLF001
        assert session is not None
        persisted = session.services.source_pages.list_sources()[0]
        assert persisted.availability is SourceAvailability.AVAILABLE
        checked = session.services.source_pages.check_source(source.id)
        assert checked.availability is SourceAvailability.CHANGED
    finally:
        window.close()


def test_project_reopen_routes_only_an_existing_saved_selection(tmp_path: Path) -> None:
    source_path = tmp_path / "source.png"
    _write_png(source_path)
    project_root = tmp_path / "project"
    composition = ApplicationComposition.create_default()
    window = create_main_window(composition)
    try:
        summary = window.create_project_at(project_root, "Safe selection restore")
        window.register_source_path(source_path, (0,))
        session = window._session  # noqa: SLF001
        assert session is not None
        source = session.services.source_pages.list_sources()[0]
        page = session.services.source_pages.list_pages(source.id)[0]
        region = session.services.source_pages.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(1.0, 1.0),
            PixelPoint(8.0, 6.0),
            "Restored profile",
        )
        window._refresh_sources()  # noqa: SLF001
        window._navigator.select_entity(SelectionKind.REGION, region.region_id)  # noqa: SLF001
        source_widget = window._source_widget  # noqa: SLF001
        assert source_widget is not None
        getattr(source_widget, "_layer_toggles")[CanvasLayerId.CANDIDATE].setChecked(False)
        getattr(source_widget, "_raster_opacity").setValue(37)
        assert window.close_project()

        window.open_project_at(project_root)
        assert composition.selection.current is not None
        assert composition.selection.current.primary_id == region.region_id
        assert window.active_workspace_id == "source-profile"
        source_widget = window._source_widget  # noqa: SLF001
        assert source_widget is not None
        assert not getattr(source_widget, "_layer_toggles")[CanvasLayerId.CANDIDATE].isChecked()
        assert getattr(source_widget, "_raster_opacity").value() == 37
        region_list = getattr(source_widget, "_region_list")
        for _ in range(20):
            if region_list.currentItem() is not None:
                break
            QTest.qWait(50)
        assert region_list.currentItem().data(Qt.ItemDataRole.UserRole) == region.region_id
        assert window.close_project()

        view = composition.preferences.project_view(str(summary.project_id))
        view.last_selection = {
            "kind": SelectionKind.CANDIDATE.value,
            "entity_id": "candidate-does-not-exist",
        }
        window.open_project_at(project_root)
        assert composition.selection.current is None
        assert view.last_selection is None
    finally:
        window.close()


def test_entity_refresh_clears_retired_source_selection_but_preserves_library_selection(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.png"
    _write_png(source_path)
    composition = ApplicationComposition.create_default()
    window = create_main_window(composition)
    try:
        summary = window.create_project_at(tmp_path / "project", "Targeted refresh")
        window.register_source_path(source_path, (0,))
        session = window._session  # noqa: SLF001
        assert session is not None
        source = session.services.source_pages.list_sources()[0]
        page = session.services.source_pages.list_pages(source.id)[0]
        region = session.services.source_pages.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(1.0, 1.0),
            PixelPoint(8.0, 6.0),
            "Temporary profile",
        )
        window._refresh_project_entities()  # noqa: SLF001
        composition.selection.select(
            SelectionContext(
                summary.project_id,
                SelectionKind.REGION,
                (region.region_id,),
                region.region_id,
                "test",
            )
        )
        assert window._navigator.has_entity(  # noqa: SLF001
            SelectionKind.REGION, region.region_id
        )

        session.services.source_pages.retire_region(region.revision_id)
        window._refresh_project_entities()  # noqa: SLF001

        assert composition.selection.current is None
        assert not window._navigator.has_entity(  # noqa: SLF001
            SelectionKind.REGION, region.region_id
        )

        profile_id = EntityId("library-profile-not-in-source-tree")
        profile_selection = SelectionContext(
            summary.project_id,
            SelectionKind.PROFILE,
            (profile_id,),
            profile_id,
            "test",
        )
        composition.selection.select(profile_selection)
        window._refresh_project_entities()  # noqa: SLF001
        assert composition.selection.current == profile_selection
    finally:
        window.close()


def test_entity_refresh_failure_enters_diagnosable_safe_state_and_can_recover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_path = tmp_path / "source.png"
    _write_png(source_path)
    composition = ApplicationComposition.create_default()
    window = create_main_window(composition)
    try:
        window.create_project_at(tmp_path / "project", "Safe refresh")
        window.register_source_path(source_path, (0,))
        session = window._session  # noqa: SLF001
        assert session is not None
        service = session.services.source_pages
        source = service.list_sources()[0]
        assert window._navigator.has_entity(SelectionKind.SOURCE, source.id)  # noqa: SLF001
        assert composition.selection.current is not None

        original_list_sources = service.list_sources

        def fail_projection() -> tuple[ExternalSource, ...]:
            raise TypeError("broken source presentation")

        monkeypatch.setattr(service, "list_sources", fail_projection)
        window._refresh_project_entities()  # noqa: SLF001

        assert composition.selection.current is None
        assert not window._navigator.has_entity(SelectionKind.SOURCE, source.id)  # noqa: SLF001
        assert not window._workspace_host.isEnabled()  # noqa: SLF001
        assert "TypeError: broken source presentation" in (
            window._operations.latest_technical_details() or ""  # noqa: SLF001
        )

        monkeypatch.setattr(service, "list_sources", original_list_sources)
        window._refresh_project_entities()  # noqa: SLF001
        assert window._workspace_host.isEnabled()  # noqa: SLF001
        assert window._navigator.has_entity(SelectionKind.SOURCE, source.id)  # noqa: SLF001
    finally:
        window.close()


def test_shell_refreshes_every_registered_entity_projection(tmp_path: Path) -> None:
    class RefreshProbe(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.refresh_count = 0
            self.callback = None

        def connect_entities_changed(self, callback) -> None:
            self.callback = callback

        def refresh_entities(self) -> None:
            self.refresh_count += 1

    window = create_main_window(ApplicationComposition.create_default())
    probe = RefreshProbe()
    try:
        window.create_project_at(tmp_path / "project", "Refresh projections")
        window._wire_workspace_root("refresh-probe", probe)  # noqa: SLF001

        window._refresh_project_entities()  # noqa: SLF001

        assert probe.refresh_count == 1
        assert probe.callback is not None
    finally:
        probe.deleteLater()
        window.close()


def test_invalid_offscreen_preferences_recover_and_reset_without_project_data() -> None:
    preferences = UiPreferences()
    preferences.window_geometry = "not-base64"
    preferences.window_state = "not-base64"
    composition = ApplicationComposition.create_default()
    composition.preferences = preferences
    window = create_main_window(composition)
    try:
        assert window.size().width() == WINDOW_SIZE[0]
        navigator = window.findChild(QDockWidget, NAVIGATOR_OBJECT_NAME)
        assert navigator is not None
        navigator.hide()
        window.reset_layout()
        assert not navigator.isHidden()
    finally:
        window.close()


def test_window_unsubscribes_selection_listener_on_shutdown() -> None:
    composition = ApplicationComposition.create_default()
    assert composition.selection.listener_count == 0
    window = create_main_window(composition)
    assert composition.selection.listener_count == 1
    window.close()
    assert composition.selection.listener_count == 0


def test_status_widgets_have_stable_ids_and_job_count_tracks_active_work() -> None:
    window = create_main_window(ApplicationComposition.create_default())
    try:
        for object_name in (
            PROJECT_STATUS_OBJECT_NAME,
            WORKSPACE_STATUS_OBJECT_NAME,
            SELECTION_STATUS_OBJECT_NAME,
            JOB_STATUS_OBJECT_NAME,
        ):
            assert window.findChild(QLabel, object_name) is not None
        job_status = window.findChild(QLabel, JOB_STATUS_OBJECT_NAME)
        assert job_status is not None and job_status.text() == "Jobs: 0"
        window._active_job_ids.add("test-job")  # noqa: SLF001
        window._update_action_state()  # noqa: SLF001
        assert job_status.text() == "Jobs: 1"
    finally:
        window.close()


def test_desktop_storage_imports_are_confined_to_composition_root() -> None:
    desktop_root = Path(__file__).parents[2] / "apps" / "desktop" / "src" / "reconstellate_desktop"
    violations: list[tuple[str, str]] = []
    for path in desktop_root.rglob("*.py"):
        if "composition" in path.parts or "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module.startswith("reconstellate_storage"):
                    violations.append((str(path.relative_to(desktop_root)), module))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("reconstellate_storage"):
                        violations.append((str(path.relative_to(desktop_root)), alias.name))
    assert violations == []


@pytest.mark.parametrize(
    ("error", "expected"),
    (
        (FileExistsError("manifest exists"), DesktopErrorCode.PROJECT_EXISTS),
        (FileNotFoundError("project missing"), DesktopErrorCode.PROJECT_MISSING),
        (FutureSchemaVersionError("future"), DesktopErrorCode.FUTURE_SCHEMA),
        (PermissionError("denied"), DesktopErrorCode.PERMISSION),
        (UnknownExternalSourceError("unknown"), DesktopErrorCode.SOURCE_UNKNOWN),
        (SourceIdentityMismatchError("different"), DesktopErrorCode.SOURCE_MISMATCH),
        (UnsupportedSourceMediaError("unsupported"), DesktopErrorCode.SOURCE_UNSUPPORTED),
        (
            DuplicateExternalSourceError(EntityId("existing-source")),
            DesktopErrorCode.SOURCE_DUPLICATE,
        ),
        (ValueError("invalid"), DesktopErrorCode.INVALID_INPUT),
        (OSError("I/O"), DesktopErrorCode.IO_FAILURE),
    ),
)
def test_project_and_source_contract_errors_have_stable_desktop_codes(
    error: Exception,
    expected: DesktopErrorCode,
) -> None:
    presentation = map_desktop_error(error)

    assert presentation.code is expected
    assert presentation.title
    assert presentation.message
    assert presentation.recovery
    assert type(error).__name__ in presentation.technical_details


def test_project_bootstrapper_create_open_and_missing_database_contract(tmp_path: Path) -> None:
    bootstrapper = ProjectBootstrapper()
    root = tmp_path / "project-contract"
    created = bootstrapper.create(root, "Contract")

    assert bootstrapper.open(root).manifest == created.manifest
    with pytest.raises(FileExistsError):
        bootstrapper.create(root, "Duplicate")
    with pytest.raises(FileNotFoundError):
        bootstrapper.open(tmp_path / "missing-project")

    created.database.path.unlink()
    with pytest.raises(FileNotFoundError, match="database is missing"):
        bootstrapper.open(root)


def test_project_bootstrapper_rejects_future_database_schema(tmp_path: Path) -> None:
    root = tmp_path / "future-project"
    created = ProjectBootstrapper().create(root, "Future")
    connection = sqlite3.connect(created.database.path)
    try:
        connection.execute(
            "INSERT INTO schema_migrations(version, name) VALUES (?, ?)",
            (CURRENT_SCHEMA_VERSION + 1, "future"),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(FutureSchemaVersionError):
        ProjectBootstrapper().open(root)
