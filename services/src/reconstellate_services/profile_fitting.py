"""Application orchestration for exact profile fitting."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from hashlib import sha256
from math import isfinite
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
from reconstellate_core.profile_matching import (
    ProfileRetrievalCandidate,
    ProfileRetrievalRequest,
)
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.units import LengthUnit, millimetres_per_unit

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


@dataclass(frozen=True, slots=True)
class PreparedProfileFit:
    """Frozen inputs of one running attempt; ``execute`` needs nothing but this value.

    Everything here is loaded by ``prepare`` on the thread that owns the project
    connection. ``execute`` works from this value alone, so it may run on a worker
    thread, and the outcome is stored by ``complete`` or ``fail`` back on the owner
    thread. ``result`` is set when nothing is left to run: the attempt already ended,
    or loading its inputs failed.
    """

    request: ProfileFitRequest
    attempt: ProfileFitAttempt
    target: Profile2D | None = None
    reference: Profile2D | None = None
    result: ProfileFitResult | None = None


# An attempt in one of these states may be run again as a new attempt of the same request.
_RETRYABLE = frozenset(
    {
        FitAttemptStatus.FAILED,
        FitAttemptStatus.CANCELLED,
        FitAttemptStatus.INTERRUPTED,
    }
)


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
        candidate, retrieval_request = self._retrieval_inputs(retrieval_candidate_id)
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
        # The pair must be resolvable, and drawn in one unit, before the request is frozen.
        self._geometry(request)
        existing = self._repository.get_fit_request_by_key(request.idempotency_key)
        if existing is not None:
            if not self._same_inputs(existing, request):
                raise ValueError("Fit idempotency key is already used for different inputs")
            return existing
        self._repository.save_fit_request(request)
        return request

    @property
    def backend_identity(self) -> tuple[str, str]:
        """Id and version of the backend this service fits with."""
        return (self._backend.backend_id, self._backend.backend_version)

    def comparison_unit(self, retrieval_candidate_id: EntityId) -> LengthUnit:
        """The unit a candidate's target is drawn in; its reference is required to share it."""
        _candidate, retrieval_request = self._retrieval_inputs(retrieval_candidate_id)
        target = self._repository.get_observed_profile(retrieval_request.target_profile_revision_id)
        if target is None:
            raise ValueError("Frozen fit geometry is unavailable")
        return target.profile.unit

    def run(self, request_id: EntityId) -> ProfileFitResult:
        """Prepare, execute and complete on the calling thread."""
        return self._run_prepared(self.prepare(request_id))

    def retry(self, request_id: EntityId) -> ProfileFitResult:
        """Run a new attempt of the same request on the calling thread."""
        return self._run_prepared(self.prepare_retry(request_id))

    def outcome(self, request_id: EntityId) -> ProfileFitResult:
        """The attempt's current state and alternatives; nothing is run or written."""
        request = self._request(request_id)
        attempt = self._repository.get_fit_attempt_for_request(request.id)
        if attempt is None:
            raise ValueError("Profile fit attempt does not exist")
        return self._result(request, attempt)

    def prepare(self, request_id: EntityId) -> PreparedProfileFit:
        """Load the frozen pair and mark the attempt running, or report how it ended.

        Called on the thread that owns the project connection. A finished attempt is
        returned as it is, and a failure while loading its inputs ends the attempt as
        failed exactly as a plain run would.
        """
        request = self._require_request(request_id)
        attempt = self._repository.get_fit_attempt_for_request(request.id)
        if attempt is not None and attempt.status.terminal:
            return PreparedProfileFit(request, attempt, result=self._result(request, attempt))
        if attempt is None:
            attempt = self._new_attempt(request.id)
            self._repository.append_fit_attempt(attempt, None)
        if attempt.status is FitAttemptStatus.QUEUED:
            running = self._next_attempt(attempt, FitAttemptStatus.RUNNING)
            self._repository.append_fit_attempt(running, attempt.revision_id)
            attempt = running
        try:
            target, reference = self._geometry(request)
        except Exception as error:
            return PreparedProfileFit(
                request, attempt, result=self._record_failure(request, attempt, error)
            )
        return PreparedProfileFit(request, attempt, target, reference)

    def prepare_retry(self, request_id: EntityId) -> PreparedProfileFit:
        """Start a new attempt of a request whose last attempt may be retried, and prepare it.

        Called on the thread that owns the project connection. The earlier attempt
        stays in history with its diagnostics; nothing of it is resumed.
        """
        request = self._require_request(request_id)
        current = self._repository.get_fit_attempt_for_request(request.id)
        if current is None or current.status not in _RETRYABLE:
            raise ValueError("Only a failed, cancelled or interrupted fit attempt may be retried")
        self._repository.append_fit_attempt(self._new_attempt(request.id), None)
        return self.prepare(request.id)

    def execute(self, prepared: PreparedProfileFit) -> tuple[ProfileFitAlternative, ...]:
        """Fit the frozen pair and rank its alternatives; pure computation, worker-safe."""
        if prepared.result is not None or prepared.target is None or prepared.reference is None:
            raise ValueError("A finished fit attempt has nothing to execute")
        drafts = self._backend.fit(prepared.request, prepared.target, prepared.reference)
        return self._alternatives(prepared.request, prepared.attempt, drafts)

    def complete(
        self,
        prepared: PreparedProfileFit,
        alternatives: tuple[ProfileFitAlternative, ...],
    ) -> ProfileFitResult:
        """Store the terminal attempt with its ranked alternatives on the owner thread.

        When the attempt was cancelled or interrupted while the worker was busy, the
        stored state wins and the late alternatives are discarded. Alternatives the
        store refuses end the attempt as failed, as they would in a plain run.
        """
        status = (
            FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES
            if alternatives
            else FitAttemptStatus.COMPLETED_NO_FIT
        )
        completed = self._next_attempt(
            prepared.attempt,
            status,
            alternative_ids=tuple(item.id for item in alternatives),
        )
        try:
            self._repository.complete_fit(completed, alternatives, prepared.attempt.revision_id)
        except RuntimeError:
            return self._superseded(prepared.request, prepared.attempt)
        except Exception as error:
            return self.fail(prepared, error)
        return ProfileFitResult(prepared.request, completed, alternatives)

    def fail(self, prepared: PreparedProfileFit, error: Exception) -> ProfileFitResult:
        """Record a backend failure on the owner thread; a closed attempt stays as it is."""
        return self._record_failure(prepared.request, prepared.attempt, error)

    def _run_prepared(self, prepared: PreparedProfileFit) -> ProfileFitResult:
        if prepared.result is not None:
            return prepared.result
        try:
            return self.complete(prepared, self.execute(prepared))
        except Exception as error:
            return self.fail(prepared, error)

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

    def interrupt(self, request_id: EntityId) -> ProfileFitAttempt:
        """Close an attempt its application abandoned; it never resumes by itself."""
        request = self._require_request(request_id)
        attempt = self._repository.get_fit_attempt_for_request(request.id)
        if attempt is None:
            raise ValueError("Profile fit attempt does not exist")
        if attempt.status.terminal:
            return attempt
        return self._append_interrupted(attempt, self._clock())

    def interrupt_abandoned(self, interrupted_at: datetime) -> tuple[ProfileFitAttempt, ...]:
        """Close every attempt still queued or running, stamped with one reopen time."""
        return tuple(
            self._append_interrupted(attempt, interrupted_at)
            for attempt in self._repository.list_fit_attempts()
            if not attempt.status.terminal
        )

    def _append_interrupted(
        self, attempt: ProfileFitAttempt, interrupted_at: datetime
    ) -> ProfileFitAttempt:
        interrupted = self._next_attempt(
            attempt, FitAttemptStatus.INTERRUPTED, updated_at=interrupted_at
        )
        self._repository.append_fit_attempt(interrupted, attempt.revision_id)
        return interrupted

    def _alternatives(
        self,
        request: ProfileFitRequest,
        attempt: ProfileFitAttempt,
        drafts: tuple[FitAlternativeDraft, ...],
    ) -> tuple[ProfileFitAlternative, ...]:
        """Rank what the backend returned into immutable alternatives; storage is not touched."""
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
        return tuple(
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
                score_components=tuple(sorted(draft.score_components, key=lambda item: item.name)),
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

    def _record_failure(
        self,
        request: ProfileFitRequest,
        attempt: ProfileFitAttempt,
        error: Exception,
    ) -> ProfileFitResult:
        failed = self._next_attempt(
            attempt,
            FitAttemptStatus.FAILED,
            error_code=type(error).__name__,
            diagnostics=str(error).strip() or "Fitting backend failed without details",
        )
        try:
            self._repository.append_fit_attempt(failed, attempt.revision_id)
        except RuntimeError:
            return self._superseded(request, attempt)
        return ProfileFitResult(request, failed, ())

    def _superseded(
        self, request: ProfileFitRequest, attempt: ProfileFitAttempt
    ) -> ProfileFitResult:
        """Return what is stored after the repository refused a write from a busy worker."""
        current = self._repository.get_fit_attempt(attempt.id)
        if (
            current is None
            or not current.status.terminal
            or current.revision_id == attempt.revision_id
        ):
            raise
        return self._result(request, current)

    def _geometry(self, request: ProfileFitRequest) -> tuple[Profile2D, Profile2D]:
        """The frozen pair in one unit: a rigid fit has no scale to reconcile two of them."""
        target = self._repository.get_observed_profile(request.target_profile_revision_id)
        reference = self._repository.get_reference_profile(request.reference_profile_revision_id)
        if target is None or reference is None:
            raise ValueError("Frozen fit geometry is unavailable")
        geometry = self._reference_geometry(
            reference.reference.observed_profile_id,
            reference.reference.profile,
        )
        if target.profile.unit != geometry.unit:
            raise ValueError(
                "Fit geometry uses different units: "
                f"target in {target.profile.unit.value}, reference in {geometry.unit.value}"
            )
        return target.profile, geometry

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

    def _retrieval_inputs(
        self, retrieval_candidate_id: EntityId
    ) -> tuple[ProfileRetrievalCandidate, ProfileRetrievalRequest]:
        """The retrieval candidate a fit freezes and the search request that ranked it."""
        candidate = self._repository.get_retrieval_candidate(retrieval_candidate_id)
        if candidate is None:
            raise ValueError("Retrieval candidate does not exist")
        retrieval_attempt = self._repository.get_retrieval_attempt(candidate.attempt_id)
        if retrieval_attempt is None:
            raise ValueError("Retrieval attempt does not exist")
        retrieval_request = self._repository.get_retrieval_request(retrieval_attempt.request_id)
        if retrieval_request is None:
            raise ValueError("Retrieval request does not exist")
        return candidate, retrieval_request

    def _request(self, request_id: EntityId) -> ProfileFitRequest:
        request = self._repository.get_fit_request(request_id)
        if request is None:
            raise ValueError("Profile fit request does not exist")
        return request

    def _require_request(self, request_id: EntityId) -> ProfileFitRequest:
        request = self._request(request_id)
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
        updated_at: datetime | None = None,
    ) -> ProfileFitAttempt:
        return replace(
            current,
            revision_id=self._id_factory(),
            revision=current.revision + 1,
            supersedes_revision_id=current.revision_id,
            status=status,
            alternative_ids=alternative_ids,
            updated_at=updated_at or self._clock(),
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


def _comparison_key(
    candidate_id: EntityId,
    target_interval: ProfileInterval,
    reference_interval: ProfileInterval,
    surface_policy: ProfileSurfacePolicy,
    actor_id: str,
    backend_id: str,
    backend_version: str,
    tolerance: float,
) -> str:
    """One value for one set of inputs: whatever changes the result changes the key.

    A new backend version or another tolerance must lead to a new request, not to a
    conflict with the one frozen earlier for the same pair.
    """
    inputs = (
        str(candidate_id),
        target_interval.start,
        target_interval.end,
        reference_interval.start,
        reference_interval.end,
        surface_policy.value,
        actor_id,
        backend_id,
        backend_version,
        repr(tolerance),
    )
    digest = sha256(repr(inputs).encode("utf-8")).hexdigest()[:16]
    return f"candidate-fit:{candidate_id}:{digest}"


class CandidateFitService:
    """Start the exact comparison of one retrieval candidate the same way from every adapter.

    One candidate with one set of fit inputs is one fit request, however often the
    researcher asks for it. The inputs include the backend and the residual tolerance
    the score is counted in. Asking again for a finished comparison shows its stored
    result instead of computing a second copy; after a failed, cancelled or interrupted
    attempt it starts a new attempt under the same request, so the earlier outcome stays
    in history.
    """

    def __init__(self, fitting: ProfileFittingService, *, residual_tolerance_mm: float) -> None:
        if not isfinite(residual_tolerance_mm) or residual_tolerance_mm <= 0.0:
            raise ValueError("The residual tolerance must be a positive length in millimetres")
        self._fitting = fitting
        self._residual_tolerance_mm = float(residual_tolerance_mm)

    @property
    def residual_tolerance_mm(self) -> float:
        """The drawing accuracy the comparison counts its residual in."""
        return self._residual_tolerance_mm

    def start(
        self,
        retrieval_candidate_id: EntityId,
        *,
        actor_id: str,
        target_interval: ProfileInterval = ProfileInterval(0.0, 1.0),
        reference_interval: ProfileInterval = ProfileInterval(0.0, 1.0),
        surface_policy: ProfileSurfacePolicy = ProfileSurfacePolicy.PROFILE_CURVE,
    ) -> PreparedProfileFit:
        """Freeze the request and prepare its attempt.

        Called on the thread that owns the project connection: like ``prepare`` this
        writes and never fits.
        """
        # The tolerance is a length of the real vessel, so it is stated for the unit the
        # pair is drawn in.
        unit = self._fitting.comparison_unit(retrieval_candidate_id)
        scale = millimetres_per_unit(unit)
        if scale is None:
            raise ValueError(
                "A residual tolerance in millimetres cannot apply to a pair drawn in "
                f"{unit.value}; calibrate both profiles in a physical unit"
            )
        tolerance = self._residual_tolerance_mm / scale
        backend_id, backend_version = self._fitting.backend_identity
        request = self._fitting.create_request(
            retrieval_candidate_id,
            idempotency_key=_comparison_key(
                retrieval_candidate_id,
                target_interval,
                reference_interval,
                surface_policy,
                actor_id,
                backend_id,
                backend_version,
                tolerance,
            ),
            actor_id=actor_id,
            target_interval=target_interval,
            reference_interval=reference_interval,
            surface_policy=surface_policy,
            parameters=(Parameter("residual_tolerance", tolerance),),
        )
        prepared = self._fitting.prepare(request.id)
        if prepared.result is not None and prepared.attempt.status in _RETRYABLE:
            return self._fitting.prepare_retry(request.id)
        return prepared
