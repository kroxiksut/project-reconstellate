from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from reconstellate_core.evidence import RasterProfileEvidence
from reconstellate_core.frames import (
    AxisOrientation2D,
    CoordinateFrame2D,
    CoordinateHandedness2D,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.pages import RasterPageReference
from reconstellate_core.raster import PixelPoint, RasterRegionRevision, RasterRegionRole
from reconstellate_core.review import ProfileReviewOutcome
from reconstellate_core.serialization import (
    calibration_revision_from_dict,
    coordinate_frame2d_from_dict,
    coordinate_transform2d_from_dict,
    external_source_from_dict,
    manual_edit_history_from_dict,
    observed_profile_v2_from_dict,
    profile_review_decision_from_dict,
    raster_digitisation_run_from_dict,
    raster_page_reference_from_dict,
    raster_profile_axis_evidence_from_dict,
    raster_profile_candidate_from_dict,
    raster_profile_evidence_from_dict,
    raster_region_revision_from_dict,
)
from reconstellate_core.staleness import (
    RasterEvidenceStaleReason,
    RasterEvidenceState,
    evaluate_raster_evidence_staleness,
)
from reconstellate_core.units import LengthUnit
from reconstellate_services.profile_editing import ProfileEditingService
from reconstellate_services.profile_review import ProfileReviewService
from reconstellate_storage.migrations import MIGRATIONS, Migration, apply_migrations
from reconstellate_storage.repositories import (
    MissingGraphReferenceError,
    RevisionConflictError,
    SQLiteExternalSourceRepository,
    SQLiteProfileGraphRepository,
    SQLiteSourceDocumentRepository,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    return connection


def populate_inputs(
    connection: sqlite3.Connection,
) -> tuple[SQLiteProfileGraphRepository, RasterPageReference, RasterProfileEvidence]:
    source = external_source_from_dict(load("external_source.json"))
    page = raster_page_reference_from_dict(load("raster_page_reference_v1.json"))
    profile_region = raster_region_revision_from_dict(load("raster_region_revision_v1.json"))
    profile_region = replace(
        profile_region,
        top_left=PixelPoint(profile_region.top_left.x, 10.0),
        bottom_right=PixelPoint(profile_region.bottom_right.x, 200.0),
    )
    scale_region = RasterRegionRevision(
        region_id=EntityId("region-v2-02"),
        revision_id=EntityId("region-v2-02-revision-01"),
        page_id=page.id,
        role=RasterRegionRole.SCALE,
        top_left=PixelPoint(20.0, 30.0),
        bottom_right=PixelPoint(150.0, 60.0),
        revision=1,
        label="Scale",
    )
    calibration = calibration_revision_from_dict(load("calibration_revision_v1.json"))
    axis = raster_profile_axis_evidence_from_dict(load("raster_profile_axis_evidence_v1.json"))
    image_frame = CoordinateFrame2D(
        id=EntityId("image-frame-v2-01"),
        unit=LengthUnit.PIXEL,
        axis_orientation=AxisOrientation2D.IMAGE_Y_DOWN,
        handedness=CoordinateHandedness2D.RIGHT_HANDED,
    )
    profile_frame = coordinate_frame2d_from_dict(load("coordinate_frame2d_v1.json"))
    transform = coordinate_transform2d_from_dict(load("coordinate_transform2d_v1.json"))
    evidence = raster_profile_evidence_from_dict(load("raster_profile_evidence_v1.json"))

    SQLiteExternalSourceRepository(connection).save(source)
    repository = SQLiteProfileGraphRepository(connection)
    repository.save_page(page)
    repository.append_region_revision(profile_region, None)
    repository.append_region_revision(scale_region, None)
    repository.append_calibration_revision(calibration, None)
    repository.append_axis_revision(axis, None)
    repository.save_frame(image_frame)
    repository.save_frame(profile_frame)
    repository.save_coordinate_transform(transform)
    repository.save_raster_evidence(evidence)
    return repository, page, evidence


def test_migration_v3_reopens_complete_candidate_and_acceptance_graph() -> None:
    connection = make_connection()
    try:
        repository, page, evidence = populate_inputs(connection)
        run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
        candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        decision = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
        history = manual_edit_history_from_dict(load("manual_edit_history_v1.json"))
        observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))

        repository.save_run_with_candidates(run, (candidate,))
        repository.save_review_result(decision, observed, history)

        assert repository.list_pages(page.source_id) == (page,)
        assert repository.get_run(run.id) == run
        assert repository.list_candidates(run.id) == (candidate,)
        assert repository.list_review_decisions(candidate.id) == (decision,)
        assert repository.get_observed_profile(observed.id) == observed
        assert repository.get_run(run.id).evidence_id == evidence.id  # type: ignore[union-attr]
        storage_types = {
            str(row[2]).lower()
            for row in connection.execute("PRAGMA table_info(profile_core_entities)")
        }
        assert "blob" not in storage_types
    finally:
        connection.close()


