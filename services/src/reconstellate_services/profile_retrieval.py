"""Idempotent candidate retrieval over frozen profile-library inputs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum

from reconstellate_core.archaeology_context import (
    ChronologicalInterval,
    GeographicRadiusFilter,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import ReferenceProfileSourceKind
from reconstellate_core.profile_descriptors import (
    ContextConstraintMode,
    ProfileFeatureDescriptor,
    ReferenceCandidateProjection,
    ReferenceCorpusQuery,
)
from reconstellate_core.profile_matching import (
    ComponentWeight,
    ProfileRetrievalAttempt,
    ProfileRetrievalCandidate,
    ProfileRetrievalRequest,
    ReferenceCorpusScope,
    ReferenceSearchContext,
    RetrievalAttemptStatus,
    RetrievalScoreComponent,
)
from reconstellate_core.provenance import Parameter, Provenance

from reconstellate_services.reference_corpus import (
    IndexedReference,
    ProfileIndexService,
    ReferenceCorpusService,
)
from reconstellate_services.repositories import ProfileRetrievalRepository


@dataclass(frozen=True, slots=True)
class ProfileRetrievalResult:
    request: ProfileRetrievalRequest
    attempt: ProfileRetrievalAttempt
    candidates: tuple[ProfileRetrievalCandidate, ...]


@dataclass(frozen=True, slots=True)
class PreparedProfileRetrieval:
    """Frozen inputs of one running attempt; ``execute`` needs nothing but this value.

    Everything here is loaded by ``prepare`` on the thread that owns the project
    connection. ``execute`` works from this value alone, so it may run on a worker
    thread, and the outcome is stored by ``complete`` or ``fail`` back on the owner
    thread. ``result`` is set when nothing is left to run: the attempt already ended,
    or loading its inputs failed.
    """

    request: ProfileRetrievalRequest
    attempt: ProfileRetrievalAttempt
    target: ProfileFeatureDescriptor | None = None
    references: tuple[ReferenceCandidateProjection, ...] = ()
    result: ProfileRetrievalResult | None = None


class ProfileEligibilityMode(StrEnum):
    ACCEPTED_ONLY = "accepted_only"
    RESEARCH_RAW_EXPLICIT = "research_raw_explicit"


class MeanAbsoluteDescriptorScorer:
    """Baseline scorer for already-normalised, same-version descriptor vectors."""

    def score(
        self,
        target: ProfileFeatureDescriptor,
        reference: ProfileFeatureDescriptor,
    ) -> float:
        if (
            target.descriptor_name != reference.descriptor_name
            or target.descriptor_version != reference.descriptor_version
        ):
            raise ValueError("Descriptor name/version mismatch")
        target_values = {item.name: item.value for item in target.values}
        reference_values = {item.name: item.value for item in reference.values}
        if target_values.keys() != reference_values.keys():
            raise ValueError("Descriptor vectors expose different components")
        distance = sum(
            abs(target_values[name] - reference_values[name]) for name in target_values
        ) / len(target_values)
        return 1.0 / (1.0 + distance)


class ProfileRetrievalService:
    def __init__(
        self,
        repository: ProfileRetrievalRepository,
        reference_corpus: ReferenceCorpusService,
        *,
        scorer: MeanAbsoluteDescriptorScorer | None = None,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._corpus = reference_corpus
        self._scorer = scorer or MeanAbsoluteDescriptorScorer()
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_request(
        self,
        target_profile_id: EntityId,
        target_descriptor_id: EntityId,
        *,
        descriptor_name: str,
        descriptor_version: str,
        idempotency_key: str,
        actor_id: str,
        backend_id: str = "mean-absolute-descriptor",
        backend_version: str = "1.0",
        source_kinds: tuple[ReferenceProfileSourceKind, ...] = (),
        source_namespaces: tuple[str, ...] = (),
        required_tags: tuple[str, ...] = (),
        subject_ids: tuple[EntityId, ...] = (),
        selected_context_revision_ids: tuple[EntityId, ...] = (),
        culture_concept_ids: tuple[EntityId, ...] = (),
        chronological_interval: ChronologicalInterval | None = None,
        geographic_radius: GeographicRadiusFilter | None = None,
        context_mode: ContextConstraintMode = ContextConstraintMode.SOFT,
        weights: tuple[ComponentWeight, ...] = (
            ComponentWeight("chronology", 0.2),
            ComponentWeight("culture", 0.2),
            ComponentWeight("geography", 0.2),
            ComponentWeight("geometry", 1.0),
        ),
        parameters: tuple[Parameter, ...] = (),
        eligibility_mode: ProfileEligibilityMode = ProfileEligibilityMode.ACCEPTED_ONLY,
    ) -> ProfileRetrievalRequest:
        descriptor = self._repository.get_profile_descriptor(target_descriptor_id)
        if descriptor is None or descriptor.profile_id != target_profile_id:
            raise ValueError("Target descriptor does not belong to the target profile")
        if (
            descriptor.descriptor_name != descriptor_name
            or descriptor.descriptor_version != descriptor_version
        ):
            raise ValueError("Target descriptor does not match requested name/version")
        if eligibility_mode is ProfileEligibilityMode.ACCEPTED_ONLY:
            if self._repository.get_profile_metadata(target_profile_id) is None:
                raise ValueError("Baseline retrieval target must be an accepted library profile")
        elif self._repository.get_observed_profile(target_profile_id) is None:
            raise ValueError("Explicit research mode requires an observed raw profile")
        if any(item.name == "eligibility_mode" for item in parameters):
            raise ValueError("eligibility_mode is controlled by the typed request argument")
        frozen_parameters = (
            *parameters,
            Parameter("eligibility_mode", eligibility_mode.value),
        )
        selected_ids = tuple(sorted(set(selected_context_revision_ids), key=str))
        available_revisions = {
            context.revision_id
            for context in self._repository.list_context_hypotheses(target_profile_id)
        }
        if not set(selected_ids).issubset(available_revisions):
            raise ValueError("Search context references an unavailable target hypothesis revision")
        now = self._clock()
        context = ReferenceSearchContext(
            id=self._id_factory(),
            selected_context_revision_ids=selected_ids,
            culture_concept_ids=tuple(sorted(set(culture_concept_ids), key=str)),
            chronological_interval=chronological_interval,
            geographic_radius=geographic_radius,
            mode=context_mode,
            weights=tuple(sorted(weights, key=lambda item: item.name)),
            created_at=now,
        )
        request = ProfileRetrievalRequest(
            id=self._id_factory(),
            target_profile_id=target_profile_id,
            target_profile_revision_id=target_profile_id,
            target_descriptor_id=target_descriptor_id,
            descriptor_name=descriptor_name.strip(),
            descriptor_version=descriptor_version.strip(),
            corpus_scope=ReferenceCorpusScope(
                source_kinds=tuple(sorted(set(source_kinds), key=str)),
                source_namespaces=tuple(sorted(set(source_namespaces))),
                required_tags=tuple(
                    sorted({tag.strip().casefold() for tag in required_tags if tag.strip()})
                ),
                subject_ids=tuple(sorted(set(subject_ids), key=str)),
            ),
            search_context=context,
            backend_id=backend_id.strip(),
            backend_version=backend_version.strip(),
            parameters=tuple(sorted(frozen_parameters, key=lambda item: item.name)),
            idempotency_key=idempotency_key.strip(),
            actor_id=actor_id.strip(),
            created_at=now,
        )
        existing = self._repository.get_retrieval_request_by_key(request.idempotency_key)
        if existing is not None:
            if not self._same_inputs(existing, request):
                raise ValueError("Retrieval idempotency key is already used for different inputs")
            return existing
        self._repository.save_retrieval_request(request)
        return request

    def run(self, request_id: EntityId) -> ProfileRetrievalResult:
        """Prepare, execute and complete on the calling thread."""
        prepared = self.prepare(request_id)
        if prepared.result is not None:
            return prepared.result
        try:
            candidates = self.execute(prepared)
            return self.complete(prepared, candidates)
        except Exception as error:
            return self.fail(prepared, error)

    def outcome(self, request_id: EntityId) -> ProfileRetrievalResult:
        """The attempt's current state and candidates; nothing is run or written."""
        request = self._request(request_id)
        attempt = self._repository.get_retrieval_attempt_for_request(request.id)
        if attempt is None:
            raise ValueError("Profile retrieval attempt does not exist")
        return self._result(request, attempt)

    def prepare(self, request_id: EntityId) -> PreparedProfileRetrieval:
        """Load the frozen inputs and mark the attempt running, or report how it ended.

        Called on the thread that owns the project connection. A finished attempt is
        returned as it is, and a failure while loading its inputs ends the attempt as
        failed exactly as a plain run would.
        """
        request = self._request(request_id)
        attempt = self._repository.get_retrieval_attempt_for_request(request.id)
        if attempt is not None and attempt.status.terminal:
            return PreparedProfileRetrieval(request, attempt, result=self._result(request, attempt))
        if attempt is None:
            attempt = ProfileRetrievalAttempt(
                id=self._id_factory(),
                revision_id=self._id_factory(),
                revision=1,
                request_id=request.id,
                status=RetrievalAttemptStatus.QUEUED,
                candidate_ids=(),
                started_at=self._clock(),
                updated_at=self._clock(),
                correlation_id=str(self._id_factory()),
            )
            self._repository.append_retrieval_attempt(attempt, None)
        if attempt.status is RetrievalAttemptStatus.QUEUED:
            running = self._next_attempt(attempt, RetrievalAttemptStatus.RUNNING)
            self._repository.append_retrieval_attempt(running, attempt.revision_id)
            attempt = running
        try:
            target = self._repository.get_profile_descriptor(request.target_descriptor_id)
            if target is None:
                raise ValueError("Frozen target descriptor is unavailable")
            references = self._corpus.query(self._query(request))
        except Exception as error:
            return PreparedProfileRetrieval(
                request, attempt, result=self._record_failure(request, attempt, error)
            )
        return PreparedProfileRetrieval(request, attempt, target, references)

    def execute(self, prepared: PreparedProfileRetrieval) -> tuple[ProfileRetrievalCandidate, ...]:
        """Rank the frozen references; pure computation, safe on a worker thread."""
        if prepared.result is not None or prepared.target is None:
            raise ValueError("A finished retrieval attempt has nothing to execute")
        return self._rank(prepared.request, prepared.attempt, prepared.target, prepared.references)

    def complete(
        self,
        prepared: PreparedProfileRetrieval,
        candidates: tuple[ProfileRetrievalCandidate, ...],
    ) -> ProfileRetrievalResult:
        """Store the terminal attempt with its ranked candidates on the owner thread.

        When the attempt was cancelled or interrupted while the worker was busy, the
        stored state wins and the late ranking is discarded.
        """
        attempt = prepared.attempt
        status = (
            RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES
            if candidates
            else RetrievalAttemptStatus.COMPLETED_NO_CANDIDATES
        )
        completed = self._next_attempt(
            attempt, status, candidate_ids=tuple(candidate.id for candidate in candidates)
        )
        try:
            self._repository.complete_retrieval(completed, candidates, attempt.revision_id)
        except RuntimeError:
            return self._superseded(prepared.request, attempt)
        return ProfileRetrievalResult(prepared.request, completed, candidates)

    def fail(self, prepared: PreparedProfileRetrieval, error: Exception) -> ProfileRetrievalResult:
        """Record a backend failure on the owner thread; a closed attempt stays as it is."""
        return self._record_failure(prepared.request, prepared.attempt, error)

    def _request(self, request_id: EntityId) -> ProfileRetrievalRequest:
        request = self._repository.get_retrieval_request(request_id)
        if request is None:
            raise ValueError("Profile retrieval request does not exist")
        return request

    def _result(
        self, request: ProfileRetrievalRequest, attempt: ProfileRetrievalAttempt
    ) -> ProfileRetrievalResult:
        return ProfileRetrievalResult(
            request, attempt, self._repository.list_retrieval_candidates(attempt.id)
        )

    def _record_failure(
        self,
        request: ProfileRetrievalRequest,
        attempt: ProfileRetrievalAttempt,
        error: Exception,
    ) -> ProfileRetrievalResult:
        failed = self._next_attempt(
            attempt,
            RetrievalAttemptStatus.FAILED,
            error_code=type(error).__name__,
            diagnostics=str(error).strip() or "Retrieval backend failed without details",
        )
        try:
            self._repository.append_retrieval_attempt(failed, attempt.revision_id)
        except RuntimeError:
            return self._superseded(request, attempt)
        return ProfileRetrievalResult(request, failed, ())

    def _superseded(
        self, request: ProfileRetrievalRequest, attempt: ProfileRetrievalAttempt
    ) -> ProfileRetrievalResult:
        """Return what is stored after the repository refused a write from a busy worker."""
        current = self._repository.get_retrieval_attempt(attempt.id)
        if (
            current is None
            or not current.status.terminal
            or current.revision_id == attempt.revision_id
        ):
            raise
        return self._result(request, current)

    @staticmethod
    def _query(request: ProfileRetrievalRequest) -> ReferenceCorpusQuery:
        context = request.search_context
        scope = request.corpus_scope
        return ReferenceCorpusQuery(
            source_kinds=frozenset(scope.source_kinds),
            source_namespaces=frozenset(scope.source_namespaces),
            required_tags=frozenset(scope.required_tags),
            subject_ids=frozenset(scope.subject_ids),
            culture_concept_ids=frozenset(context.culture_concept_ids),
            chronological_overlap=context.chronological_interval,
            geographic_radius=context.geographic_radius,
            descriptor_name=request.descriptor_name,
            descriptor_version=request.descriptor_version,
            context_mode=context.mode,
        )

    def cancel(self, request_id: EntityId) -> ProfileRetrievalResult:
        request = self._repository.get_retrieval_request(request_id)
        if request is None:
            raise ValueError("Profile retrieval request does not exist")
        attempt = self._repository.get_retrieval_attempt_for_request(request.id)
        if attempt is None:
            attempt = ProfileRetrievalAttempt(
                id=self._id_factory(),
                revision_id=self._id_factory(),
                revision=1,
                request_id=request.id,
                status=RetrievalAttemptStatus.QUEUED,
                candidate_ids=(),
                started_at=self._clock(),
                updated_at=self._clock(),
                correlation_id=str(self._id_factory()),
            )
            self._repository.append_retrieval_attempt(attempt, None)
        if attempt.status.terminal:
            return ProfileRetrievalResult(
                request,
                attempt,
                self._repository.list_retrieval_candidates(attempt.id),
            )
        cancelled = self._next_attempt(attempt, RetrievalAttemptStatus.CANCELLED)
        self._repository.append_retrieval_attempt(cancelled, attempt.revision_id)
        return ProfileRetrievalResult(request, cancelled, ())

    def interrupt(self, request_id: EntityId) -> ProfileRetrievalAttempt:
        """Close an attempt its application abandoned; it never resumes by itself."""
        request = self._repository.get_retrieval_request(request_id)
        if request is None:
            raise ValueError("Profile retrieval request does not exist")
        attempt = self._repository.get_retrieval_attempt_for_request(request.id)
        if attempt is None:
            raise ValueError("Profile retrieval attempt does not exist")
        if attempt.status.terminal:
            return attempt
        return self._append_interrupted(attempt, self._clock())

    def interrupt_abandoned(self, interrupted_at: datetime) -> tuple[ProfileRetrievalAttempt, ...]:
        """Close every attempt still queued or running, stamped with one reopen time."""
        return tuple(
            self._append_interrupted(attempt, interrupted_at)
            for attempt in self._repository.list_retrieval_attempts()
            if not attempt.status.terminal
        )

    def _append_interrupted(
        self, attempt: ProfileRetrievalAttempt, interrupted_at: datetime
    ) -> ProfileRetrievalAttempt:
        interrupted = self._next_attempt(
            attempt, RetrievalAttemptStatus.INTERRUPTED, updated_at=interrupted_at
        )
        self._repository.append_retrieval_attempt(interrupted, attempt.revision_id)
        return interrupted

    def _rank(
        self,
        request: ProfileRetrievalRequest,
        attempt: ProfileRetrievalAttempt,
        target: ProfileFeatureDescriptor,
        projections: tuple[ReferenceCandidateProjection, ...],
    ) -> tuple[ProfileRetrievalCandidate, ...]:
        context = request.search_context
        weights = {weight.name: weight.value for weight in context.weights}
        drafts = []
        for projection in projections:
            reference = projection.descriptor
            if reference is None:
                continue
            geometry_score = self._scorer.score(target, reference)
            compatibility = projection.context_compatibility
            raw_components = {
                "geometry": geometry_score,
                "culture": self._boolean_score(compatibility.culture),
                "chronology": self._boolean_score(compatibility.chronology),
                "geography": self._boolean_score(compatibility.geography),
            }
            components = tuple(
                RetrievalScoreComponent(
                    name=name,
                    score=score,
                    weight=weights.get(name, 0.0),
                    explanation=self._explanation(name, score),
                )
                for name, score in sorted(raw_components.items())
            )
            known = tuple(
                component
                for component in components
                if component.score is not None and component.weight > 0.0
            )
            overall = sum(
                component.score * component.weight  # type: ignore[operator]
                for component in known
            ) / sum(component.weight for component in known)
            drafts.append((projection, reference, components, overall))
        ordered = sorted(drafts, key=lambda item: (-item[3], str(item[0].record.id)))
        return tuple(
            ProfileRetrievalCandidate(
                id=self._id_factory(),
                attempt_id=attempt.id,
                rank=rank,
                reference_profile_id=projection.record.id,
                reference_revision_id=projection.record.id,
                target_descriptor_id=target.id,
                reference_descriptor_id=reference.id,
                components=components,
                overall_score=overall,
                provenance=Provenance(
                    method_id="profile-retrieval.rank",
                    implementation_id=request.backend_id,
                    implementation_version=request.backend_version,
                    parent_ids=(attempt.id, projection.record.id, target.id, reference.id),
                    parameters=request.parameters,
                    created_at=self._clock(),
                ),
            )
            for rank, (projection, reference, components, overall) in enumerate(ordered, start=1)
        )

    def _next_attempt(
        self,
        current: ProfileRetrievalAttempt,
        status: RetrievalAttemptStatus,
        *,
        candidate_ids: tuple[EntityId, ...] = (),
        error_code: str | None = None,
        diagnostics: str | None = None,
        updated_at: datetime | None = None,
    ) -> ProfileRetrievalAttempt:
        return replace(
            current,
            revision_id=self._id_factory(),
            revision=current.revision + 1,
            supersedes_revision_id=current.revision_id,
            status=status,
            candidate_ids=candidate_ids,
            updated_at=updated_at or self._clock(),
            error_code=error_code,
            diagnostics=diagnostics,
        )

    @staticmethod
    def _boolean_score(value: bool | None) -> float | None:
        return None if value is None else float(value)

    @staticmethod
    def _explanation(name: str, score: float | None) -> str:
        if score is None:
            return f"{name} context was not requested"
        if name == "geometry":
            return "Inverse mean absolute distance between same-version descriptor values"
        return f"{name} context {'matched' if score == 1.0 else 'did not match'}"

    @staticmethod
    def _same_inputs(
        existing: ProfileRetrievalRequest,
        proposed: ProfileRetrievalRequest,
    ) -> bool:
        return (
            replace(
                existing,
                id=proposed.id,
                search_context=replace(
                    existing.search_context,
                    id=proposed.search_context.id,
                    created_at=proposed.search_context.created_at,
                ),
                created_at=proposed.created_at,
            )
            == proposed
        )


