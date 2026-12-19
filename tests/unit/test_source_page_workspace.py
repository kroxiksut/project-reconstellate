from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from importlib import import_module
from pathlib import Path

import pytest
from reconstellate_core.evidence import RasterProfileEvidence
from reconstellate_core.frames import (
    AxisOrientation2D,
    CoordinateFrame2D,
    CoordinateHandedness2D,
    CoordinateTransform2D,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.pages import AffineTransform2D, RasterisationSnapshot
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.raster import PixelPoint, ProfileSectionSide, RasterRegionRole
from reconstellate_core.serialization import (
    raster_digitisation_run_from_dict,
    raster_profile_candidate_from_dict,
)
from reconstellate_core.staleness import RasterEvidenceStaleReason
from reconstellate_core.units import LengthUnit
from reconstellate_desktop.composition.raster_digitisation import OpenCVRasterDigitisationPort
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.accepted_profile_workflow import AcceptedProfileWorkflowService
from reconstellate_services.automatic_raster_digitisation import RasterDigitisationLaunchSnapshot
from reconstellate_services.source_workspace import (
    CandidateReviewStatus,
    DocumentInspection,
    DuplicateExternalSourceError,
    PageContentKind,
    PageInspection,
    RegionHasDependenciesError,
    RenderedPage,
    SourceAvailability,
    SourceIdentityMismatchError,
    SourceInspector,
    SourcePageWorkspaceService,
    SourceWorkspaceService,
)
from reconstellate_storage.migrations import apply_migrations
from reconstellate_storage.repositories import (
    SQLiteProfileLibraryRepository,
    SQLiteSourceDocumentRepository,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakePdfAdapter:
    def inspect(self, path: Path) -> DocumentInspection:
        assert path.suffix == ".pdf"
        snapshot = RasterisationSnapshot(
            "fake-pdf",
            "1",
            144.0,
            144.0,
            AffineTransform2D.identity(),
            (Parameter("colour_mode", "rgb"),),
        )
        return DocumentInspection(
            (
                PageInspection(0, 1000, 1400, PageContentKind.TEXT, snapshot, b"t0", "image/png"),
                PageInspection(
                    1, 1000, 1400, PageContentKind.GRAPHICAL, snapshot, b"t1", "image/png"
                ),
                PageInspection(2, 1000, 1400, PageContentKind.MIXED, snapshot, b"t2", "image/png"),
            )
        )

    def render(
        self,
        path: Path,
        page_index: int,
        rasterisation: RasterisationSnapshot | None,
    ) -> RenderedPage:
        assert rasterisation is not None
        return RenderedPage(page_index, 1000, 1400, "image/png", f"page-{page_index}".encode())


def make_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    return connection


def make_workspace(connection: sqlite3.Connection) -> SourcePageWorkspaceService:
    return SourcePageWorkspaceService(
        SQLiteSourceDocumentRepository(connection),
        {"application/pdf": FakePdfAdapter()},
    )


def test_selected_pages_register_atomically_and_add_without_source_duplication(tmp_path) -> None:
    path = tmp_path / "publication.pdf"
    path.write_bytes(b"fake-pdf-source")
    connection = make_connection()
    try:
        repository = SQLiteSourceDocumentRepository(connection)
        workspace = make_workspace(connection)
        prepared = workspace.prepare(path)

        with pytest.raises(ValueError, match="At least one"):
            workspace.register_selected_pages(prepared, ())
        assert repository.list_ids() == ()

        selected = workspace.register_selected_pages(prepared, (0, 2))
        added = workspace.add_selected_pages(prepared.source.id, (1,))

        assert [page.page_index for page in selected] == [0, 2]
        assert [page.page_index for page in added] == [1]
        assert repository.list_ids() == (prepared.source.id,)
        assert [page.page_index for page in repository.list_pages(prepared.source.id)] == [0, 1, 2]
        with pytest.raises(ValueError, match="already registered"):
            workspace.add_selected_pages(prepared.source.id, (1,))
    finally:
        connection.close()


def test_content_duplicate_is_rejected_before_a_second_atomic_write(tmp_path) -> None:
    first_path = tmp_path / "publication.pdf"
    duplicate_path = tmp_path / "copy.pdf"
    first_path.write_bytes(b"same-pdf-source")
    duplicate_path.write_bytes(b"same-pdf-source")
    connection = make_connection()
    try:
        workspace = make_workspace(connection)
        first = workspace.prepare(first_path)
        duplicate = workspace.prepare(duplicate_path)
        workspace.register_selected_pages(first, (0,))

        with pytest.raises(DuplicateExternalSourceError) as captured:
            workspace.register_selected_pages(duplicate, (1,))

        assert captured.value.existing_source_id == first.source.id
        assert workspace.list_sources() == (first.source,)
        assert [page.page_index for page in workspace.list_pages(first.source.id)] == [0]
    finally:
        connection.close()


def test_thumbnail_and_render_bytes_are_transient(tmp_path) -> None:
    path = tmp_path / "publication.pdf"
    path.write_bytes(b"fake-pdf-source")
    connection = make_connection()
    try:
        workspace = make_workspace(connection)
        prepared = workspace.prepare(path)
        page = workspace.register_selected_pages(prepared, (2,))[0]

        rendered = workspace.render_page(page.id)
        persisted = connection.execute(
            "SELECT payload_json FROM profile_core_entities WHERE entity_kind = 'raster_page'"
        ).fetchone()[0]

        assert rendered.image_bytes == b"page-2"
        assert prepared.inspection.pages[2].thumbnail_bytes == b"t2"
        assert "thumbnail" not in str(persisted)
        assert "image_bytes" not in str(persisted)
    finally:
        connection.close()


def test_source_and_selected_pages_roll_back_together(tmp_path) -> None:
    path = tmp_path / "publication.pdf"
    path.write_bytes(b"fake-pdf-source")
    connection = make_connection()
    try:
        repository = SQLiteSourceDocumentRepository(connection)
        workspace = make_workspace(connection)
        prepared = workspace.prepare(path)
        connection.execute(
            """
            CREATE TRIGGER fail_page BEFORE INSERT ON profile_core_entities
            WHEN NEW.entity_kind = 'raster_page'
            BEGIN SELECT RAISE(ABORT, 'page failure'); END
            """
        )
        connection.commit()

        with pytest.raises(sqlite3.IntegrityError, match="page failure"):
            workspace.register_selected_pages(prepared, (0,))

        assert repository.get(prepared.source.id) is None
        assert repository.list_pages(prepared.source.id) == ()
    finally:
        connection.close()


def test_changed_source_can_be_relinked_to_identical_content_with_persisted_history(
    tmp_path,
) -> None:
    original = tmp_path / "publication.pdf"
    replacement = tmp_path / "archive" / "publication.pdf"
    original.write_bytes(b"original-pdf-source")
    replacement.parent.mkdir()
    replacement.write_bytes(b"original-pdf-source")
    connection = make_connection()
    try:
        repository = SQLiteSourceDocumentRepository(connection)
        workspace = SourceWorkspaceService(repository)
        source = workspace.register(original)

        original.write_bytes(b"changed-pdf-source")
        changed = workspace.check(source.id)
        relinked = workspace.relink(source.id, replacement)
        reopened = repository.get(source.id)

        assert changed.availability is SourceAvailability.CHANGED
        assert relinked.availability is SourceAvailability.AVAILABLE
        assert relinked.path == str(replacement.resolve())
        assert relinked.prior_paths == (str(original.resolve()),)
        assert reopened == relinked
    finally:
        connection.close()


def test_relink_rejects_mismatch_missing_candidate_and_persistence_failure(tmp_path) -> None:
    original = tmp_path / "original.png"
    mismatch = tmp_path / "mismatch.png"
    identical = tmp_path / "identical.png"
    original.write_bytes(b"registered")
    mismatch.write_bytes(b"different")
    identical.write_bytes(b"registered")

    class Repository:
        def __init__(self) -> None:
            self.source = None
            self.fail_writes = False

        def save(self, source) -> None:
            if self.fail_writes:
                raise OSError("storage unavailable")
            self.source = source

        def get(self, source_id):
            return self.source if self.source is not None and self.source.id == source_id else None

        def list_ids(self):
            return () if self.source is None else (self.source.id,)

    repository = Repository()
    service = SourceWorkspaceService(repository)
    source = service.register(original)

    with pytest.raises(SourceIdentityMismatchError, match="fingerprint"):
        service.relink(source.id, mismatch)
    assert repository.source == source

    with pytest.raises(FileNotFoundError):
        service.relink(source.id, tmp_path / "missing.png")
    assert repository.source == source

    repository.fail_writes = True
    with pytest.raises(OSError, match="storage unavailable"):
        service.relink(source.id, identical)
    assert repository.source == source


def test_source_inspector_assigns_stable_cdr_media_type(tmp_path) -> None:
    path = tmp_path / "drawing.cdr"
    path.write_bytes(b"cdr")

    source = SourceInspector().inspect(path)

    assert source.media_type == "application/vnd.corel-draw"


def test_multiple_rois_axis_sides_and_exact_digitiser_request(tmp_path) -> None:
    path = tmp_path / "publication.pdf"
    path.write_bytes(b"fake-pdf-source")
    connection = make_connection()
    try:
        repository = SQLiteSourceDocumentRepository(connection)
        workspace = make_workspace(connection)
        prepared = workspace.prepare(path)
        page = workspace.register_selected_pages(prepared, (1,))[0]
        first = workspace.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(10.0, 10.0),
            PixelPoint(300.0, 500.0),
            "Left profile",
        )
        second = workspace.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(350.0, 10.0),
            PixelPoint(650.0, 500.0),
            "Right profile",
        )
        scale = workspace.create_region(
            page.id,
            RasterRegionRole.SCALE,
            PixelPoint(10.0, 600.0),
            PixelPoint(300.0, 700.0),
            "Common scale",
        )
        revised = workspace.revise_region(
            first.revision_id,
            PixelPoint(12.0, 12.0),
            PixelPoint(305.0, 505.0),
        )
        retired_scale = workspace.retire_region(scale.revision_id)
        first_axis = workspace.define_axis(
            revised,
            PixelPoint(100.0, 20.0),
            PixelPoint(100.0, 490.0),
            ProfileSectionSide.LEFT,
            Provenance("manual.axis", "test", parent_ids=(revised.revision_id,)),
        )
        second_axis = workspace.define_axis(
            second,
            PixelPoint(500.0, 20.0),
            PixelPoint(500.0, 490.0),
            ProfileSectionSide.RIGHT,
            Provenance("manual.axis", "test", parent_ids=(second.revision_id,)),
        )
        revised_axis = workspace.revise_axis(
            first_axis.revision_id,
            revised,
            PixelPoint(101.0, 20.0),
            PixelPoint(101.0, 490.0),
            ProfileSectionSide.LEFT,
            Provenance(
                "manual.axis",
                "test",
                parent_ids=(revised.revision_id, first_axis.revision_id),
            ),
        )
        raster_frame = CoordinateFrame2D(
            EntityId("raster-frame"),
            LengthUnit.PIXEL,
            AxisOrientation2D.IMAGE_Y_DOWN,
            CoordinateHandedness2D.RIGHT_HANDED,
        )
        profile_frame = CoordinateFrame2D(
            EntityId("profile-frame"),
            LengthUnit.PIXEL,
            AxisOrientation2D.CARTESIAN_Y_UP,
            CoordinateHandedness2D.RIGHT_HANDED,
            raster_frame.id,
        )
        transform = CoordinateTransform2D(
            EntityId("raster-to-profile"),
            raster_frame.id,
            profile_frame.id,
            1.0,
            0.0,
            0.0,
            -1.0,
            0.0,
            1400.0,
            Provenance("manual.frame", "test"),
        )
        repository.save_frame(raster_frame)
        repository.save_frame(profile_frame)
        repository.save_coordinate_transform(transform)
        evidence = RasterProfileEvidence(
            EntityId("workspace-evidence"),
            prepared.source.id,
            prepared.source.fingerprint,
            page.id,
            revised.region_id,
            revised.revision_id,
            revised_axis.axis_id,
            revised_axis.revision_id,
            raster_frame.id,
            profile_frame.id,
            transform.id,
            Provenance(
                "manual.raster-evidence",
                "test",
                parent_ids=(page.id, revised.revision_id, revised_axis.revision_id),
            ),
        )

        request = workspace.build_raster_request(
            evidence,
            RenderedPage(page.page_index, page.pixel_width, page.pixel_height, "image/png", b"png"),
        )

        assert scale.role is RasterRegionRole.SCALE
        assert retired_scale == scale
        assert repository.is_region_retired(scale.region_id)
        assert first_axis.section_side is ProfileSectionSide.LEFT
        assert second_axis.section_side is ProfileSectionSide.RIGHT
        assert request.evidence_id == evidence.id
        assert request.profile_region_revision_id == revised.revision_id
        assert request.axis_revision_id == revised_axis.revision_id
        assert request.section_side is ProfileSectionSide.LEFT
        assert request.region_top_left == revised.top_left
        assert request.axis_start == revised_axis.pixel_start
        assert request.raster.image_bytes == b"png"
        assert repository.list_axis_revisions(first_axis.axis_id) == (
            first_axis,
            revised_axis,
        )
        assert {axis.axis_id: axis for axis in repository.list_current_axes(page.id)} == {
            revised_axis.axis_id: revised_axis,
            second_axis.axis_id: second_axis,
        }
    finally:
        connection.close()


