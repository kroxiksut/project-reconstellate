from __future__ import annotations

from typing import cast

import pytest
from matching_fixtures import (
    BACKEND,
    Matching,
    catalogued_library,
    project_connection,
    ranking,
    reference_record,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import ReferenceProfileRecord
from reconstellate_core.profile_descriptors import ProfileFeatureDescriptor
from reconstellate_core.profile_matching import RetrievalAttemptStatus
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.library_sources import ReferenceProfileImportService
from reconstellate_services.profile_descriptor_backend import (
    BoundingBoxOutlineDescriptorBackend,
)
from reconstellate_services.profile_retrieval import (
    CandidateSearchService,
    MeanAbsoluteDescriptorScorer,
    PreparedProfileRetrieval,
    ProfileRetrievalService,
)
from reconstellate_services.reference_corpus import (
    ProfileDescriptorService,
    ProfileIndexService,
    ReferenceCorpusService,
)
from reconstellate_services.repositories import ProfileRetrievalRepository
from reconstellate_storage.repositories import SQLiteCombinedProfileMatchingRepository


class GuardedRepository:
    """Repository stand-in that refuses every storage access while armed."""

    def __init__(self, inner: SQLiteCombinedProfileMatchingRepository) -> None:
        self._inner = inner
        self.armed = False

    def __getattr__(self, name: str) -> object:
        if self.armed:
            raise AssertionError(f"worker touched storage: {name}")
        return getattr(self._inner, name)


class LockedCorpus:
    """Corpus port whose query fails the way a locked database does."""

    def query(self, query) -> tuple[ReferenceProfileRecord, ...]:
        raise RuntimeError("database is locked")


class RevisedBackend(BoundingBoxOutlineDescriptorBackend):
    """The same descriptor method after a definition change: a new version, a new index."""

    descriptor_version = "1.1"


class FailingScorer(MeanAbsoluteDescriptorScorer):
    def score(self, target, reference) -> float:
        raise RuntimeError("descriptor backend unavailable")


def test_retrieval_phases_persist_each_step_and_match_a_plain_run() -> None:
    matching = Matching()
    try:
        plain = matching.retrieval.run(matching.request())
        assert plain.attempt.status is RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES

        prepared = matching.retrieval.prepare(matching.request())

        assert prepared.result is None
        assert prepared.attempt.status is RetrievalAttemptStatus.RUNNING
        stored = matching.repository.get_retrieval_attempt_for_request(prepared.request.id)
        assert stored is not None and stored.status is RetrievalAttemptStatus.RUNNING
        assert prepared.target is not None
        assert prepared.target.id == matching.target_descriptor.id
        # The corpus is listed by display name, not by rank; ranking happens in execute.
        assert [item.record.id for item in prepared.references] == [
            matching.bowl.id,
            matching.vessel.id,
        ]

        candidates = matching.retrieval.execute(prepared)
        result = matching.retrieval.complete(prepared, candidates)

        assert result.attempt.status is RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES
        assert result.attempt.revision == plain.attempt.revision == 3
        assert ranking(result) == ranking(plain)
        assert [item.id for item in candidates] == [item.id for item in result.candidates]
        persisted = matching.repository.get_retrieval_attempt_for_request(prepared.request.id)
        assert persisted == result.attempt
        assert matching.repository.list_retrieval_candidates(result.attempt.id) == result.candidates

        # The corpus scope is applied while loading, so a worker never sees out-of-scope records.
        narrowed = matching.retrieval.prepare(matching.request(source_namespaces=("other-corpus",)))
        assert [item.record.id for item in narrowed.references] == [matching.bowl.id]
    finally:
        matching.close()


def test_late_worker_result_after_cancel_is_discarded_and_the_attempt_stays_cancelled() -> None:
    matching = Matching()
    try:
        prepared = matching.retrieval.prepare(matching.request())

        cancelled = matching.retrieval.cancel(prepared.request.id)
        late_candidates = matching.retrieval.execute(prepared)  # the worker finishes anyway

        assert cancelled.attempt.status is RetrievalAttemptStatus.CANCELLED
        outcome = matching.retrieval.complete(prepared, late_candidates)
        assert outcome.attempt.status is RetrievalAttemptStatus.CANCELLED
        assert outcome.candidates == ()
        assert matching.repository.list_retrieval_candidates(prepared.attempt.id) == ()
        failed_late = matching.retrieval.fail(prepared, RuntimeError("late backend error"))
        assert failed_late.attempt.status is RetrievalAttemptStatus.CANCELLED
        assert failed_late.attempt.revision == cancelled.attempt.revision
        assert matching.retrieval.outcome(prepared.request.id) == outcome
    finally:
        matching.close()


def test_execute_touches_no_storage_so_it_may_run_on_a_worker_thread() -> None:
    matching = Matching()
    try:
        guarded = GuardedRepository(matching.repository)
        retrieval = ProfileRetrievalService(
            cast(ProfileRetrievalRepository, guarded), matching.corpus
        )
        prepared = retrieval.prepare(matching.request())

        guarded.armed = True
        candidates = retrieval.execute(prepared)
        guarded.armed = False

        assert [item.rank for item in candidates] == [1, 2]
        assert {item.reference_profile_id for item in candidates} == {
            matching.vessel.id,
            matching.bowl.id,
        }
    finally:
        matching.close()


def test_prepare_reports_an_ended_attempt_and_a_loading_failure_without_running() -> None:
    matching = Matching()
    try:
        finished = matching.retrieval.run(matching.request())
        prepared = matching.retrieval.prepare(finished.request.id)
        assert prepared.result == finished
        assert prepared.target is None and prepared.references == ()
        with pytest.raises(ValueError, match="does not exist"):
            matching.retrieval.outcome(EntityId("no-such-request"))

        locked = ProfileRetrievalService(
            matching.repository, cast(ReferenceCorpusService, LockedCorpus())
        )
        request = matching.request()
        failed = locked.prepare(request)
        assert failed.result is not None
        assert failed.result.attempt.status is RetrievalAttemptStatus.FAILED
        assert failed.result.attempt.error_code == "RuntimeError"
        assert failed.result.attempt.diagnostics == "database is locked"
        assert failed.target is None
        # A later plain run of the same request does not resurrect the attempt.
        assert matching.retrieval.run(request) == failed.result
    finally:
        matching.close()


def test_worker_failure_is_recorded_on_the_owner_thread_like_a_plain_run() -> None:
    matching = Matching()
    try:
        plain = ProfileRetrievalService(
            matching.repository, matching.corpus, scorer=FailingScorer()
        )
        plain_result = plain.run(matching.request())
        phased = ProfileRetrievalService(
            matching.repository, matching.corpus, scorer=FailingScorer()
        )

        prepared = phased.prepare(matching.request())
        assert prepared.result is None
        assert prepared.attempt.status is RetrievalAttemptStatus.RUNNING
        with pytest.raises(RuntimeError, match="descriptor backend unavailable"):
            phased.execute(prepared)
        failed = phased.fail(prepared, RuntimeError("descriptor backend unavailable"))

        assert failed.attempt.status is RetrievalAttemptStatus.FAILED
        assert failed.attempt.error_code == plain_result.attempt.error_code == "RuntimeError"
        assert failed.attempt.diagnostics == plain_result.attempt.diagnostics
        assert failed.candidates == ()
        assert phased.outcome(prepared.request.id) == failed
    finally:
        matching.close()


def test_a_search_ranks_only_the_index_of_its_own_descriptor_version() -> None:
    matching = Matching()
    try:
        index = ProfileIndexService(matching.library, matching.descriptors, RevisedBackend())
        index.ensure_references()

        def prepared(version: str, key: str) -> PreparedProfileRetrieval:
            descriptor = (
                index.ensure_accepted(matching.target.id)
                if version == "1.1"
                else matching.target_descriptor
            )
            request = matching.retrieval.create_request(
                matching.target.id,
                descriptor.id,
                descriptor_name=BACKEND.descriptor_name,
                descriptor_version=version,
                idempotency_key=key,
                actor_id="researcher",
            )
            return matching.retrieval.prepare(request.id)

        current = prepared("1.0", "version-1-0")
        revised = prepared("1.1", "version-1-1")

        # Two indexes exist per reference now; each request ranks exactly one of them.
        def descriptors_of(attempt: PreparedProfileRetrieval) -> list[ProfileFeatureDescriptor]:
            found = [item.descriptor for item in attempt.references if item.descriptor is not None]
            assert len(found) == len(attempt.references)
            return found

        assert [item.descriptor_version for item in descriptors_of(current)] == ["1.0", "1.0"]
        assert [item.descriptor_version for item in descriptors_of(revised)] == ["1.1", "1.1"]
        assert [item.id for item in descriptors_of(revised)] != [
            item.id for item in descriptors_of(current)
        ]
    finally:
        matching.close()


def test_execute_refuses_an_attempt_that_already_ended() -> None:
    matching = Matching()
    try:
        finished = matching.retrieval.run(matching.request())

        with pytest.raises(ValueError, match="nothing to execute"):
            matching.retrieval.execute(matching.retrieval.prepare(finished.request.id))
    finally:
        matching.close()


def test_a_search_started_through_the_use_case_ranks_a_corpus_never_indexed() -> None:
    connection = project_connection()
    library = catalogued_library(connection)
    repository = SQLiteCombinedProfileMatchingRepository(connection)
    retrieval = ProfileRetrievalService(repository, ReferenceCorpusService(library))
    index = ProfileIndexService(library, ProfileDescriptorService(library), BACKEND)
    (item,) = AcceptedProfileLibraryService(library).query()

    # Nothing indexed the reference records yet; starting the search is what does it.
    started = CandidateSearchService(retrieval, index).start(
        item.metadata.profile_id,
        idempotency_key="use-case-search",
        actor_id="researcher",
        source_namespaces=("test-corpus",),
    )

    assert started.unindexed == ()
    assert started.prepared.result is None
    assert started.prepared.attempt.status is RetrievalAttemptStatus.RUNNING
    assert [entry.record.id for entry in started.prepared.references] == [EntityId("ref-vessel")]
    assert [entry.descriptor is not None for entry in index.ensure_references()] == [True, True]
    assert retrieval.outcome(started.prepared.request.id).request.target_descriptor_id == (
        index.ensure_accepted(item.metadata.profile_id).id
    )


def test_the_use_case_names_every_reference_it_could_not_index() -> None:
    matching = Matching()
    try:
        flat = reference_record(((0.0, 0.0), (10.0, 0.0), (20.0, 0.0)), "ref-line")
        ReferenceProfileImportService(matching.library).import_profile(
            flat.reference,
            display_name="ref-line",
            source_kind=flat.source_kind,
            source_namespace=flat.source_namespace,
            source_record_id="ref-line",
            source_citation=flat.source_citation,
            origin_fingerprint=flat.origin_fingerprint,
            licence_statement=flat.licence_statement,
            importer_id="test",
            importer_version="1",
        )

        started = CandidateSearchService(matching.retrieval, matching.index).start(
            matching.target.id, idempotency_key="use-case-unindexed", actor_id="researcher"
        )

        (unindexed,) = started.unindexed
        assert unindexed.record.display_name == "ref-line"
        assert unindexed.descriptor is None
        assert unindexed.failure == (
            "Profile outline has no two-dimensional extent; it cannot be described"
        )
        # The rest of the corpus is still searched.
        assert [entry.record.id for entry in started.prepared.references] == [
            matching.bowl.id,
            matching.vessel.id,
        ]
    finally:
        matching.close()