@dataclass(frozen=True, slots=True)
class StartedCandidateSearch:
    """A prepared attempt together with the reference records the index pass could not describe."""

    prepared: PreparedProfileRetrieval
    unindexed: tuple[IndexedReference, ...]


class CandidateSearchService:
    """Start a candidate search the same way from every adapter.

    A search ranks what the index holds. Indexing what is missing is part of starting
    the search, not of the adapter: a plain retrieval over a corpus that was never
    indexed ends with "no candidates" although nothing was ever compared. A reference
    record the backend cannot describe is returned to the caller, never dropped.
    """

    def __init__(self, retrieval: ProfileRetrievalService, index: ProfileIndexService) -> None:
        self._retrieval = retrieval
        self._index = index

    def start(
        self,
        target_profile_id: EntityId,
        *,
        idempotency_key: str,
        actor_id: str,
        source_namespaces: tuple[str, ...] = (),
        required_tags: tuple[str, ...] = (),
    ) -> StartedCandidateSearch:
        """Index what is missing, freeze the request and prepare its attempt.

        Called on the thread that owns the project connection: like ``prepare`` this
        writes and never ranks.
        """

        unindexed = tuple(
            entry for entry in self._index.ensure_references() if entry.descriptor is None
        )
        descriptor = self._index.ensure_accepted(target_profile_id)
        request = self._retrieval.create_request(
            target_profile_id,
            descriptor.id,
            descriptor_name=self._index.descriptor_name,
            descriptor_version=self._index.descriptor_version,
            idempotency_key=idempotency_key,
            actor_id=actor_id,
            source_namespaces=source_namespaces,
            required_tags=required_tags,
        )
        return StartedCandidateSearch(self._retrieval.prepare(request.id), unindexed)