def test_raster_execution_context_rolls_back_every_coordinate_entity() -> None:
    connection = make_connection()
    try:
        repository, _page, evidence = populate_inputs(connection)
        raster_frame = CoordinateFrame2D(
            EntityId("atomic-raster-frame"),
            LengthUnit.PIXEL,
            AxisOrientation2D.IMAGE_Y_DOWN,
            CoordinateHandedness2D.LEFT_HANDED,
        )
        profile_frame = CoordinateFrame2D(
            EntityId("atomic-profile-frame"),
            LengthUnit.MILLIMETRE,
            AxisOrientation2D.CARTESIAN_Y_UP,
            CoordinateHandedness2D.RIGHT_HANDED,
            raster_frame.id,
        )
        existing_transform = repository.get_coordinate_transform(
            evidence.coordinate_transform_id
        )
        assert existing_transform is not None
        transform = replace(
            existing_transform,
            id=EntityId("atomic-transform"),
            source_frame_id=raster_frame.id,
            target_frame_id=profile_frame.id,
        )
        invalid_evidence = replace(
            evidence,
            id=EntityId("atomic-evidence"),
            axis_revision_id=EntityId("missing-axis-revision"),
            raster_frame_id=raster_frame.id,
            profile_frame_id=profile_frame.id,
            coordinate_transform_id=transform.id,
        )

        with pytest.raises(MissingGraphReferenceError, match="axis"):
            repository.save_raster_execution_context(
                raster_frame,
                profile_frame,
                transform,
                invalid_evidence,
            )

        assert repository.get_frame(raster_frame.id) is None
        assert repository.get_frame(profile_frame.id) is None
        assert repository.get_coordinate_transform(transform.id) is None
        assert repository.get_raster_evidence(invalid_evidence.id) is None
    finally:
        connection.close()


def test_source_repository_summarises_complete_region_dependency_graph() -> None:
    connection = make_connection()
    try:
        repository, _page, evidence = populate_inputs(connection)
        run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
        candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        decision = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
        history = manual_edit_history_from_dict(load("manual_edit_history_v1.json"))
        observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
        repository.save_run_with_candidates(run, (candidate,))
        repository.save_review_result(decision, observed, history)

        counts = SQLiteSourceDocumentRepository(connection).region_dependency_counts(
            evidence.profile_region_id
        )

        assert counts == {
            "axes": 1,
            "calibrations": 0,
            "evidence": 1,
            "runs": 1,
            "candidates": 1,
            "reviews": 1,
            "accepted_profiles": 1,
            "manual_histories": 1,
        }
    finally:
        connection.close()


def test_profile_review_service_persists_and_reopens_edited_acceptance() -> None:
    connection = make_connection()
    try:
        repository, _, _ = populate_inputs(connection)
        run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
        candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        repository.save_run_with_candidates(run, (candidate,))
        edit_session = ProfileEditingService().begin(candidate.profile, candidate.id)
        edit_session.replace_point(
            1,
            replace(candidate.profile.geometry.points[1], x=14.0),
        )

        accepted = ProfileReviewService().accept(
            candidate,
            repository,
            edited=edit_session.commit(),
            note="Compared with raster evidence",
        )

        assert accepted.observed is not None
        assert repository.list_review_decisions(candidate.id) == (accepted.decision,)
        assert repository.get_observed_profile(accepted.observed.id) == accepted.observed

        repeated = ProfileReviewService().accept(candidate, repository)
        assert repeated.persisted is False
        assert repository.list_review_decisions(candidate.id) == (accepted.decision,)

        rejected = ProfileReviewService().reject(candidate, repository)
        assert rejected.decision.sequence == 2
        assert repository.list_review_decisions(candidate.id) == (
            accepted.decision,
            rejected.decision,
        )
    finally:
        connection.close()


