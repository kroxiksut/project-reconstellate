from __future__ import annotations

from datetime import UTC, datetime

import pytest
from reconstellate_core.alignment import AlignmentContextKind, AlignmentContextProjection
from reconstellate_core.fragment_assembly import FragmentJoin
from reconstellate_core.fragment_placement import (
    ConstraintStrength,
    FragmentPlacement,
    PlacementConstraint,
    PlacementConstraintKind,
    PlacementInterval,
    PlacementMethod,
    PlacementOriginPolicy,
    PlacementProposal,
    PlacementResidual,
    PlacementStatus,
)
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import (
    ProfileHeightDirection,
    ProfileInterval,
    ResidualChannel,
    ResidualSample,
    ResidualSummary,
    RigidTransform2D,
    SurfaceFitMetrics,
)
from reconstellate_core.profile_match_review import ProfileMatchHypothesis
from reconstellate_core.provenance import Provenance, Uncertainty
from reconstellate_core.units import LengthUnit
from reconstellate_services.fragment_placement import FragmentPlacementService

NOW = datetime(2026, 10, 5, 2, 0, tzinfo=UTC)


def entity(value: str) -> EntityId:
    return EntityId(value)


def ids(prefix: str = "generated"):
    values = iter(entity(f"{prefix}-{index}") for index in range(200))
    return lambda: next(values)


def placement_service(prefix: str = "placement") -> FragmentPlacementService:
    return FragmentPlacementService(clock=lambda: NOW, id_factory=ids(prefix))


def common_frame(service: FragmentPlacementService):
    return service.create_common_frame(
        entity("common-coordinate-frame"),
        Point3D(0.0, 0.0, 0.0),
        Point3D(0.0, 0.0, 1.0),
        Point3D(1.0, 0.0, 0.0),
        LengthUnit.MILLIMETRE,
        (entity("reference-axis"),),
    )


def constraint(
    name: str,
    kind: PlacementConstraintKind,
    strength: ConstraintStrength = ConstraintStrength.SOFT,
) -> PlacementConstraint:
    return PlacementConstraint(
        entity(name),
        kind,
        strength,
        1.0,
        0.0
        if kind
        in {
            PlacementConstraintKind.THICKNESS_CONTINUITY,
            PlacementConstraintKind.ROLE_COMPATIBILITY,
        }
        else None,
        2.0
        if kind
        in {
            PlacementConstraintKind.THICKNESS_CONTINUITY,
            PlacementConstraintKind.ROLE_COMPATIBILITY,
        }
        else None,
        "generic-characteristic-part"
        if kind is PlacementConstraintKind.ROLE_COMPATIBILITY
        else None,
        (entity(f"{name}-evidence"),),
    )


def policy(service: FragmentPlacementService):
    return service.create_policy(
        (
            constraint("axis", PlacementConstraintKind.COMMON_AXIS, ConstraintStrength.HARD),
            constraint("non-overlap", PlacementConstraintKind.NON_OVERLAP, ConstraintStrength.HARD),
            constraint("role", PlacementConstraintKind.ROLE_COMPATIBILITY),
            constraint("thickness", PlacementConstraintKind.THICKNESS_CONTINUITY),
        )
    )


def alignment(subject_revision: EntityId, target_frame: EntityId) -> AlignmentContextProjection:
    preview = entity("preview")
    transform = Transform3D(
        entity("alignment-transform"),
        entity("subject-frame"),
        target_frame,
        Point3D(0.0, 0.0, 0.0),
        Quaternion.identity(),
    )
    return AlignmentContextProjection(
        entity("placement-alignment"),
        preview,
        AlignmentContextKind.FRAGMENT_PLACEMENT,
        subject_revision,
        transform,
        Provenance(
            "alignment.context.fragment-placement",
            "test",
            parent_ids=(preview, subject_revision),
            created_at=NOW,
        ),
    )


