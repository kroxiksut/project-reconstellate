"""Read-only fit comparison, reversible review and hypothesis creation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from reconstellate_core.geometry2d import Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import ProfileFitAlternative, ProfileFitRequest
from reconstellate_core.profile_match_review import (
    PairReviewStatus,
    ProfileMatchHypothesis,
    ProfilePairReview,
)
from reconstellate_core.profile_matching import ProfileRetrievalRequest
from reconstellate_core.provenance import Provenance

from reconstellate_services.repositories import ProfileMatchRepository


@dataclass(frozen=True, slots=True)
class NormalizedProfileCurve:
    """Translation- and display-scale-neutral curve for comparison adapters."""

    points: tuple[Point2D, ...]


@dataclass(frozen=True, slots=True)
class ProfileComparisonProjection:
    """Read-only geometry and decision projection for one exact fit alternative."""

    target: Profile2D
    reference: Profile2D
    fit: ProfileFitAlternative
    review: ProfilePairReview | None
    hypotheses: tuple[ProfileMatchHypothesis, ...]
    normalized_target: NormalizedProfileCurve
    normalized_reference: NormalizedProfileCurve


class ProfileMatchReviewService:
    def __init__(
        self,
        repository: ProfileMatchRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def compare(self, alternative_id: EntityId) -> ProfileComparisonProjection:
        alternative, request, _ = self._resolve_fit(alternative_id)
        target = self._repository.get_observed_profile(request.target_profile_revision_id)
        reference_record = self._repository.get_reference_profile(
            request.reference_profile_revision_id
        )
        if target is None or reference_record is None:
            raise ValueError("Frozen comparison geometry is unavailable")
        reference = reference_record.reference.profile
        if reference is None:
            observed_id = reference_record.reference.observed_profile_id
            observed = (
                None if observed_id is None else self._repository.get_observed_profile(observed_id)
            )
            if observed is None:
                raise ValueError("Frozen reference geometry is unavailable")
            reference = observed.profile
        return ProfileComparisonProjection(
            target=target.profile,
            reference=reference,
            fit=alternative,
            review=self._repository.get_pair_review_for_alternative(alternative.id),
            hypotheses=self._repository.list_match_hypotheses(alternative.id),
            normalized_target=self._normalize_curve(target.profile),
            normalized_reference=self._normalize_curve(reference),
        )

    @staticmethod
    def _normalize_curve(profile: Profile2D) -> NormalizedProfileCurve:
        points = profile.geometry.points
        minimum_x = min(point.x for point in points)
        minimum_y = min(point.y for point in points)
        span = max(
            max(point.x for point in points) - minimum_x,
            max(point.y for point in points) - minimum_y,
        )
        if span == 0.0:
            raise ValueError("Comparison curve must have a non-zero display span")
        return NormalizedProfileCurve(
            tuple(
                Point2D((point.x - minimum_x) / span, (point.y - minimum_y) / span)
                for point in points
            )
        )

    def record_review(
        self,
        alternative_id: EntityId,
        status: PairReviewStatus,
        *,
        actor_id: str,
        researcher_confidence: float | None = None,
        decision_note: str | None = None,
    ) -> ProfilePairReview:
        if self._repository.get_fit_alternative(alternative_id) is None:
            raise ValueError("Fit alternative does not exist")
        current = self._repository.get_pair_review_for_alternative(alternative_id)
        if current is not None and (
            current.status,
            current.actor_id,
            current.researcher_confidence,
            current.decision_note,
        ) == (status, actor_id.strip(), researcher_confidence, decision_note):
            return current
        review = ProfilePairReview(
            id=self._id_factory() if current is None else current.id,
            revision_id=self._id_factory(),
            revision=1 if current is None else current.revision + 1,
            supersedes_revision_id=None if current is None else current.revision_id,
            fit_alternative_id=alternative_id,
            status=status,
            actor_id=actor_id.strip(),
            researcher_confidence=researcher_confidence,
            decision_note=None if decision_note is None else decision_note.strip(),
            created_at=self._clock(),
        )
        self._repository.append_pair_review(
            review,
            None if current is None else current.revision_id,
        )
        return review

    def create_hypothesis(
        self,
        review_revision_id: EntityId,
        *,
        idempotency_key: str,
        actor_id: str,
    ) -> ProfileMatchHypothesis:
        review = self._repository.get_pair_review_revision(review_revision_id)
        if review is None:
            raise ValueError("Profile pair review revision does not exist")
        current = self._repository.get_pair_review(review.id)
        if current is None or current.revision_id != review.revision_id:
            raise ValueError("Only the current pair review revision may create a hypothesis")
        if review.status is not PairReviewStatus.ACCEPTED_FOR_HYPOTHESIS:
            raise ValueError("Pair review is not accepted for hypothesis creation")
        alternative, request, retrieval_request = self._resolve_fit(review.fit_alternative_id)
        existing = self._repository.get_match_hypothesis_by_key(idempotency_key.strip())
        if existing is not None:
            if (
                existing.review_revision_id != review.revision_id
                or existing.fit_alternative_id != alternative.id
                or existing.actor_id != actor_id.strip()
            ):
                raise ValueError(
                    "Match hypothesis idempotency key is already used for different inputs"
                )
            return existing
        intervals = {
            (metric.target_interval, metric.reference_interval) for metric in alternative.metrics
        }
        if len(intervals) != 1:
            raise ValueError("Single-profile hypothesis requires one shared matched interval")
        target_interval, reference_interval = next(iter(intervals))
        parent_ids = (
            alternative.id,
            review.revision_id,
            request.target_profile_revision_id,
            request.reference_profile_revision_id,
            request.retrieval_candidate_id,
            retrieval_request.search_context.id,
        )
        hypothesis = ProfileMatchHypothesis(
            id=self._id_factory(),
            fit_alternative_id=alternative.id,
            review_revision_id=review.revision_id,
            retrieval_candidate_id=request.retrieval_candidate_id,
            search_context_id=retrieval_request.search_context.id,
            target_profile_id=request.target_profile_id,
            target_profile_revision_id=request.target_profile_revision_id,
            reference_profile_id=request.reference_profile_id,
            reference_profile_revision_id=request.reference_profile_revision_id,
            target_interval=target_interval,
            reference_interval=reference_interval,
            transform=alternative.transform,
            height_direction=alternative.height_direction,
            reference_height_offset=alternative.reference_height_offset,
            metrics=alternative.metrics,
            score_components=alternative.score_components,
            algorithmic_score=alternative.combined_score,
            algorithmic_uncertainty=alternative.uncertainty,
            researcher_confidence=review.researcher_confidence,
            decision_note=review.decision_note,
            provenance=Provenance(
                method_id="profile-match.researcher-review",
                implementation_id="manual",
                implementation_version="1.0",
                parent_ids=parent_ids,
                created_at=self._clock(),
                uncertainty=alternative.uncertainty,
            ),
            idempotency_key=idempotency_key.strip(),
            actor_id=actor_id.strip(),
            created_at=self._clock(),
        )
        self._repository.save_match_hypothesis(hypothesis)
        return hypothesis

    def _resolve_fit(
        self, alternative_id: EntityId
    ) -> tuple[ProfileFitAlternative, ProfileFitRequest, ProfileRetrievalRequest]:
        alternative = self._repository.get_fit_alternative(alternative_id)
        if alternative is None:
            raise ValueError("Fit alternative does not exist")
        attempt = self._repository.get_fit_attempt(alternative.attempt_id)
        if attempt is None:
            raise ValueError("Fit attempt does not exist")
        request = self._repository.get_fit_request(attempt.request_id)
        if request is None:
            raise ValueError("Fit request does not exist")
        candidate = self._repository.get_retrieval_candidate(request.retrieval_candidate_id)
        if candidate is None:
            raise ValueError("Retrieval candidate does not exist")
        retrieval_attempt = self._repository.get_retrieval_attempt(candidate.attempt_id)
        if retrieval_attempt is None:
            raise ValueError("Retrieval attempt does not exist")
        retrieval_request = self._repository.get_retrieval_request(retrieval_attempt.request_id)
        if retrieval_request is None:
            raise ValueError("Retrieval request does not exist")
        return alternative, request, retrieval_request