def test_revision_append_is_optimistic_and_immutable() -> None:
    connection = make_connection()
    try:
        repository, _, _ = populate_inputs(connection)
        first = raster_region_revision_from_dict(load("raster_region_revision_v1.json"))
        second = replace(
            first,
            revision_id=EntityId("region-v2-01-revision-02"),
            revision=2,
            supersedes_revision_id=first.revision_id,
        )
        repository.append_region_revision(second, first.revision_id)

        assert repository.get_region_revision(second.revision_id) == second
        assert repository.list_region_revisions(first.region_id)[-1] == second

        with pytest.raises(RevisionConflictError):
            repository.append_region_revision(
                replace(
                    second,
                    revision_id=EntityId("region-v2-01-revision-03"),
                    revision=3,
                    supersedes_revision_id=first.revision_id,
                ),
                first.revision_id,
            )
        page = raster_page_reference_from_dict(load("raster_page_reference_v1.json"))
        with pytest.raises(sqlite3.IntegrityError):
            repository.save_page(page)
    finally:
        connection.close()


def test_one_source_supports_multiple_pages_regions_and_calibrations() -> None:
    connection = make_connection()
    try:
        repository, first_page, _ = populate_inputs(connection)
        second_page = replace(first_page, id=EntityId("page-v1-02"), page_index=3)
        repository.save_page(second_page)
        second_profile = RasterRegionRevision(
            region_id=EntityId("region-v2-03"),
            revision_id=EntityId("region-v2-03-revision-01"),
            page_id=first_page.id,
            role=RasterRegionRole.PROFILE,
            top_left=PixelPoint(300.0, 20.0),
            bottom_right=PixelPoint(500.0, 200.0),
            revision=1,
            label="Second profile",
        )
        repository.append_region_revision(second_profile, None)
        first_calibration = calibration_revision_from_dict(load("calibration_revision_v1.json"))
        alternative = replace(
            first_calibration,
            calibration_id=EntityId("calibration-v2-02"),
            revision_id=EntityId("calibration-v2-02-revision-01"),
            real_length=100.0,
        )
        repository.append_calibration_revision(alternative, None)

        assert repository.list_pages(first_page.source_id) == (first_page, second_page)
        assert repository.get_region_revision(second_profile.revision_id) == second_profile
        assert repository.get_calibration_revision(alternative.revision_id) == alternative
        assert repository.list_calibration_revisions(alternative.calibration_id) == (alternative,)
    finally:
        connection.close()


def test_review_acceptance_write_rolls_back_as_one_aggregate() -> None:
    connection = make_connection()
    try:
        repository, _, _ = populate_inputs(connection)
        run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
        candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        decision = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
        history = manual_edit_history_from_dict(load("manual_edit_history_v1.json"))
        observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
        repository.save_run_with_candidates(run, (candidate,))
        connection.execute(
            """
            CREATE TRIGGER fail_observed_profile
            BEFORE INSERT ON profile_core_entities
            WHEN NEW.entity_kind = 'observed_profile'
            BEGIN SELECT RAISE(ABORT, 'injected failure'); END
            """
        )
        connection.commit()

        with pytest.raises(sqlite3.IntegrityError, match="injected failure"):
            repository.save_review_result(decision, observed, history)

        assert repository.list_review_decisions(candidate.id) == ()
        assert repository.get_observed_profile(observed.id) is None
        history_count = connection.execute(
            "SELECT COUNT(*) FROM profile_core_entities WHERE entity_kind = 'manual_edit_history'"
        ).fetchone()[0]
        assert history_count == 0
    finally:
        connection.close()


def test_storage_reopens_ordered_multiple_candidates() -> None:
    connection = make_connection()
    try:
        repository, _, _ = populate_inputs(connection)
        run = raster_digitisation_run_from_dict(load("raster_digitisation_run_ambiguous_v1.json"))
        first = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        second = raster_profile_candidate_from_dict(load("raster_profile_candidate_rank2_v1.json"))

        repository.save_run_with_candidates(run, (first, second))

        assert repository.list_candidates(run.id) == (first, second)
        assert repository.list_candidates(run.id)[0].provenance.uncertainty is not None
        assert repository.list_candidates(run.id)[1].provenance.uncertainty is None
    finally:
        connection.close()