def manual_placement(
    service: FragmentPlacementService,
    *,
    height: tuple[float, float] | None = None,
    confidence: float = 0.9,
) -> FragmentPlacement:
    frame = common_frame(service)
    placement = service.from_alignment_preview(
        entity("fragment"),
        entity("fragment-revision"),
        entity("orientation-revision"),
        frame,
        policy(service),
        alignment(entity("fragment-revision"), frame.coordinate_frame_id),
        origin_policy=PlacementOriginPolicy.KEEP_ORIENTATION_ORIGIN,
        confidence=confidence,
        uncertainty=Uncertainty(confidence=confidence),
    )
    if height is None:
        return placement
    return FragmentPlacement(
        placement.id,
        placement.revision_id,
        placement.revision,
        placement.supersedes_revision_id,
        placement.subject_entity_id,
        placement.subject_revision_id,
        placement.orientation_revision_id,
        placement.common_frame_id,
        placement.common_frame_revision_id,
        placement.common_coordinate_frame_id,
        placement.transform,
        placement.method,
        placement.origin_policy,
        placement.policy_snapshot_id,
        PlacementInterval(*height, LengthUnit.MILLIMETRE),
        placement.radius_interval,
        placement.profile_match_hypothesis_id,
        placement.profile_revision_id,
        placement.residuals,
        placement.confidence,
        placement.uncertainty,
        placement.status,
        placement.provenance,
        placement.created_at,
    )


def profile_hypothesis() -> ProfileMatchHypothesis:
    interval = ProfileInterval(0.1, 0.9)
    sample = ResidualSample(0.5, 0.5, 0.1)
    metrics = (
        SurfaceFitMetrics(
            ResidualChannel.PROFILE_CURVE,
            interval,
            interval,
            (sample,),
            ResidualSummary(1, 1.0, 0.1, 0.1, 0.1),
        ),
    )
    parents = tuple(
        entity(value)
        for value in (
            "fit-alternative",
            "review-revision",
            "target-profile",
            "reference-profile",
            "retrieval-candidate",
            "search-context",
        )
    )
    return ProfileMatchHypothesis(
        entity("profile-hypothesis"),
        entity("fit-alternative"),
        entity("review-revision"),
        entity("retrieval-candidate"),
        entity("search-context"),
        entity("target-profile"),
        entity("target-profile"),
        entity("reference-profile"),
        entity("reference-profile"),
        interval,
        interval,
        RigidTransform2D(2.0, 3.0, 0.0),
        ProfileHeightDirection.SAME_AS_REFERENCE,
        10.0,
        metrics,
        (),
        0.85,
        Uncertainty(confidence=0.8, standard_deviation=0.2),
        Provenance("profile-match.accept", "test", parent_ids=parents, created_at=NOW),
        "profile-hypothesis-key",
        "researcher",
        NOW,
    )


class FixedBackend:
    backend_id = "fixed-placement"
    backend_version = "1.0"

    def propose(
        self,
        subject_entity_id,
        subject_revision_id,
        orientation_revision_id,
        common_frame,
        policy,
    ):
        return (
            PlacementProposal(
                Transform3D(
                    entity("backend-transform"),
                    entity("subject-frame"),
                    common_frame.coordinate_frame_id,
                    Point3D(1.0, 0.0, 2.0),
                    Quaternion.identity(),
                ),
                (
                    PlacementResidual("axis", 0.1, 0.2, True),
                    PlacementResidual("thickness_continuity", 0.3, 0.5, True),
                ),
                0.75,
                Uncertainty(confidence=0.7),
                self.backend_id,
                self.backend_version,
            ),
        )


def test_common_frame_and_policy_keep_generic_soft_and_hard_constraints() -> None:
    service = placement_service("contracts")
    frame = common_frame(service)
    snapshot = policy(service)

    assert frame.length_unit is LengthUnit.MILLIMETRE
    assert frame.vertical_axis == Point3D(0.0, 0.0, 1.0)
    assert {item.strength for item in snapshot.constraints} == {
        ConstraintStrength.SOFT,
        ConstraintStrength.HARD,
    }
    assert {item.kind for item in snapshot.constraints} >= {
        PlacementConstraintKind.THICKNESS_CONTINUITY,
        PlacementConstraintKind.ROLE_COMPATIBILITY,
    }