def test_two_frozen_pixel_requests_run_through_production_opencv_port(tmp_path) -> None:
    import numpy as np

    cv2 = import_module("cv2")

    path = tmp_path / "publication.pdf"
    path.write_bytes(b"fake-pdf-source")
    connection = make_connection()
    try:
        repository = SQLiteSourceDocumentRepository(connection)
        workspace = make_workspace(connection)
        prepared_source = workspace.prepare(path)
        page = workspace.register_selected_pages(prepared_source, (0,))[0]
        region = workspace.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(100.0, 100.0),
            PixelPoint(300.0, 400.0),
            "Profile",
        )
        axis = workspace.define_axis(
            region,
            PixelPoint(150.0, 120.0),
            PixelPoint(150.0, 380.0),
            ProfileSectionSide.RIGHT,
            Provenance("manual.axis", "test"),
        )
        second_region = workspace.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(400.0, 100.0),
            PixelPoint(600.0, 400.0),
            "Second profile",
        )
        second_axis = workspace.define_axis(
            second_region,
            PixelPoint(450.0, 120.0),
            PixelPoint(450.0, 380.0),
            ProfileSectionSide.RIGHT,
            Provenance("manual.axis", "test"),
        )
        image = np.full((page.pixel_height, page.pixel_width), 255, dtype=np.uint8)
        cv2.rectangle(image, (180, 150), (230, 350), 0, thickness=-1)
        cv2.rectangle(image, (480, 170), (540, 330), 0, thickness=-1)
        encoded, buffer = cv2.imencode(".png", image)
        assert encoded
        rendered_page = RenderedPage(
            page.page_index,
            page.pixel_width,
            page.pixel_height,
            "image/png",
            buffer.tobytes(),
        )
        requests = tuple(
            workspace.freeze_raster_request(
                profile_region_revision_id=profile_region.revision_id,
                axis_revision_id=profile_axis.revision_id,
                calibration_revision_id=None,
                pixel_only=True,
                rendered_page=rendered_page,
            )
            for profile_region, profile_axis in (
                (region, axis),
                (second_region, second_axis),
            )
        )
        port = OpenCVRasterDigitisationPort(repository)
        capability = port.capability()
        parameters = capability.effective_parameters({"target_component_rank": 0})
        snapshots = tuple(
            RasterDigitisationLaunchSnapshot(
                page.id,
                profile_region.region_id,
                profile_region.revision_id,
                profile_axis.axis_id,
                profile_axis.revision_id,
                profile_axis.section_side,
                None,
                None,
                True,
                capability.backend_id,
                capability.backend_version,
                parameters,
                request,
            )
            for profile_region, profile_axis, request in (
                (region, axis, requests[0]),
                (second_region, second_axis, requests[1]),
            )
        )

        results = tuple(port.prepare(snapshot) for snapshot in snapshots)

        assert all(result.candidates for result in results)
        assert all(
            {item.name: item.value for item in result.run.provenance.parameters}[
                "target_component_rank"
            ]
            == 0
            for result in results
        )
        assert all(
            {item.name: item.value for item in result.run.provenance.parameters}[
                "target_component_rank"
            ]
            == 0
            for result in results
        )
        assert len({result.run.evidence_id for result in results}) == 2
        assert all(repository.get_run(result.run.id) is None for result in results)
        for request, result in zip(requests, results, strict=True):
            evidence = repository.get_raster_evidence(request.evidence_id)
            assert evidence is not None and evidence.is_pixel_only
            transform = repository.get_coordinate_transform(evidence.coordinate_transform_id)
            assert transform is not None and transform.reverses_orientation
            assert all(candidate.evidence_id == evidence.id for candidate in result.candidates)
            port.persist(result)
            assert repository.get_run(result.run.id) == result.run
        reviews = workspace.list_candidate_reviews(page.id)
        assert {review.evidence.profile_region_id for review in reviews} == {
            region.region_id,
            second_region.region_id,
        }
    finally:
        connection.close()


