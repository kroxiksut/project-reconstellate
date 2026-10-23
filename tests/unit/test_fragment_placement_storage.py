from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest
from reconstellate_core.alignment import AlignmentContextKind, AlignmentContextProjection
from reconstellate_core.fragment_placement import (
    ConstraintStrength,
    PlacementConstraint,
    PlacementConstraintKind,
    PlacementOriginPolicy,
    PlacementStatus,
)
from reconstellate_core.fragment_placement_serialization import (
    common_reference_frame_from_dict,
    common_reference_frame_to_dict,
    fragment_placement_from_dict,
    fragment_placement_to_dict,
    placement_policy_from_dict,
    placement_policy_to_dict,
)
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance, Uncertainty
from reconstellate_core.units import LengthUnit
from reconstellate_services.fragment_placement import FragmentPlacementService
from reconstellate_storage.migrations import MIGRATIONS, apply_migrations
from reconstellate_storage.repositories import (
    MissingGraphReferenceError,
    RevisionConflictError,
    SQLiteFragmentPlacementRepository,
)

NOW = datetime(2026, 10, 5, 3, 0, tzinfo=UTC)


def entity(value: str) -> EntityId:
    return EntityId(value)


def make_connection(*, version: int = 7) -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection, MIGRATIONS[:version])
    return connection


def placement_graph():
    generated = iter(entity(f"storage-generated-{index}") for index in range(50))
    service = FragmentPlacementService(clock=lambda: NOW, id_factory=lambda: next(generated))
    frame = service.create_common_frame(
        entity("common-coordinate-frame"),
        Point3D(0.0, 0.0, 0.0),
        Point3D(0.0, 0.0, 1.0),
        Point3D(1.0, 0.0, 0.0),
        LengthUnit.MILLIMETRE,
        (entity("axis-evidence"),),
    )
    constraint = PlacementConstraint(
        entity("common-axis-constraint"),
        PlacementConstraintKind.COMMON_AXIS,
        ConstraintStrength.HARD,
        1.0,
        None,
        None,
        None,
        (entity("axis-evidence"),),
    )
    policy = service.create_policy((constraint,))
    transform = Transform3D(
        entity("manual-placement-transform"),
        entity("fragment-coordinate-frame"),
        frame.coordinate_frame_id,
        Point3D(1.0, 2.0, 3.0),
        Quaternion.identity(),
    )
    subject_revision = entity("fragment-revision")
    preview_id = entity("alignment-preview")
    alignment = AlignmentContextProjection(
        entity("alignment-projection"),
        preview_id,
        AlignmentContextKind.FRAGMENT_PLACEMENT,
        subject_revision,
        transform,
        Provenance(
            "alignment.context.fragment-placement",
            "test",
            parent_ids=(preview_id, subject_revision),
            created_at=NOW,
        ),
    )
    placement = service.from_alignment_preview(
        entity("fragment"),
        subject_revision,
        entity("orientation-revision"),
        frame,
        policy,
        alignment,
        origin_policy=PlacementOriginPolicy.ALIGN_SELECTED_ANCHOR,
        confidence=0.8,
        uncertainty=Uncertainty(confidence=0.8),
    )
    accepted = service.decide(placement, PlacementStatus.ACCEPTED, entity("manual-history"))
    return frame, policy, placement, accepted


def test_fragment_placement_serialization_round_trips_canonical_contracts() -> None:
    frame, policy, placement, _ = placement_graph()

    assert common_reference_frame_from_dict(common_reference_frame_to_dict(frame)) == frame
    assert placement_policy_from_dict(placement_policy_to_dict(policy)) == policy
    assert fragment_placement_from_dict(fragment_placement_to_dict(placement)) == placement


def test_migration_v7_preserves_v6_rows_and_adds_three_d_store() -> None:
    connection = make_connection(version=6)
    try:
        connection.execute(
            """
            INSERT INTO profile_matching_entities(
                entity_kind, revision_id, stable_id, parent_id,
                ordinal, schema_version, payload_json
            ) VALUES ('request', 'request-revision', 'request', NULL, 1, 1, '{}')
            """
        )
        connection.commit()

        assert apply_migrations(connection, MIGRATIONS[:7]) == 7
        assert (
            connection.execute(
                "SELECT payload_json FROM profile_matching_entities WHERE revision_id = ?",
                ("request-revision",),
            ).fetchone()[0]
            == "{}"
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(three_d_entities)")}
        assert columns >= {
            "entity_kind",
            "revision_id",
            "stable_id",
            "ordinal",
            "schema_version",
            "payload_json",
        }
    finally:
        connection.close()


def test_repository_reopens_current_and_historical_placement_revisions() -> None:
    connection = make_connection()
    try:
        frame, policy, candidate, accepted = placement_graph()
        repository = SQLiteFragmentPlacementRepository(connection)
        repository.save_common_frame(frame)
        repository.save_policy(policy)
        repository.append_placement(candidate, None)
        repository.append_placement(accepted, candidate.revision_id)

        assert repository.get_common_frame(frame.id) == frame
        assert repository.get_policy(policy.id) == policy
        assert repository.get_placement(candidate.id) == accepted
        assert repository.get_placement_revision(candidate.revision_id) == candidate
        assert repository.list_placements() == (accepted,)
    finally:
        connection.close()


def test_repository_enforces_references_and_optimistic_revision_chain() -> None:
    connection = make_connection()
    try:
        frame, policy, candidate, accepted = placement_graph()
        repository = SQLiteFragmentPlacementRepository(connection)
        with pytest.raises(MissingGraphReferenceError, match="common frame"):
            repository.append_placement(candidate, None)
        repository.save_common_frame(frame)
        with pytest.raises(MissingGraphReferenceError, match="policy"):
            repository.append_placement(candidate, None)
        repository.save_policy(policy)
        repository.append_placement(candidate, None)
        with pytest.raises(RevisionConflictError):
            repository.append_placement(accepted, None)
    finally:
        connection.close()