def test_shared_alignment_preview_creates_manual_candidate_without_mutating_source() -> None:
    service = placement_service("manual")
    frame = common_frame(service)
    source_transform = Transform3D(
        entity("source-transform"),
        entity("subject-frame"),
        entity("display-frame"),
        Point3D(9.0, 9.0, 9.0),
        Quaternion.identity(),
    )
    projection = alignment(entity("fragment-revision"), frame.coordinate_frame_id)

    placement = service.from_alignment_preview(
        entity("fragment"),
        entity("fragment-revision"),
        entity("orientation-revision"),
        frame,
        policy(service),
        projection,
        origin_policy=PlacementOriginPolicy.ALIGN_SELECTED_ANCHOR,
        confidence=0.9,
        uncertainty=Uncertainty(confidence=0.9),
    )

    assert placement.method is PlacementMethod.MANUAL
    assert placement.status is PlacementStatus.CANDIDATE
    assert placement.transform == projection.transform
    assert source_transform.translation == Point3D(9.0, 9.0, 9.0)
    assert not isinstance(placement, FragmentJoin)


def test_constraint_backend_hook_preserves_backend_residuals_and_identity() -> None:
    service = placement_service("backend")
    frame = common_frame(service)

    placements = service.from_backend(
        entity("fragment"),
        entity("fragment-revision"),
        entity("orientation-revision"),
        frame,
        policy(service),
        FixedBackend(),
    )

    assert len(placements) == 1
    assert placements[0].method is PlacementMethod.CONSTRAINT_BACKEND
    assert placements[0].confidence == pytest.approx(0.75)
    assert tuple(item.name for item in placements[0].residuals) == (
        "axis",
        "thickness_continuity",
    )
    assert placements[0].provenance.implementation_id == FixedBackend.backend_id


def test_accepted_profile_match_creates_global_candidate_with_frozen_parents() -> None:
    service = placement_service("profile")
    frame = common_frame(service)
    hypothesis = profile_hypothesis()
    orientation_transform = Transform3D(
        entity("orientation-transform"),
        entity("fragment-frame"),
        frame.coordinate_frame_id,
        Point3D(0.0, 0.0, 0.0),
        Quaternion.identity(),
    )

    placement = service.from_profile_match(
        entity("fragment"),
        entity("fragment-revision"),
        entity("orientation-revision"),
        orientation_transform,
        frame,
        policy(service),
        hypothesis,
        height_interval=PlacementInterval(10.0, 20.0, LengthUnit.MILLIMETRE),
        radius_interval=PlacementInterval(2.0, 4.0, LengthUnit.MILLIMETRE),
    )

    assert placement.method is PlacementMethod.PROFILE_MATCH
    assert placement.profile_match_hypothesis_id == hypothesis.id
    assert placement.profile_revision_id == hypothesis.target_profile_revision_id
    assert placement.transform.translation == Point3D(2.0, 0.0, 13.0)
    assert {hypothesis.id, hypothesis.target_profile_revision_id} <= set(
        placement.provenance.parent_ids
    )