def test_calibration_revisions_follow_exact_scale_region_revision(tmp_path) -> None:
    path = tmp_path / "publication.pdf"
    path.write_bytes(b"fake-pdf-source")
    connection = make_connection()
    try:
        repository = SQLiteSourceDocumentRepository(connection)
        workspace = make_workspace(connection)
        prepared = workspace.prepare(path)
        page = workspace.register_selected_pages(prepared, (0,))[0]
        scale = workspace.create_region(
            page.id,
            RasterRegionRole.SCALE,
            PixelPoint(10.0, 10.0),
            PixelPoint(200.0, 80.0),
            "Scale 1",
        )
        first = workspace.define_calibration(
            scale,
            PixelPoint(20.0, 40.0),
            PixelPoint(120.0, 40.0),
            10.0,
            LengthUnit.CENTIMETRE,
        )
        revised_scale = workspace.revise_region(
            scale.revision_id,
            PixelPoint(8.0, 8.0),
            PixelPoint(210.0, 90.0),
        )
        revised = workspace.revise_calibration(
            first.revision_id,
            revised_scale,
            PixelPoint(20.0, 42.0),
            PixelPoint(170.0, 42.0),
            15.0,
            LengthUnit.CENTIMETRE,
            0.1,
        )

        assert revised.revision == 2
        assert revised.scale_region_revision_id == revised_scale.revision_id
        assert revised.units_per_pixel == pytest.approx(0.1)
        assert repository.list_calibration_revisions(first.calibration_id) == (
            first,
            revised,
        )
        assert repository.list_current_calibrations(page.id) == (revised,)
        with pytest.raises(ValueError, match="within"):
            workspace.revise_calibration(
                revised.revision_id,
                revised_scale,
                PixelPoint(0.0, 0.0),
                PixelPoint(170.0, 42.0),
                15.0,
                LengthUnit.CENTIMETRE,
            )
    finally:
        connection.close()


