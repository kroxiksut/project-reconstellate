"""Application services for explicit combined-profile groups, placements and fits."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from reconstellate_core.combined_profile_matching import (
    CombinedContextComponent,
    CombinedPartFit,
    CombinedProfileFitResult,
    CombinedProfileGroupRequest,
    CombinedProfileInput,
    CombinedProfileMatchHypothesis,
    CombinedProfilePairReview,
    PlacedProfileInput,
    PlacementValidationState,
    ProfilePlacementAlternative,
    UnobservedProfileGap,
)
from reconstellate_core.combined_profile_workflow import CombinedReviewStatus
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance

from reconstellate_services.repositories import CombinedProfileMatchingRepository


class CombinedProfileMatchingService:
    def __init__(
        self,
        repository: CombinedProfileMatchingRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_group(
        self,
        inputs: tuple[CombinedProfileInput, ...],
        *,
        relationship_basis: str,
        idempotency_key: str,
        actor_id: str,
    ) -> CombinedProfileGroupRequest:
        request = CombinedProfileGroupRequest(
            id=self._id_factory(),
            inputs=tuple(sorted(inputs, key=lambda item: str(item.profile_revision_id))),
            relationship_basis=relationship_basis.strip(),
            idempotency_key=idempotency_key.strip(),
            actor_id=actor_id.strip(),
            created_at=self._clock(),
        )
        existing = self._repository.get_combined_group_by_key(request.idempotency_key)
        if existing is not None:
            if (
                existing.inputs != request.inputs
                or existing.relationship_basis != request.relationship_basis
                or existing.actor_id != request.actor_id
            ):
                raise ValueError("Combined group idempotency key has different inputs")
            return existing
        self._repository.save_combined_group(request)
        return request

    def create_placement(
        self,
        group_request_id: EntityId,
        common_frame_id: EntityId,
        placements: tuple[PlacedProfileInput, ...],
        gaps: tuple[UnobservedProfileGap, ...],
        *,
        backend_id: str,
        backend_version: str,
        constraint_snapshot_id: EntityId | None = None,
    ) -> ProfilePlacementAlternative:
        group = self._repository.get_combined_group(group_request_id)
        if group is None:
            raise ValueError("Combined profile group does not exist")
        expected = {item.profile_revision_id for item in group.inputs}
        actual = {item.profile_revision_id for item in placements}
        if actual != expected:
            raise ValueError("Placement must include every frozen group input exactly once")
        ordered = tuple(sorted(placements, key=lambda item: item.order))
        valid_gap_pairs = {
            (lower.profile_revision_id, upper.profile_revision_id)
            for lower, upper in zip(ordered, ordered[1:])
        }
        if any(
            (gap.lower_profile_revision_id, gap.upper_profile_revision_id) not in valid_gap_pairs
            for gap in gaps
        ):
            raise ValueError("Gaps must connect adjacent ordered profile inputs")
        state, warnings = self._placement_validation(group)
        alternative = ProfilePlacementAlternative(
            id=self._id_factory(),
            group_request_id=group.id,
            common_frame_id=common_frame_id,
            placements=ordered,
            gaps=tuple(sorted(gaps, key=lambda item: item.start_height)),
            validation_state=state,
            warnings=warnings,
            provenance=Provenance(
                method_id="combined-profile.placement",
                implementation_id=backend_id.strip(),
                implementation_version=backend_version.strip(),
                parent_ids=(
                    group.id,
                    *tuple(item.profile_revision_id for item in ordered),
                    *(() if constraint_snapshot_id is None else (constraint_snapshot_id,)),
                ),
                created_at=self._clock(),
            ),
            created_at=self._clock(),
            constraint_snapshot_id=constraint_snapshot_id,
        )
        self._repository.save_placement_alternative(alternative)
        return alternative

    def record_fit(
        self,
        placement_alternative_id: EntityId,
        reference_profile_id: EntityId,
        part_fits: tuple[CombinedPartFit, ...],
        *,
        combined_geometry_score: float,
        warnings: tuple[str, ...] = (),
        backend_id: str,
        backend_version: str,
    ) -> CombinedProfileFitResult:
        placement = self._repository.get_placement_alternative(placement_alternative_id)
        if placement is None:
            raise ValueError("Profile placement alternative does not exist")
        if placement.validation_state is not PlacementValidationState.VALID:
            raise ValueError("Invalid placement cannot produce a combined fit")
        expected = {item.profile_revision_id for item in placement.placements}
        actual = {item.profile_revision_id for item in part_fits}
        if actual != expected:
            raise ValueError("Combined fit must preserve every placement input")
        placement_transforms = {
            item.profile_revision_id: item.transform for item in placement.placements
        }
        if any(
            part.transform != placement_transforms[part.profile_revision_id] for part in part_fits
        ):
            raise ValueError("Combined fit cannot silently change placement transforms")
        reference = self._repository.get_reference_profile(reference_profile_id)
        if reference is None:
            raise ValueError("Reference profile does not exist")
        result = CombinedProfileFitResult(
            id=self._id_factory(),
            placement_alternative_id=placement.id,
            reference_profile_id=reference.id,
            reference_profile_revision_id=reference.id,
            part_fits=tuple(sorted(part_fits, key=lambda item: str(item.profile_revision_id))),
            combined_geometry_score=combined_geometry_score,
            warnings=tuple(sorted(set(warnings))),
            provenance=Provenance(
                method_id="combined-profile.fit",
                implementation_id=backend_id.strip(),
                implementation_version=backend_version.strip(),
                parent_ids=(
                    placement.id,
                    reference.id,
                    *tuple(item.profile_revision_id for item in part_fits),
                ),
                created_at=self._clock(),
            ),
            created_at=self._clock(),
        )
        self._repository.save_combined_fit(result)
        return result

    def record_review(
        self,
        fit_result_id: EntityId,
        status: CombinedReviewStatus,
        *,
        actor_id: str,
        researcher_confidence: float | None = None,
        decision_note: str | None = None,
    ) -> CombinedProfilePairReview:
        if self._repository.get_combined_fit(fit_result_id) is None:
            raise ValueError("Combined fit result does not exist")
        current = self._repository.get_combined_pair_review_for_fit(fit_result_id)
        if current is not None and (
            current.status,
            current.actor_id,
            current.researcher_confidence,
            current.decision_note,
        ) == (status, actor_id.strip(), researcher_confidence, decision_note):
            return current
        review = CombinedProfilePairReview(
            id=self._id_factory() if current is None else current.id,
            revision_id=self._id_factory(),
            revision=1 if current is None else current.revision + 1,
            supersedes_revision_id=None if current is None else current.revision_id,
            combined_fit_result_id=fit_result_id,
            status=status,
            actor_id=actor_id.strip(),
            researcher_confidence=researcher_confidence,
            decision_note=None if decision_note is None else decision_note.strip(),
            created_at=self._clock(),
        )
        self._repository.append_combined_pair_review(
            review,
            None if current is None else current.revision_id,
        )
        return review

    def create_hypothesis(
        self,
        review_revision_id: EntityId,
        *,
        search_context_id: EntityId,
        archaeological_context_revision_ids: tuple[EntityId, ...] = (),
        context_components: tuple[CombinedContextComponent, ...] = (),
        idempotency_key: str,
        actor_id: str,
    ) -> CombinedProfileMatchHypothesis:
        review = self._repository.get_combined_pair_review_revision(review_revision_id)
        if review is None:
            raise ValueError("Combined pair review revision does not exist")
        current = self._repository.get_combined_pair_review(review.id)
        if current is None or current.revision_id != review.revision_id:
            raise ValueError("Only the current combined review may create a hypothesis")
        if review.status is not CombinedReviewStatus.ACCEPTED_FOR_HYPOTHESIS:
            raise ValueError("Combined pair review is not accepted for hypothesis creation")
        result = self._repository.get_combined_fit(review.combined_fit_result_id)
        if result is None:
            raise ValueError("Combined fit result does not exist")
        existing = self._repository.get_combined_hypothesis_by_key(idempotency_key.strip())
        if existing is not None:
            if (
                existing.review_revision_id != review.revision_id
                or existing.combined_fit_result_id != result.id
                or existing.actor_id != actor_id.strip()
            ):
                raise ValueError("Combined hypothesis idempotency key is used for different inputs")
            return existing
        input_ids = tuple(
            sorted(
                (part.profile_revision_id for part in result.part_fits),
                key=str,
            )
        )
        context_ids = tuple(sorted(set(archaeological_context_revision_ids), key=str))
        components = tuple(sorted(context_components, key=lambda item: item.name))
        fit_backend_version = result.provenance.implementation_version
        if fit_backend_version is None:
            raise ValueError("Combined fit provenance has no backend version")
        parent_ids = (
            result.id,
            review.revision_id,
            result.placement_alternative_id,
            result.reference_profile_revision_id,
            search_context_id,
            *input_ids,
            *context_ids,
        )
        hypothesis = CombinedProfileMatchHypothesis(
            id=self._id_factory(),
            combined_fit_result_id=result.id,
            review_revision_id=review.revision_id,
            placement_alternative_id=result.placement_alternative_id,
            reference_profile_id=result.reference_profile_id,
            reference_profile_revision_id=result.reference_profile_revision_id,
            input_profile_revision_ids=input_ids,
            part_fits=result.part_fits,
            combined_geometry_score=result.combined_geometry_score,
            search_context_id=search_context_id,
            archaeological_context_revision_ids=context_ids,
            context_components=components,
            fit_backend_id=result.provenance.implementation_id,
            fit_backend_version=fit_backend_version,
            researcher_confidence=review.researcher_confidence,
            decision_note=review.decision_note,
            provenance=Provenance(
                method_id="combined-profile.researcher-review",
                implementation_id="manual",
                implementation_version="1.0",
                parent_ids=parent_ids,
                created_at=self._clock(),
            ),
            idempotency_key=idempotency_key.strip(),
            actor_id=actor_id.strip(),
            created_at=self._clock(),
        )
        self._repository.save_combined_hypothesis(hypothesis)
        return hypothesis

    @staticmethod
    def _placement_validation(
        group: CombinedProfileGroupRequest,
    ) -> tuple[PlacementValidationState, tuple[str, ...]]:
        if len({item.unit for item in group.inputs}) != 1:
            return (
                PlacementValidationState.UNIT_CONFLICT,
                ("Input physical units do not agree",),
            )
        if any(item.axis_revision_id is None for item in group.inputs):
            return (
                PlacementValidationState.AXIS_CONFLICT,
                ("One or more input axis revisions are unavailable",),
            )
        return PlacementValidationState.VALID, ()
