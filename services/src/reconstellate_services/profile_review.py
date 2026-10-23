"""Application workflow for explicit, non-destructive profile review decisions."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from reconstellate_core.digitisation import RasterProfileCandidate
from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.lifecycle_validation import (
    apply_manual_edit_history,
    current_review_decision,
)
from reconstellate_core.profile_lifecycle import EvidenceKind, EvidenceRef, ObservedProfileV2
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.review import ProfileReviewDecision, ProfileReviewOutcome

from reconstellate_services.profile_editing import EditedProfileResult
from reconstellate_services.repositories import ProfileReviewRepository


@dataclass(frozen=True, slots=True)
class ProfileReviewResult:
    """One persisted decision or an idempotent projection of the current decision."""

    decision: ProfileReviewDecision
    observed: ObservedProfileV2 | None
    persisted: bool


class ProfileReviewService:
    """Create append-only review decisions without mutating candidate geometry."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def accept(
        self,
        candidate: RasterProfileCandidate,
        repository: ProfileReviewRepository,
        *,
        edited: EditedProfileResult | None = None,
        note: str | None = None,
    ) -> ProfileReviewResult:
        existing = self._existing_result(candidate, repository, ProfileReviewOutcome.ACCEPTED)
        if existing is not None:
            return existing

        preceding = self._current_decision(candidate, repository)
        decision_id = self._id_factory()
        observed_id = self._id_factory()
        decided_at = self._clock()
        decision = ProfileReviewDecision(
            id=decision_id,
            candidate_id=candidate.id,
            outcome=ProfileReviewOutcome.ACCEPTED,
            decided_at=decided_at,
            provenance=self._decision_provenance(
                candidate,
                ProfileReviewOutcome.ACCEPTED,
                preceding,
                decided_at,
            ),
            sequence=1 if preceding is None else preceding.sequence + 1,
            resulting_profile_id=observed_id,
            note=note,
            supersedes_decision_id=None if preceding is None else preceding.id,
        )

        if edited is None:
            profile = Profile2D(
                id=self._id_factory(),
                geometry=candidate.profile.geometry,
                unit=candidate.profile.unit,
                coordinate_frame_id=candidate.profile.coordinate_frame_id,
            )
            history = None
        else:
            self._validate_edited_result(candidate, edited)
            profile = edited.profile
            history = edited.history

        observed = ObservedProfileV2(
            id=observed_id,
            profile=profile,
            evidence=EvidenceRef(EvidenceKind.RASTER_PROFILE, candidate.evidence_id),
            provenance=Provenance(
                method_id="profile-review.accept",
                implementation_id="baseline-a-profile-editor",
                implementation_version="v1",
                parent_ids=(candidate.id, decision.id),
                parameters=(Parameter("edited", edited is not None),),
                created_at=decided_at,
                manual_history_id=None if history is None else history.id,
            ),
        )
        repository.save_review_result(decision, observed, history)
        return ProfileReviewResult(decision, observed, True)

    def reject(
        self,
        candidate: RasterProfileCandidate,
        repository: ProfileReviewRepository,
        *,
        note: str | None = None,
    ) -> ProfileReviewResult:
        existing = self._existing_result(candidate, repository, ProfileReviewOutcome.REJECTED)
        if existing is not None:
            return existing

        preceding = self._current_decision(candidate, repository)
        decided_at = self._clock()
        decision = ProfileReviewDecision(
            id=self._id_factory(),
            candidate_id=candidate.id,
            outcome=ProfileReviewOutcome.REJECTED,
            decided_at=decided_at,
            provenance=self._decision_provenance(
                candidate,
                ProfileReviewOutcome.REJECTED,
                preceding,
                decided_at,
            ),
            sequence=1 if preceding is None else preceding.sequence + 1,
            note=note,
            supersedes_decision_id=None if preceding is None else preceding.id,
        )
        repository.save_review_result(decision)
        return ProfileReviewResult(decision, None, True)

    @staticmethod
    def _current_decision(
        candidate: RasterProfileCandidate,
        repository: ProfileReviewRepository,
    ) -> ProfileReviewDecision | None:
        decisions = repository.list_review_decisions(candidate.id)
        return current_review_decision(candidate.id, decisions)

    def _existing_result(
        self,
        candidate: RasterProfileCandidate,
        repository: ProfileReviewRepository,
        outcome: ProfileReviewOutcome,
    ) -> ProfileReviewResult | None:
        current = self._current_decision(candidate, repository)
        if current is None or current.outcome is not outcome:
            return None
        observed = None
        if current.resulting_profile_id is not None:
            observed = repository.get_observed_profile(current.resulting_profile_id)
            if observed is None:
                raise ValueError("Accepted review decision references a missing observed profile")
        return ProfileReviewResult(current, observed, False)

    @staticmethod
    def _decision_provenance(
        candidate: RasterProfileCandidate,
        outcome: ProfileReviewOutcome,
        preceding: ProfileReviewDecision | None,
        decided_at: datetime,
    ) -> Provenance:
        parents = (candidate.id,) if preceding is None else (candidate.id, preceding.id)
        return Provenance(
            method_id=f"profile-review.{outcome.value}",
            implementation_id="baseline-a-profile-editor",
            implementation_version="v1",
            parent_ids=parents,
            created_at=decided_at,
        )

    @staticmethod
    def _validate_edited_result(
        candidate: RasterProfileCandidate,
        edited: EditedProfileResult,
    ) -> None:
        if edited.history.parent_entity_id != candidate.id:
            raise ValueError("Manual edit history must reference the reviewed candidate")
        if edited.provenance.manual_history_id != edited.history.id:
            raise ValueError("Edited profile provenance must reference its manual history")
        if candidate.id not in edited.provenance.parent_ids:
            raise ValueError("Edited profile provenance must include the reviewed candidate")
        replayed = apply_manual_edit_history(
            candidate.profile,
            edited.history,
            edited.profile.id,
        )
        if replayed != edited.profile:
            raise ValueError("Manual edit history does not reproduce the edited profile")