def test_calibration_segment_value_and_duplicate_are_independent_hypotheses(tmp_path) -> None:
    path = tmp_path / "publication.pdf"
    path.write_bytes(b"fake-pdf-source")
    connection = make_connection()
    try:
        workspace = make_workspace(connection)
        prepared = workspace.prepare(path)
        page = workspace.register_selected_pages(prepared, (0,))[0]
        scale = workspace.create_region(
            page.id,
            RasterRegionRole.SCALE,
            PixelPoint(10.0, 10.0),
            PixelPoint(250.0, 100.0),
        )
        first = workspace.define_calibration(
            scale,
            PixelPoint(20.0, 40.0),
            PixelPoint(120.0, 40.0),
            10.0,
            LengthUnit.CENTIMETRE,
            0.2,
        )

        segment = workspace.revise_calibration_segment(
            first.revision_id,
            scale,
            PixelPoint(25.0, 45.0),
            PixelPoint(225.0, 45.0),
        )
        value = workspace.revise_calibration_value(
            segment.revision_id,
            scale,
            1.0,
            LengthUnit.METRE,
            0.01,
        )
        duplicate = workspace.duplicate_calibration(value.revision_id)

        assert (segment.real_length, segment.unit, segment.real_length_uncertainty) == (
            first.real_length,
            first.unit,
            first.real_length_uncertainty,
        )
        assert (value.pixel_start, value.pixel_end) == (
            segment.pixel_start,
            segment.pixel_end,
        )
        assert value.revision == 3
        assert duplicate.calibration_id != value.calibration_id
        assert duplicate.revision == 1
        assert workspace.calibration_dependency_summary(value.revision_id).total == 0
        assert workspace.calibration_dependency_summary(duplicate.revision_id).total == 0
        assert set(workspace.list_current_calibrations(page.id)) == {value, duplicate}
    finally:
        connection.close()


