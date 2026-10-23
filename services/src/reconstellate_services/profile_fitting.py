"""Application orchestration for exact profile fitting."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Protocol

from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import (
    FitAttemptStatus,
    FitScoreComponent,
    ProfileFitAlternative,
    ProfileFitAttempt,
    ProfileFitRequest,
    ProfileHeightDirection,
    ProfileInterval,
    ProfileSurfacePolicy,
    RigidTransform2D,
    SurfaceFitMetrics,
)
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty

from reconstellate_services.repositories import ProfileFitRepository


@dataclass(frozen=True, slots=True)
class FitAlternativeDraft:
    """Backend-neutral exact-fit output before persistence identities and ranks."""

    transform: RigidTransform2D
    metrics: tuple[SurfaceFitMetrics, ...]
    combined_score: float
    uncertainty: Uncertainty
    within_uncertainty_of_best: bool
    warnings: tuple[str, ...] = ()
    height_direction: ProfileHeightDirection = ProfileHeightDirection.UNDETERMINED
    reference_height_offset: float = 0.0
    score_components: tuple[FitScoreComponent, ...] = ()


class ProfileFittingBackend(Protocol):
    backend_id: str
    backend_version: str

    def fit(
        self,
        request: ProfileFitRequest,
        target: Profile2D,
        reference: Profile2D,
    ) -> tuple[FitAlternativeDraft, ...]: ...


@dataclass(frozen=True, slots=True)
class ProfileFitResult:
    request: ProfileFitRequest
    attempt: ProfileFitAttempt
    alternatives: tuple[ProfileFitAlternative, ...]


class ProfileFittingService:
    def __init__(
        self,
        repository: ProfileFitRepository,
        backend: ProfileFittingBackend,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._backend = backend
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_request(
        self,
        retrieval_candidate_id: EntityId,
        *,
        idempotency_key: str,
        actor_id: str,
        target_interval: ProfileInterval = ProfileInterval(0.0, 1.0),
        reference_interval: ProfileInterval = ProfileInterval(0.0, 1.0),
        initial_transform: RigidTransform2D = RigidTransform2D(0.0, 0.0, 0.0),
        surface_policy: ProfileSurfacePolicy = ProfileSurfacePolicy.PROFILE_CURVE,
        parameters: tuple[Parameter, ...] = (),
    ) -> ProfileFitRequest:
        candidate = self._repository.get_retrieval_candidate(retrieval_candidate_id)
        if candidate is None:
            raise ValueError("Retrieval candidate does not exist")
        retrieval_attempt = self._repository.get_retrieval_attempt(candidate.attempt_id)
        if retrieval_attempt is None:
            raise ValueError("Retrieval attempt does not exist")
        retrieval_request = self._repository.get_retrieval_request(retrieval_attempt.request_id)
        if retrieval_request is None:
            raise ValueError("Retrieval request does not exist")
        target = self._repository.get_observed_profile(retrieval_request.target_profile_revision_id)
        reference = self._repository.get_reference_profile(candidate.reference_revision_id)
        if target is None or reference is None:
            raise ValueError("Frozen fit geometry is unavailable")
        self._reference_geometry(
            reference.reference.observed_profile_id,
            reference.reference.profile,
        )
        request = ProfileFitRequest(
            id=self._id_factory(),
            retrieval_candidate_id=candidate.id,
            target_profile_id=retrieval_request.target_profile_id,
            target_profile_revision_id=retrieval_request.target_profile_revision_id,
            reference_profile_id=candidate.reference_profile_id,
            reference_profile_revision_id=candidate.reference_revision_id,
            target_interval=target_interval,
            reference_interval=reference_interval,
            initial_transform=initial_transform,
            surface_policy=surface_policy,
            backend_id=self._backend.backend_id.strip(),
            backend_version=self._backend.backend_version.strip(),
            parameters=tuple(sorted(parameters, key=lambda item: item.name)),
            idempotency_key=idempotency_key.strip(),
            actor_id=actor_id.strip(),
            created_at=self._clock(),
        )
        existing = self._repository.get_fit_request_by_key(request.idempotency_key)
        if existing is not None:
            if not self._same_inputs(existing, request):
                raise ValueError("Fit idempotency key is already used for different inputs")
            return existing
        self._repository.save_fit_request(request)
        return request

    def run(self, request_id: EntityId) -> ProfileFitResult:
        request = self._require_request(request_id)
        attempt = self._repository.get_fit_attempt_for_request(request.id)
        if attempt is not None and attempt.status.terminal:
            return self._result(request, attempt)
        if attempt is None:
            attempt = self._new_attempt(request.id)
            self._repository.append_fit_attempt(attempt, None)
        return self._run_attempt(request, attempt)

    def retry(self, request_id: EntityId) -> ProfileFitResult:
        request = self._require_request(request_id)
        current = self._repository.get_fit_attempt_for_request(request.id)
        if current is None or current.status not in {
            FitAttemptStatus.FAILED,
            FitAttemptStatus.CANCELLED,
        }:
            raise ValueError("Only a failed or cancelled fit attempt may be retried")
        attempt = self._new_attempt(request.id)
        self._repository.append_fit_attempt(attempt, None)
        return self._run_attempt(request, attempt)

    def cancel(self, request_id: EntityId) -> ProfileFitResult:
        request = self._require_request(request_id)
        attempt = self._repository.get_fit_attempt_for_request(request.id)
        if attempt is None:
            attempt = self._new_attempt(request.id)
            self._repository.append_fit_attempt(attempt, None)
        if attempt.status.terminal:
            return self._result(request, attempt)
        cancelled = self._next_attempt(attempt, FitAttemptStatus.CANCELLED)
        self._repository.append_fit_attempt(cancelled, attempt.revision_id)
        return ProfileFitResult(request, cancelled, ())

    def _run_attempt(
        self,
        request: ProfileFitRequest,
        attempt: ProfileFitAttempt,
    ) -> ProfileFitResult:
        if attempt.status is FitAttemptStatus.QUEUED:
            running = self._next_attempt(attempt, FitAttemptStatus.RUNNING)
            self._repository.append_fit_attempt(running, attempt.revision_id)
            attempt = running
        try:
            target, reference = self._geometry(request)
            drafts = self._backend.fit(request, target, reference)
            ordered = tuple(
                sorted(
                    drafts,
                    key=lambda item: (
                        -item.combined_score,
                        item.transform.translation_x,
                        item.transform.translation_y,
                        item.transform.rotation_radians,
                    ),
                )
            )
            alternatives = tuple(
                ProfileFitAlternative(
                    id=self._id_factory(),
                    attempt_id=attempt.id,
                    rank=rank,
                    transform=draft.transform,
                    metrics=tuple(sorted(draft.metrics, key=lambda item: item.channel.value)),
                    combined_score=draft.combined_score,
                    uncertainty=draft.uncertainty,
                    within_uncertainty_of_best=draft.within_uncertainty_of_best,
                    warnings=tuple(sorted(set(draft.warnings))),
                    height_direction=draft.height_direction,
                    reference_height_offset=draft.reference_height_offset,
                    score_components=tuple(
                        sorted(draft.score_components, key=lambda item: item.name)
                    ),
                    provenance=Provenance(
                        method_id="profile-fitting.exact",
                        implementation_id=request.backend_id,
                        implementation_version=request.backend_version,
                        parent_ids=(
                            attempt.id,
                            request.target_profile_revision_id,
                            request.reference_profile_revision_id,
                            request.retrieval_candidate_id,
                        ),
                        parameters=request.parameters,
                        created_at=self._clock(),
                        uncertainty=draft.uncertainty,
                    ),
                )
                for rank, draft in enumerate(ordered, start=1)
            )
            status = (
                FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES
                if alternatives
                else FitAttemptStatus.COMPLETED_NO_FIT
            )
            completed = self._next_attempt(
                attempt,
                status,
                alternative_ids=tuple(item.id for item in alternatives),
            )
            self._repository.complete_fit(completed, alternatives, attempt.revision_id)
            return ProfileFitResult(request, completed, alternatives)
        except Exception as error:
            failed = self._next_attempt(
                attempt,
                FitAttemptStatus.FAILED,
                error_code=type(error).__name__,
                diagnostics=str(error).strip() or "Fitting backend failed without details",
            )
            self._repository.append_fit_attempt(failed, attempt.revision_id)
            return ProfileFitResult(request, failed, ())

    def _geometry(self, request: ProfileFitRequest) -> tuple[Profile2D, Profile2D]:
        target = self._repository.get_observed_profile(request.target_profile_revision_id)
        reference = self._repository.get_reference_profile(request.reference_profile_revision_id)
        if target is None or reference is None:
            raise ValueError("Frozen fit geometry is unavailable")
        return target.profile, self._reference_geometry(
            reference.reference.observed_profile_id,
            reference.reference.profile,
        )

    def _reference_geometry(
        self,
        observed_profile_id: EntityId | None,
        embedded_profile: Profile2D | None,
    ) -> Profile2D:
        if embedded_profile is not None:
            return embedded_profile
        if observed_profile_id is None:
            raise ValueError("Reference profile has no geometry origin")
        observed = self._repository.get_observed_profile(observed_profile_id)
        if observed is None:
            raise ValueError("Reference observed geometry is unavailable")
        return observed.profile

    def _require_request(self, request_id: EntityId) -> ProfileFitRequest:
        request = self._repository.get_fit_request(request_id)
        if request is None:
            raise ValueError("Profile fit request does not exist")
        if (
            request.backend_id != self._backend.backend_id
            or request.backend_version != self._backend.backend_version
        ):
            raise ValueError("Configured fitting backend does not match frozen request")
        return request

    def _new_attempt(self, request_id: EntityId) -> ProfileFitAttempt:
        now = self._clock()
        return ProfileFitAttempt(
            id=self._id_factory(),
            revision_id=self._id_factory(),
            revision=1,
            request_id=request_id,
            status=FitAttemptStatus.QUEUED,
            alternative_ids=(),
            started_at=now,
            updated_at=now,
            correlation_id=str(self._id_factory()),
        )

    def _next_attempt(
        self,
        current: ProfileFitAttempt,
        status: FitAttemptStatus,
        *,
        alternative_ids: tuple[EntityId, ...] = (),
        error_code: str | None = None,
        diagnostics: str | None = None,
    ) -> ProfileFitAttempt:
        return replace(
            current,
            revision_id=self._id_factory(),
            revision=current.revision + 1,
            supersedes_revision_id=current.revision_id,
            status=status,
            alternative_ids=alternative_ids,
            updated_at=self._clock(),
            error_code=error_code,
            diagnostics=diagnostics,
        )

    def _result(self, request: ProfileFitRequest, attempt: ProfileFitAttempt) -> ProfileFitResult:
        return ProfileFitResult(
            request,
            attempt,
            self._repository.list_fit_alternatives(attempt.id),
        )

    @staticmethod
    def _same_inputs(existing: ProfileFitRequest, proposed: ProfileFitRequest) -> bool:
        return (
            replace(
                existing,
                id=proposed.id,
                created_at=proposed.created_at,
            )
            == proposed
        )
