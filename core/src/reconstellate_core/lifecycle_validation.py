"""Pure validation and replay helpers for the profile review lifecycle."""

from __future__ import annotations

from reconstellate_core.digitisation import RasterProfileCandidate
from reconstellate_core.geometry2d import Curve2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_lifecycle import (
    ManualEditHistory,
    ManualEditOperationKind,
    ObservedProfileV2,
)
from reconstellate_core.review import ProfileReviewDecision, ProfileReviewOutcome


def apply_manual_edit_history(
    source: Profile2D,
    history: ManualEditHistory,
    result_profile_id: EntityId,
) -> Profile2D:
    """Replay committed operations into a new authoritative profile payload."""
    if result_profile_id == source.id:
        raise ValueError("Committed edit must use a new Profile2D id")
    points = list(source.geometry.points)
    for operation in history.operations:
        if operation.kind is ManualEditOperationKind.INSERT_POINT:
            if operation.index > len(points):
                raise ValueError("Insert point index is outside the current geometry")
            assert operation.after is not None
            points.insert(operation.index, operation.after)
            continue
        if operation.index >= len(points):
            raise ValueError("Manual edit point index is outside the current geometry")
        if points[operation.index] != operation.before:
            raise ValueError("Manual edit before point does not match current geometry")
        if operation.kind is ManualEditOperationKind.REMOVE_POINT:
            points.pop(operation.index)
        else:
            assert operation.after is not None
            points[operation.index] = operation.after
    return Profile2D(
        id=result_profile_id,
        geometry=Curve2D(tuple(points), closed=source.geometry.closed),
        unit=source.unit,
        coordinate_frame_id=source.coordinate_frame_id,
    )


def validate_review_chain(
    candidate_id: EntityId,
    decisions: tuple[ProfileReviewDecision, ...],
) -> None:
    if len({item.id for item in decisions}) != len(decisions):
        raise ValueError("Profile review decision ids must be unique")
    for index, decision in enumerate(decisions):
        if decision.candidate_id != candidate_id:
            raise ValueError("Every review decision must reference the same candidate")
        if decision.sequence != index + 1:
            raise ValueError("Profile review decision sequences must be contiguous")
        predecessor = None if index == 0 else decisions[index - 1].id
        if decision.supersedes_decision_id != predecessor:
            raise ValueError("Profile review decisions must form one linear chain")
        if index and decision.outcome is decisions[index - 1].outcome:
            raise ValueError("Repeated review outcome is redundant and must be idempotent")


def current_review_decision(
    candidate_id: EntityId,
    decisions: tuple[ProfileReviewDecision, ...],
) -> ProfileReviewDecision | None:
    validate_review_chain(candidate_id, decisions)
    return None if not decisions else decisions[-1]


def validate_acceptance(
    candidate: RasterProfileCandidate,
    observed: ObservedProfileV2,
    decision: ProfileReviewDecision,
    history: ManualEditHistory | None = None,
) -> None:
    if decision.outcome is not ProfileReviewOutcome.ACCEPTED:
        raise ValueError("Acceptance requires an accepted review decision")
    if decision.candidate_id != candidate.id:
        raise ValueError("Acceptance decision must reference the candidate")
    if decision.resulting_profile_id != observed.id:
        raise ValueError("Acceptance decision must reference the observed result")
    if observed.evidence.evidence_id != candidate.evidence_id:
        raise ValueError("Accepted profile must preserve candidate evidence")
    if observed.profile.id == candidate.profile.id:
        raise ValueError("Accepted profile must own a new Profile2D id")
    required_parents = {candidate.id, decision.id}
    if not required_parents.issubset(observed.provenance.parent_ids):
        raise ValueError("Accepted profile provenance must include candidate and decision")
    expected_history_id = None if history is None else history.id
    if observed.provenance.manual_history_id != expected_history_id:
        raise ValueError("Accepted profile manual-history link is inconsistent")
    if history is not None and history.parent_entity_id != candidate.id:
        raise ValueError("Manual edit history must reference the candidate")