def test_calibration_selection_validates_role_page_source_reuse_and_reopen(tmp_path) -> None:
    first_path = tmp_path / "publication.pdf"
    second_path = tmp_path / "other.pdf"
    first_path.write_bytes(b"first-pdf-source")
    second_path.write_bytes(b"second-pdf-source")
    connection = make_connection()
    try:
        workspace = make_workspace(connection)
        first_source = workspace.prepare(first_path)
        page_zero, page_one = workspace.register_selected_pages(first_source, (0, 1))
        second_source = workspace.prepare(second_path)
        other_page = workspace.register_selected_pages(second_source, (0,))[0]
        scale = workspace.create_region(
            page_zero.id,
            RasterRegionRole.SCALE,
            PixelPoint(10.0, 10.0),
            PixelPoint(200.0, 80.0),
        )
        calibration = workspace.define_calibration(
            scale,
            PixelPoint(20.0, 40.0),
            PixelPoint(120.0, 40.0),
            10.0,
            LengthUnit.CENTIMETRE,
        )
        first_profile = workspace.create_region(
            page_zero.id,
            RasterRegionRole.PROFILE,
            PixelPoint(10.0, 100.0),
            PixelPoint(300.0, 600.0),
        )
        second_profile = workspace.create_region(
            page_zero.id,
            RasterRegionRole.PROFILE,
            PixelPoint(320.0, 100.0),
            PixelPoint(600.0, 600.0),
        )
        other_page_profile = workspace.create_region(
            page_one.id,
            RasterRegionRole.PROFILE,
            PixelPoint(10.0, 100.0),
            PixelPoint(300.0, 600.0),
        )
        other_source_profile = workspace.create_region(
            other_page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(10.0, 100.0),
            PixelPoint(300.0, 600.0),
        )

        first_link = workspace.prepare_calibration_selection(
            first_profile.revision_id, calibration.revision_id
        )
        second_link = workspace.prepare_calibration_selection(
            second_profile.revision_id, calibration.revision_id
        )
        reopened = make_workspace(connection).prepare_calibration_selection(
            first_profile.revision_id, calibration.revision_id
        )

        assert first_link.calibration_id == second_link.calibration_id
        assert reopened == first_link
        with pytest.raises(ValueError, match="profile ROI"):
            workspace.prepare_calibration_selection(scale.revision_id, calibration.revision_id)
        with pytest.raises(ValueError, match="same source page"):
            workspace.prepare_calibration_selection(
                other_page_profile.revision_id, calibration.revision_id
            )
        with pytest.raises(ValueError, match="same source page"):
            workspace.prepare_calibration_selection(
                other_source_profile.revision_id, calibration.revision_id
            )
    finally:
        connection.close()