def test_joint_ranking_penalises_overlap_and_thickness_without_creating_joins() -> None:
    service = placement_service("ranking")
    frame = common_frame(service)
    shared_policy = policy(service)
    first = service.from_alignment_preview(
        entity("fragment-1"),
        entity("fragment-1-revision"),
        entity("orientation-1"),
        frame,
        shared_policy,
        alignment(entity("fragment-1-revision"), frame.coordinate_frame_id),
        origin_policy=PlacementOriginPolicy.KEEP_ORIENTATION_ORIGIN,
        confidence=0.9,
        uncertainty=Uncertainty(confidence=0.9),
    )
    second = service.from_alignment_preview(
        entity("fragment-2"),
        entity("fragment-2-revision"),
        entity("orientation-2"),
        frame,
        shared_policy,
        alignment(entity("fragment-2-revision"), frame.coordinate_frame_id),
        origin_policy=PlacementOriginPolicy.KEEP_ORIENTATION_ORIGIN,
        confidence=0.8,
        uncertainty=Uncertainty(confidence=0.8),
    )
    first = replace_placement_metrics(first, (0.0, 5.0), ())
    second = replace_placement_metrics(
        second,
        (4.0, 8.0),
        (PlacementResidual("thickness_continuity", 0.8, 0.5, False),),
    )

    evaluation = service.evaluate_set(frame, (first, second))

    assert tuple(item.rank for item in evaluation.ranks) == (1, 2)
    assert any("vertical_interval_overlap" in item.reasons for item in evaluation.ranks)
    assert any("violated:thickness_continuity" in item.reasons for item in evaluation.ranks)
    assert not hasattr(evaluation, "join_ids")


def replace_placement_metrics(
    placement: FragmentPlacement,
    height: tuple[float, float],
    residuals: tuple[PlacementResidual, ...],
) -> FragmentPlacement:
    return FragmentPlacement(
        placement.id,
        placement.revision_id,
        placement.revision,
        placement.supersedes_revision_id,
        placement.subject_entity_id,
        placement.subject_revision_id,
        placement.orientation_revision_id,
        placement.common_frame_id,
        placement.common_frame_revision_id,
        placement.common_coordinate_frame_id,
        placement.transform,
        placement.method,
        placement.origin_policy,
        placement.policy_snapshot_id,
        PlacementInterval(*height, LengthUnit.MILLIMETRE),
        placement.radius_interval,
        placement.profile_match_hypothesis_id,
        placement.profile_revision_id,
        residuals,
        placement.confidence,
        placement.uncertainty,
        placement.status,
        placement.provenance,
        placement.created_at,
    )


def test_accept_and_reject_are_immutable_explicit_revisions() -> None:
    service = placement_service("decision")
    candidate = manual_placement(service)

    accepted = service.decide(candidate, PlacementStatus.ACCEPTED, entity("review-accepted"))
    rejected = service.decide(candidate, PlacementStatus.REJECTED, entity("review-rejected"))

    assert candidate.status is PlacementStatus.CANDIDATE
    assert accepted.status is PlacementStatus.ACCEPTED
    assert rejected.status is PlacementStatus.REJECTED
    assert accepted.revision == rejected.revision == 2
    assert accepted.supersedes_revision_id == candidate.revision_id
    assert accepted.provenance.manual_history_id == entity("review-accepted")


def test_alignment_context_and_origin_policy_are_explicit_hard_gates() -> None:
    service = placement_service("alignment-gate")
    frame = common_frame(service)
    wrong_context = alignment(entity("fragment-revision"), frame.coordinate_frame_id)
    wrong_context = AlignmentContextProjection(
        wrong_context.id,
        wrong_context.preview_id,
        AlignmentContextKind.SECTION_FRAME,
        wrong_context.context_parent_id,
        wrong_context.transform,
        wrong_context.provenance,
    )
    with pytest.raises(ValueError, match="fragment-placement"):
        service.from_alignment_preview(
            entity("fragment"),
            entity("fragment-revision"),
            entity("orientation-revision"),
            frame,
            policy(service),
            wrong_context,
            origin_policy=PlacementOriginPolicy.KEEP_ORIENTATION_ORIGIN,
            confidence=0.5,
            uncertainty=Uncertainty(confidence=0.5),
        )


def test_placement_contract_remains_distinct_from_direct_physical_join() -> None:
    placement = manual_placement(placement_service("separation"))

    assert isinstance(placement, FragmentPlacement)
    assert not isinstance(placement, FragmentJoin)
    assert not hasattr(placement, "correspondences")
    assert not hasattr(placement, "first_participant_id")