def test_clean_acceptance_then_rejection_remain_append_only() -> None:
    connection = make_connection()
    try:
        repository, _, _ = populate_inputs(connection)
        run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
        candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        accepted = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
        observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
        clean = replace(
            observed,
            profile=replace(
                candidate.profile,
                id=EntityId("clean-observed-profile-geometry"),
            ),
            provenance=replace(observed.provenance, manual_history_id=None),
        )
        rejected = replace(
            accepted,
            id=EntityId("decision-v2-02"),
            outcome=ProfileReviewOutcome.REJECTED,
            sequence=2,
            resulting_profile_id=None,
            supersedes_decision_id=accepted.id,
        )
        repository.save_run_with_candidates(run, (candidate,))

        repository.save_review_result(accepted, clean)
        repository.save_review_result(rejected)

        assert repository.get_observed_profile(clean.id) == clean
        assert repository.list_review_decisions(candidate.id) == (accepted, rejected)
    finally:
        connection.close()


def test_calibration_change_marks_old_graph_stale_without_mutation() -> None:
    connection = make_connection()
    try:
        repository, _, evidence = populate_inputs(connection)
        run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
        candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        decision = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
        history = manual_edit_history_from_dict(load("manual_edit_history_v1.json"))
        observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
        repository.save_run_with_candidates(run, (candidate,))
        repository.save_review_result(decision, observed, history)
        calibration = calibration_revision_from_dict(load("calibration_revision_v1.json"))
        changed = replace(
            calibration,
            revision_id=EntityId("calibration-v2-01-revision-02"),
            revision=2,
            real_length=51.0,
            supersedes_revision_id=calibration.revision_id,
        )
        repository.append_calibration_revision(changed, calibration.revision_id)
        recorded = RasterEvidenceState(
            evidence.source_fingerprint,
            evidence.page_id,
            evidence.profile_region_revision_id,
            evidence.calibration_revision_id,
            evidence.axis_revision_id,
            "raster-profile-result/1",
        )
        current = replace(recorded, calibration_revision_id=changed.revision_id)

        assert evaluate_raster_evidence_staleness(recorded, current) == {
            RasterEvidenceStaleReason.CALIBRATION_REVISION_CHANGED
        }
        assert repository.list_candidates(run.id) == (candidate,)
        assert repository.get_observed_profile(observed.id) == observed
        assert repository.get_raster_evidence(evidence.id) == evidence
    finally:
        connection.close()


def test_v3_migration_failure_rolls_back_without_partial_table() -> None:
    connection = sqlite3.connect(":memory:")
    try:
        apply_migrations(connection, MIGRATIONS[:2])
        broken_v3 = Migration(
            3,
            "broken_profile_graph",
            ("CREATE TABLE partial_v3(id TEXT)", "INVALID SQL"),
        )
        with pytest.raises(sqlite3.OperationalError):
            apply_migrations(connection, (*MIGRATIONS[:2], broken_v3))
        assert (
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name = 'partial_v3'"
            ).fetchone()
            is None
        )
    finally:
        connection.close()


def test_repository_rejects_missing_references_and_candidate_frame_mismatch() -> None:
    connection = make_connection()
    try:
        repository = SQLiteProfileGraphRepository(connection)
        page = raster_page_reference_from_dict(load("raster_page_reference_v1.json"))
        with pytest.raises(MissingGraphReferenceError, match="source"):
            repository.save_page(page)

        repository, _, evidence = populate_inputs(connection)
        with pytest.raises(MissingGraphReferenceError, match="axis"):
            repository.save_raster_evidence(
                replace(evidence, axis_revision_id=EntityId("missing-axis-revision"))
            )

        run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
        candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        mismatched = replace(
            candidate,
            profile=replace(candidate.profile, coordinate_frame_id=EntityId("other-frame")),
        )
        with pytest.raises(ValueError, match="evidence profile frame"):
            repository.save_run_with_candidates(run, (mismatched,))
    finally:
        connection.close()