def test_calibration_and_axis_changes_project_stale_without_mutating_evidence(tmp_path) -> None:
    path = tmp_path / "publication.pdf"
    replacement = tmp_path / "archive" / "publication.pdf"
    mismatch = tmp_path / "other.pdf"
    path.write_bytes(b"fake-pdf-source")
    replacement.parent.mkdir()
    replacement.write_bytes(b"fake-pdf-source")
    mismatch.write_bytes(b"different-pdf-source")
    connection = make_connection()
    try:
        repository = SQLiteSourceDocumentRepository(connection)
        workspace = make_workspace(connection)
        prepared = workspace.prepare(path)
        page = workspace.register_selected_pages(prepared, (0,))[0]
        profile = workspace.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(10.0, 10.0),
            PixelPoint(400.0, 600.0),
        )
        scale = workspace.create_region(
            page.id,
            RasterRegionRole.SCALE,
            PixelPoint(10.0, 700.0),
            PixelPoint(300.0, 800.0),
        )
        axis = workspace.define_axis(
            profile,
            PixelPoint(100.0, 20.0),
            PixelPoint(100.0, 590.0),
            ProfileSectionSide.LEFT,
            Provenance("manual.axis", "test", parent_ids=(profile.revision_id,)),
        )
        calibration = workspace.define_calibration(
            scale,
            PixelPoint(20.0, 750.0),
            PixelPoint(220.0, 750.0),
            20.0,
            LengthUnit.CENTIMETRE,
        )
        raster_frame = CoordinateFrame2D(
            EntityId("stale-raster-frame"),
            LengthUnit.PIXEL,
            AxisOrientation2D.IMAGE_Y_DOWN,
            CoordinateHandedness2D.RIGHT_HANDED,
        )
        profile_frame = CoordinateFrame2D(
            EntityId("stale-profile-frame"),
            LengthUnit.CENTIMETRE,
            AxisOrientation2D.CARTESIAN_Y_UP,
            CoordinateHandedness2D.RIGHT_HANDED,
            raster_frame.id,
        )
        transform = CoordinateTransform2D(
            EntityId("stale-transform"),
            raster_frame.id,
            profile_frame.id,
            0.1,
            0.0,
            0.0,
            -0.1,
            0.0,
            140.0,
            Provenance("manual.frame", "test"),
        )
        repository.save_frame(raster_frame)
        repository.save_frame(profile_frame)
        repository.save_coordinate_transform(transform)
        evidence = RasterProfileEvidence(
            EntityId("stale-evidence"),
            prepared.source.id,
            prepared.source.fingerprint,
            page.id,
            profile.region_id,
            profile.revision_id,
            axis.axis_id,
            axis.revision_id,
            raster_frame.id,
            profile_frame.id,
            transform.id,
            Provenance("manual.raster-evidence", "test"),
            calibration.calibration_id,
            calibration.revision_id,
            scale.region_id,
            scale.revision_id,
        )
        repository.save_raster_evidence(evidence)
        run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
        run = replace(
            run,
            evidence_id=evidence.id,
            provenance=replace(run.provenance, parent_ids=(evidence.id,)),
        )
        candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        candidate = replace(
            candidate,
            run_id=run.id,
            evidence_id=evidence.id,
            profile=replace(
                candidate.profile,
                coordinate_frame_id=profile_frame.id,
                unit=profile_frame.unit,
            ),
            provenance=replace(
                candidate.provenance,
                parent_ids=(run.id, evidence.id),
            ),
        )
        repository.save_run_with_candidates(run, (candidate,))

        current_review = workspace.list_candidate_reviews(page.id)
        assert len(current_review) == 1
        assert current_review[0].status is CandidateReviewStatus.AWAITING
        assert current_review[0].coordinate_transform == transform
        snapshot = workspace.prepare_candidate_review(candidate.id)
        assert snapshot.raster_bytes == b"page-0"
        assert snapshot.raster_unavailable_reason is None
        library = AcceptedProfileLibraryService(SQLiteProfileLibraryRepository(connection))
        accepted = AcceptedProfileWorkflowService(repository, library).accept_and_register(
            candidate,
            prepared.source.id,
            "Accepted publication profile",
        )

        path.unlink()
        missing_source = workspace.check_source(prepared.source.id)
        assert missing_source.availability is SourceAvailability.MISSING
        missing_snapshot = workspace.prepare_candidate_review(candidate.id)
        assert missing_snapshot.raster_bytes is None
        assert "missing" in (missing_snapshot.raster_unavailable_reason or "")
        assert library.get(accepted.metadata.profile_id) is not None

        with pytest.raises(SourceIdentityMismatchError, match="fingerprint"):
            workspace.relink_source(prepared.source.id, mismatch)
        assert repository.get_raster_evidence(evidence.id) == evidence
        assert library.get(accepted.metadata.profile_id) is not None

        relinked = workspace.relink_source(prepared.source.id, replacement)
        restored_snapshot = workspace.prepare_candidate_review(candidate.id)
        assert relinked.availability is SourceAvailability.AVAILABLE
        assert restored_snapshot.raster_bytes == b"page-0"
        assert restored_snapshot.raster_unavailable_reason is None
        assert repository.get_raster_evidence(evidence.id) == evidence
        assert library.get(accepted.metadata.profile_id) is not None

        summary = workspace.calibration_dependency_summary(calibration.revision_id)
        assert summary.profile_regions == 1
        assert summary.evidence == 1
        assert not workspace.evaluate_raster_evidence_freshness(evidence.id).is_stale

        revised_calibration = workspace.revise_calibration_value(
            calibration.revision_id,
            scale,
            25.0,
            LengthUnit.CENTIMETRE,
        )
        revised_axis = workspace.revise_axis(
            axis.revision_id,
            profile,
            PixelPoint(101.0, 20.0),
            PixelPoint(101.0, 590.0),
            ProfileSectionSide.RIGHT,
            Provenance("manual.axis", "test", parent_ids=(axis.revision_id,)),
        )

        freshness = workspace.evaluate_raster_evidence_freshness(evidence.id)
        assert freshness.reasons == {
            RasterEvidenceStaleReason.CALIBRATION_REVISION_CHANGED,
            RasterEvidenceStaleReason.AXIS_REVISION_CHANGED,
        }
        stale_review = workspace.list_candidate_reviews(page.id)
        assert stale_review[0].status is CandidateReviewStatus.STALE
        assert stale_review[0].stale_reasons == freshness.reasons
        assert workspace.list_page_evidence_freshness(page.id) == (freshness,)
        assert repository.get_raster_evidence(evidence.id) == evidence
        assert revised_calibration.supersedes_revision_id == calibration.revision_id
        assert revised_axis.supersedes_revision_id == axis.revision_id
    finally:
        connection.close()


