from __future__ import annotations

import pytest
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.lifecycle_validation import apply_manual_edit_history
from reconstellate_core.profile_lifecycle import ManualEditOperationKind
from reconstellate_core.provenance import Uncertainty
from reconstellate_core.raster import Calibration, PixelPoint, RasterRegion
from reconstellate_core.sources import SourceAvailability
from reconstellate_core.units import LengthUnit
from reconstellate_services.profile_editing import ProfileEditingService
from reconstellate_services.profile_library import LocalProfileLibrary
from reconstellate_services.raster_digitisation import (
    ManualDigitisationRequest,
    ManualRasterDigitiser,
)
from reconstellate_services.source_workspace import SourceWorkspaceService
from reconstellate_storage.migrations import CURRENT_SCHEMA_VERSION, applied_schema_version
from reconstellate_storage.project_bootstrap import ProjectBootstrapper
from reconstellate_storage.repositories import (
    SQLiteExternalSourceRepository,
    SQLiteProfileRepository,
)


def test_project_bootstrap_creates_and_opens_versioned_package(tmp_path) -> None:
    project = ProjectBootstrapper().create(tmp_path / "demo-project", "Demo project")

    assert project.database.path.is_file()
    assert project.manifest.project_id.value
    with project.database.connect() as connection:
        assert applied_schema_version(connection) == CURRENT_SCHEMA_VERSION

    reopened = ProjectBootstrapper().open(project.root)
    assert reopened.manifest == project.manifest


def test_source_workspace_registers_checks_and_relinks_identical_file(tmp_path) -> None:
    project = ProjectBootstrapper().create(tmp_path / "demo-project", "Demo project")
    original_path = tmp_path / "scan.png"
    original_path.write_bytes(b"source-pixels")
    relinked_path = tmp_path / "moved-scan.png"
    relinked_path.write_bytes(b"source-pixels")

    with project.database.connect() as connection:
        repository = SQLiteExternalSourceRepository(connection)
        workspace = SourceWorkspaceService(repository)
        source = workspace.register(original_path)
        original_path.unlink()

        assert workspace.check(source.id).availability == SourceAvailability.MISSING
        relinked_source = workspace.relink(source.id, relinked_path)

        assert relinked_source.path == str(relinked_path.resolve())
        assert relinked_source.prior_paths == (str(original_path.resolve()),)
        assert repository.get(source.id) == relinked_source


def test_manual_digitisation_and_profile_editing_are_non_destructive(tmp_path) -> None:
    project = ProjectBootstrapper().create(tmp_path / "demo-project", "Demo project")
    source_id = EntityId("source-1")
    profile_region = RasterRegion(
        id=EntityId("profile-region"),
        source_id=source_id,
        page_index=0,
        top_left=PixelPoint(0.0, 0.0),
        bottom_right=PixelPoint(200.0, 100.0),
    )
    calibration = Calibration(
        id=EntityId("scale-1"),
        source_id=source_id,
        scale_region_id=EntityId("scale-region"),
        pixel_start=PixelPoint(0.0, 0.0),
        pixel_end=PixelPoint(100.0, 0.0),
        real_length=50.0,
        unit=LengthUnit.MILLIMETRE,
        uncertainty=Uncertainty(confidence=0.9),
    )
    request = ManualDigitisationRequest(
        profile_region=profile_region,
        calibration=calibration,
        trace_pixels=(PixelPoint(0.0, 0.0), PixelPoint(100.0, 40.0)),
        coordinate_frame_id=EntityId("profile-frame"),
    )

    with project.database.connect() as connection:
        repository = SQLiteProfileRepository(connection)
        observed = ManualRasterDigitiser().digitise_and_save(request, repository)
        session = ProfileEditingService().begin(observed.profile)
        session.replace_point(1, Point2D(50.0, -10.0))
        session.undo()
        session.redo()
        edited = ProfileEditingService().commit_and_save(session, repository)

        assert observed.profile.geometry.points == (Point2D(0.0, 0.0), Point2D(50.0, -20.0))
        assert edited.profile.geometry.points[1] == Point2D(50.0, -10.0)
        assert edited.provenance.parent_ids == (observed.profile.id,)
        assert edited.history.parent_entity_id == observed.profile.id
        assert edited.history.operations[0].kind is ManualEditOperationKind.REPLACE_POINT
        assert repository.get(observed.profile.id) == observed.profile
        assert repository.get(edited.profile.id) == edited.profile
        library_profile_ids = {
            profile.id for profile in LocalProfileLibrary(repository).list_profiles()
        }
        assert library_profile_ids == {edited.profile.id, observed.profile.id}


def test_profile_edit_session_rejects_removing_below_curve_minimum() -> None:
    profile = Profile2D(
        id=EntityId("profile-1"),
        geometry=Curve2D((Point2D(0.0, 0.0), Point2D(1.0, 1.0))),
        unit=LengthUnit.MILLIMETRE,
        coordinate_frame_id=EntityId("frame-1"),
    )
    session = ProfileEditingService().begin(profile)

    with pytest.raises(ValueError):
        session.remove_point(0)


def test_profile_edit_commit_builds_replayable_deterministic_history() -> None:
    profile = Profile2D(
        id=EntityId("profile-history"),
        geometry=Curve2D((Point2D(0.0, 0.0), Point2D(1.0, 1.0), Point2D(2.0, 2.0))),
        unit=LengthUnit.MILLIMETRE,
        coordinate_frame_id=EntityId("frame-history"),
    )
    parent_candidate_id = EntityId("candidate-history")
    session = ProfileEditingService().begin(profile, parent_candidate_id)
    session.replace_point(1, Point2D(1.0, 2.0))
    session.insert_point(2, Point2D(1.5, 2.5))
    session.remove_point(0)
    session.undo()
    session.redo()

    result = session.commit()

    assert tuple(operation.sequence for operation in result.history.operations) == (1, 2, 3)
    assert tuple(operation.kind for operation in result.history.operations) == (
        ManualEditOperationKind.REPLACE_POINT,
        ManualEditOperationKind.INSERT_POINT,
        ManualEditOperationKind.REMOVE_POINT,
    )
    assert result.history.parent_entity_id == parent_candidate_id
    assert apply_manual_edit_history(profile, result.history, result.profile.id) == result.profile


def test_profile_edit_commit_rejects_empty_or_fully_undone_history() -> None:
    profile = Profile2D(
        id=EntityId("profile-empty-history"),
        geometry=Curve2D((Point2D(0.0, 0.0), Point2D(1.0, 1.0))),
        unit=LengthUnit.MILLIMETRE,
        coordinate_frame_id=EntityId("frame-empty-history"),
    )
    session = ProfileEditingService().begin(profile)
    with pytest.raises(ValueError, match="at least one"):
        session.commit()

    session.replace_point(1, Point2D(2.0, 2.0))
    session.undo()
    with pytest.raises(ValueError, match="at least one"):
        session.commit()