def test_region_editing_clamps_bounds_enforces_minimum_and_preserves_size_on_nudge(
    tmp_path,
) -> None:
    path = tmp_path / "publication.pdf"
    path.write_bytes(b"fake-pdf-source")
    connection = make_connection()
    try:
        workspace = make_workspace(connection)
        prepared = workspace.prepare(path)
        page = workspace.register_selected_pages(prepared, (0,))[0]

        region = workspace.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(-20.0, 200.0),
            PixelPoint(1200.0, -10.0),
            "Clamped",
        )
        assert region.top_left == PixelPoint(0.0, 0.0)
        assert region.bottom_right == PixelPoint(1000.0, 200.0)

        with pytest.raises(ValueError, match="at least 2×2"):
            workspace.create_region(
                page.id,
                RasterRegionRole.PROFILE,
                PixelPoint(999.0, 100.0),
                PixelPoint(1200.0, 101.0),
            )

        small = workspace.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(10.0, 10.0),
            PixelPoint(30.0, 40.0),
            "Movable",
        )
        nudged = workspace.nudge_region(small.revision_id, -100.0, 2000.0)
        assert nudged.top_left == PixelPoint(0.0, 1370.0)
        assert nudged.bottom_right == PixelPoint(20.0, 1400.0)
    finally:
        connection.close()


def test_region_rename_duplicate_and_dependency_guard_are_service_owned(tmp_path) -> None:
    path = tmp_path / "publication.pdf"
    path.write_bytes(b"fake-pdf-source")
    connection = make_connection()
    try:
        workspace = make_workspace(connection)
        prepared = workspace.prepare(path)
        page = workspace.register_selected_pages(prepared, (1,))[0]
        region = workspace.create_region(
            page.id,
            RasterRegionRole.PROFILE,
            PixelPoint(10.0, 10.0),
            PixelPoint(300.0, 500.0),
            "Profile 1",
        )
        renamed = workspace.rename_region(region.revision_id, "Rim profile")
        axis = workspace.define_axis(
            renamed,
            PixelPoint(100.0, 20.0),
            PixelPoint(100.0, 490.0),
            ProfileSectionSide.LEFT,
            Provenance("manual.axis", "test", parent_ids=(renamed.revision_id,)),
        )

        duplicate = workspace.duplicate_region(renamed.revision_id)
        original_summary = workspace.region_dependency_summary(renamed.revision_id)
        duplicate_summary = workspace.region_dependency_summary(duplicate.revision_id)

        assert renamed.revision == 2
        assert duplicate.region_id != renamed.region_id
        assert duplicate.revision_id != renamed.revision_id
        assert duplicate.label == "Rim profile copy"
        assert duplicate.role is renamed.role
        assert (duplicate.top_left, duplicate.bottom_right) == (
            renamed.top_left,
            renamed.bottom_right,
        )
        assert original_summary.axes == 1
        assert original_summary.total == 1
        assert duplicate_summary.total == 0
        assert workspace.list_current_axes(page.id) == (axis,)
        with pytest.raises(RegionHasDependenciesError) as captured:
            workspace.retire_region(renamed.revision_id)
        assert captured.value.summary == original_summary
        assert workspace.retire_region(renamed.revision_id, confirm_dependencies=True) == renamed
    finally:
        connection.close()
