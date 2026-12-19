from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest
from reconstellate_core.combined_profile_workflow import (
    CombinedFitAttempt,
    CombinedFitAttemptStatus,
    CombinedFitRequestSnapshot,
    FrozenPartTransform,
)
from reconstellate_core.combined_profile_workflow_serialization import (
    combined_fit_attempt_from_dict,
    combined_fit_attempt_to_dict,
    combined_fit_request_to_dict,
)
from reconstellate_core.hypothesis_engine import (
    STAGE_ORDER,
    HypothesisCandidateDraft,
    HypothesisResourceBudget,
    HypothesisRunStatus,
    HypothesisScoreComponent,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_descriptors import ContextConstraintMode
from reconstellate_core.profile_fitting import (
    FitAttemptStatus,
    ProfileFitAttempt,
    ProfileFitRequest,
    ProfileInterval,
    ProfileSurfacePolicy,
    RigidTransform2D,
)
from reconstellate_core.profile_fitting_serialization import (
    profile_fit_attempt_from_dict,
    profile_fit_attempt_to_dict,
    profile_fit_request_to_dict,
)
from reconstellate_core.profile_matching import (
    ComponentWeight,
    ProfileRetrievalAttempt,
    ProfileRetrievalRequest,
    ReferenceCorpusScope,
    ReferenceSearchContext,
    RetrievalAttemptStatus,
)
from reconstellate_core.profile_matching_serialization import (
    profile_retrieval_attempt_from_dict,
    profile_retrieval_attempt_to_dict,
    profile_retrieval_request_to_dict,
)
from reconstellate_core.provenance import Parameter, Uncertainty
from reconstellate_domains import archaeology_branch_seeds
from reconstellate_services.attempt_recovery import (
    AttemptRecoveryService,
)
from reconstellate_services.combined_profile_workflow import CombinedProfileWorkflowService
from reconstellate_services.hypothesis_engine import (
    HypothesisEngineService,
    StageCandidate,
)
from reconstellate_services.profile_fitting import ProfileFittingService
from reconstellate_services.profile_retrieval import ProfileRetrievalService
from reconstellate_services.reference_corpus import ReferenceCorpusService
from reconstellate_storage.migrations import apply_migrations
from reconstellate_storage.repositories import (
    SQLiteCombinedProfileMatchingRepository,
    SQLiteHypothesisRunRepository,
    SQLiteProfileFitRepository,
    SQLiteProfileLibraryRepository,
)

NOW = datetime(2026, 10, 5, 7, 0, tzinfo=UTC)
REOPENED_AT = datetime(2026, 10, 6, 9, 30, tzinfo=UTC)


def entity(value: str) -> EntityId:
    return EntityId(value)


def ids(prefix: str):
    counter = iter(range(1000))
    return lambda: entity(f"{prefix}-{next(counter)}")


def connection() -> sqlite3.Connection:
    result = sqlite3.connect(":memory:")
    result.row_factory = sqlite3.Row
    apply_migrations(result)
    return result


def insert_request(connection: sqlite3.Connection, kind: str, payload: dict) -> None:
    """Store a frozen request the way attempt repositories read it, without its graph."""
    connection.execute(
        """
        INSERT INTO profile_matching_entities(
            entity_kind, revision_id, stable_id, parent_id, ordinal, schema_version, payload_json
        ) VALUES (?, ?, ?, NULL, 1, 1, ?)
        """,
        (kind, payload["id"], payload["id"], json.dumps(payload)),
    )
    connection.commit()


def retrieval_request(name: str = "retrieval-request") -> ProfileRetrievalRequest:
    return ProfileRetrievalRequest(
        id=entity(name),
        target_profile_id=entity(f"{name}-target"),
        target_profile_revision_id=entity(f"{name}-target"),
        target_descriptor_id=entity(f"{name}-descriptor"),
        descriptor_name="radial-height-summary",
        descriptor_version="1.0",
        corpus_scope=ReferenceCorpusScope(),
        search_context=ReferenceSearchContext(
            entity(f"{name}-context"),
            (),
            (),
            None,
            None,
            ContextConstraintMode.SOFT,
            (ComponentWeight("geometry", 1.0),),
            NOW,
        ),
        backend_id="mean-absolute-descriptor",
        backend_version="1.0",
        parameters=(Parameter("eligibility_mode", "accepted_only"),),
        idempotency_key=f"{name}-key",
        actor_id="researcher-01",
        created_at=NOW,
    )


def fit_request(name: str = "fit-request") -> ProfileFitRequest:
    return ProfileFitRequest(
        id=entity(name),
        retrieval_candidate_id=entity("fit-candidate"),
        target_profile_id=entity("fit-target"),
        target_profile_revision_id=entity("fit-target"),
        reference_profile_id=entity("fit-reference"),
        reference_profile_revision_id=entity("fit-reference"),
        target_interval=ProfileInterval(0.1, 0.9),
        reference_interval=ProfileInterval(0.2, 0.8),
        initial_transform=RigidTransform2D(0.0, 0.0, 0.0),
        surface_policy=ProfileSurfacePolicy.PROFILE_CURVE,
        backend_id="never-called",
        backend_version="1.0",
        parameters=(),
        idempotency_key=f"{name}-key",
        actor_id="researcher-01",
        created_at=NOW,
    )


def combined_request(name: str = "combined-request") -> CombinedFitRequestSnapshot:
    return CombinedFitRequestSnapshot(
        id=entity(name),
        placement_alternative_id=entity(f"{name}-placement"),
        placement_constraint_snapshot_id=entity(f"{name}-constraint"),
        reference_profile_revision_id=entity("combined-reference"),
        part_transforms=(
            FrozenPartTransform(entity("part-a"), RigidTransform2D(0.0, 0.0, 0.0)),
            FrozenPartTransform(entity("part-b"), RigidTransform2D(0.0, 12.4, 0.01)),
        ),
        gap_ids=(),
        gaps_excluded=True,
        surface_policy="outer_inner_separate",
        backend_id="combined-backend",
        backend_version="1.0",
        parameters=(),
        idempotency_key=f"{name}-key",
        actor_id="researcher-01",
        created_at=NOW,
    )


def fit_attempt(
    status: FitAttemptStatus = FitAttemptStatus.QUEUED,
    revision: int = 1,
    supersedes: EntityId | None = None,
    *,
    name: str = "fit-attempt",
    request: str = "fit-request",
) -> ProfileFitAttempt:
    return ProfileFitAttempt(
        id=entity(name),
        revision_id=entity(f"{name}-r{revision}"),
        revision=revision,
        request_id=entity(request),
        status=status,
        alternative_ids=(),
        started_at=NOW,
        updated_at=NOW,
        correlation_id=f"{name}-correlation",
        supersedes_revision_id=supersedes,
    )


def retrieval_attempt(
    name: str,
    status: RetrievalAttemptStatus = RetrievalAttemptStatus.QUEUED,
    revision: int = 1,
    supersedes: EntityId | None = None,
) -> ProfileRetrievalAttempt:
    return ProfileRetrievalAttempt(
        id=entity(name),
        revision_id=entity(f"{name}-r{revision}"),
        revision=revision,
        request_id=entity(f"{name}-request"),
        status=status,
        candidate_ids=(),
        started_at=NOW,
        updated_at=NOW,
        correlation_id=f"{name}-correlation",
        supersedes_revision_id=supersedes,
    )


def combined_attempt(
    status: CombinedFitAttemptStatus = CombinedFitAttemptStatus.QUEUED,
    revision: int = 1,
    supersedes: EntityId | None = None,
    *,
    name: str = "combined-attempt",
    request: str = "combined-request",
) -> CombinedFitAttempt:
    return CombinedFitAttempt(
        id=entity(name),
        revision_id=entity(f"{name}-r{revision}"),
        revision=revision,
        request_snapshot_id=entity(request),
        status=status,
        progress=(),
        correlation_id=f"{name}-correlation",
        started_at=NOW,
        updated_at=NOW,
        supersedes_revision_id=supersedes,
    )


class NeverBackend:
    backend_id = "never-called"
    backend_version = "1.0"

    def fit(self, request, target, reference):
        raise AssertionError("An interrupted fit attempt must not run by itself")


def draft(name: str, score: float) -> HypothesisCandidateDraft:
    return HypothesisCandidateDraft(
        entity(f"payload-{name}"),
        "baseline-stage-provider",
        "1.0",
        (Parameter("candidate", name),),
        (HypothesisScoreComponent("geometry", score, 1.0, 0.02),),
        score,
        Uncertainty(confidence=score, standard_deviation=0.02),
        10,
    )


class DyingProvider:
    """Baseline provider that dies inside the third stage like a closed application."""

    provider_id = "dying-provider"
    provider_version = "1.0"

    def generate(self, stage, parents, seeds, maximum_new_candidates):
        if stage is STAGE_ORDER[2]:
            raise KeyboardInterrupt()
        if not parents:
            return tuple(
                StageCandidate(seed.branch_key, (), draft(f"{stage.value}-{seed.branch_key}", 0.8))
                for seed in seeds[:maximum_new_candidates]
            )
        return tuple(
            StageCandidate(
                parent.branch_key,
                (parent.id,),
                draft(f"{stage.value}-{parent.branch_key}", parent.aggregate_score),
            )
            for parent in parents[:maximum_new_candidates]
        )


def abandoned_project(
    connection: sqlite3.Connection,
) -> tuple[AttemptRecoveryService, CombinedFitAttempt]:
    """Rebuild what an application leaves behind when it closes during five operations."""
    fit_repository = SQLiteProfileFitRepository(connection)
    combined_repository = SQLiteCombinedProfileMatchingRepository(connection)
    for name in ("running-retrieval", "queued-retrieval"):
        insert_request(
            connection,
            "retrieval_request",
            profile_retrieval_request_to_dict(retrieval_request(f"{name}-request")),
        )
    insert_request(connection, "fit_request", profile_fit_request_to_dict(fit_request()))
    insert_request(
        connection, "fit_request", profile_fit_request_to_dict(fit_request("queued-fit-request"))
    )
    insert_request(
        connection, "combined_fit_request", combined_fit_request_to_dict(combined_request())
    )
    insert_request(
        connection,
        "combined_fit_request",
        combined_fit_request_to_dict(combined_request("finished-request")),
    )
    queued = retrieval_attempt("running-retrieval")
    fit_repository.append_retrieval_attempt(queued, None)
    fit_repository.append_retrieval_attempt(
        retrieval_attempt(
            "running-retrieval",
            RetrievalAttemptStatus.RUNNING,
            revision=2,
            supersedes=queued.revision_id,
        ),
        queued.revision_id,
    )
    fit_repository.append_retrieval_attempt(retrieval_attempt("queued-retrieval"), None)
    fit_repository.append_fit_attempt(
        fit_attempt(name="queued-fit-attempt", request="queued-fit-request"), None
    )
    fit_repository.append_fit_attempt(fit_attempt(), None)
    fit_repository.append_fit_attempt(
        fit_attempt(FitAttemptStatus.RUNNING, revision=2, supersedes=fit_attempt().revision_id),
        fit_attempt().revision_id,
    )
    insert_request(
        connection,
        "combined_fit_request",
        combined_fit_request_to_dict(combined_request("queued-combined-request")),
    )
    combined_repository.append_combined_fit_attempt(
        combined_attempt(name="queued-combined-attempt", request="queued-combined-request"),
        None,
    )
    combined_repository.append_combined_fit_attempt(combined_attempt(), None)
    combined_repository.append_combined_fit_attempt(
        combined_attempt(
            CombinedFitAttemptStatus.RUNNING, revision=2, supersedes=combined_attempt().revision_id
        ),
        combined_attempt().revision_id,
    )
    finished_queued = combined_attempt(name="finished-attempt", request="finished-request")
    combined_repository.append_combined_fit_attempt(finished_queued, None)
    finished_running = combined_attempt(
        CombinedFitAttemptStatus.RUNNING,
        revision=2,
        supersedes=finished_queued.revision_id,
        name="finished-attempt",
        request="finished-request",
    )
    combined_repository.append_combined_fit_attempt(finished_running, finished_queued.revision_id)
    finished = replace(
        combined_attempt(
            revision=3,
            supersedes=finished_running.revision_id,
            name="finished-attempt",
            request="finished-request",
        ),
        status=CombinedFitAttemptStatus.COMPLETED,
        result_id=entity("finished-result"),
    )
    combined_repository.append_combined_fit_attempt(finished, finished_running.revision_id)
    runs = SQLiteHypothesisRunRepository(connection)
    with pytest.raises(KeyboardInterrupt):
        HypothesisEngineService(
            clock=lambda: NOW, monotonic=lambda: 0.0, id_factory=ids("sweep")
        ).run(
            DyingProvider(),
            (),
            archaeology_branch_seeds(),
            HypothesisResourceBudget(100, 4, 60.0, 1_000_000),
            (Parameter("mode", "recovery"),),
            checkpoint_sink=runs.save_run,
        )
    recovery = AttemptRecoveryService(
        fitting=ProfileFittingService(
            fit_repository, NeverBackend(), clock=lambda: NOW, id_factory=ids("fit")
        ),
        retrieval=ProfileRetrievalService(
            fit_repository,
            ReferenceCorpusService(SQLiteProfileLibraryRepository(connection)),
            clock=lambda: NOW,
            id_factory=ids("retrieval"),
        ),
        combined=CombinedProfileWorkflowService(
            combined_repository, clock=lambda: NOW, id_factory=ids("combined")
        ),
        runs=runs,
        clock=lambda: REOPENED_AT,
    )
    return recovery, finished


def test_interrupted_is_a_terminal_state_without_result_for_every_attempt_kind() -> None:
    interrupted = (
        FitAttemptStatus.INTERRUPTED,
        RetrievalAttemptStatus.INTERRUPTED,
        CombinedFitAttemptStatus.INTERRUPTED,
    )
    open_states = (
        FitAttemptStatus.QUEUED,
        FitAttemptStatus.RUNNING,
        RetrievalAttemptStatus.QUEUED,
        RetrievalAttemptStatus.RUNNING,
        CombinedFitAttemptStatus.QUEUED,
        CombinedFitAttemptStatus.RUNNING,
    )
    assert all(status.terminal and status.value == "interrupted" for status in interrupted)
    assert not any(status.terminal for status in open_states)

    closed_fit = fit_attempt(FitAttemptStatus.INTERRUPTED)
    closed_retrieval = retrieval_attempt("closed", RetrievalAttemptStatus.INTERRUPTED)
    closed_combined = combined_attempt(CombinedFitAttemptStatus.INTERRUPTED)
    assert profile_fit_attempt_from_dict(profile_fit_attempt_to_dict(closed_fit)) == closed_fit
    assert (
        profile_retrieval_attempt_from_dict(profile_retrieval_attempt_to_dict(closed_retrieval))
        == closed_retrieval
    )
    assert combined_fit_attempt_from_dict(combined_fit_attempt_to_dict(closed_combined)) == (
        closed_combined
    )
    for borrowed in ({"error_code": "AppClosed"}, {"diagnostics": "closed"}):
        with pytest.raises(ValueError, match="failed"):
            replace(closed_fit, status=FitAttemptStatus.INTERRUPTED, **borrowed)
        with pytest.raises(ValueError, match="failed"):
            replace(closed_retrieval, **borrowed)
        with pytest.raises(ValueError, match="failed"):
            replace(closed_combined, **borrowed)
    with pytest.raises(ValueError, match="completed"):
        replace(closed_combined, result_id=entity("result"))
    with pytest.raises(ValueError, match="completed"):
        replace(closed_fit, status=FitAttemptStatus.INTERRUPTED, alternative_ids=(entity("a"),))


def test_reopened_project_never_shows_a_phantom_running_attempt() -> None:
    connection_ = connection()
    try:
        recovery, finished = abandoned_project(connection_)
        fit_repository = SQLiteProfileFitRepository(connection_)
        combined_repository = SQLiteCombinedProfileMatchingRepository(connection_)
        runs = SQLiteHypothesisRunRepository(connection_)

        report = recovery.interrupt_abandoned()

        assert report.interrupted_at == REOPENED_AT
        assert report.interrupted_count == 7
        assert tuple(item.id for item in report.retrieval_attempts) == (
            entity("queued-retrieval"),
            entity("running-retrieval"),
        )
        assert tuple(item.id for item in report.fit_attempts) == (
            entity("fit-attempt"),
            entity("queued-fit-attempt"),
        )
        assert tuple(item.id for item in report.combined_fit_attempts) == (
            entity("combined-attempt"),
            entity("queued-combined-attempt"),
        )
        assert tuple(item.status for item in report.hypothesis_runs) == (
            HypothesisRunStatus.INTERRUPTED,
        )

        for attempt, expected in (
            (report.fit_attempts[0], fit_attempt()),
            (report.retrieval_attempts[1], retrieval_attempt("running-retrieval")),
            (report.combined_fit_attempts[0], combined_attempt()),
        ):
            assert attempt.status.terminal
            assert attempt.updated_at == REOPENED_AT
            assert attempt.started_at == expected.started_at
            assert attempt.correlation_id == expected.correlation_id
            assert attempt.error_code is None and attempt.diagnostics is None
        assert report.fit_attempts[0].revision == 3
        assert report.fit_attempts[0].supersedes_revision_id == entity("fit-attempt-r2")
        assert report.retrieval_attempts[0].revision == 2
        assert report.fit_attempts[1].revision == 2
        assert report.fit_attempts[1].updated_at == REOPENED_AT
        assert report.combined_fit_attempts[1].revision == 2
        assert report.combined_fit_attempts[1].updated_at == REOPENED_AT
        assert report.combined_fit_attempts[0].result_id is None

        assert (
            fit_repository.get_fit_attempt_for_request(fit_request().id) == report.fit_attempts[0]
        )
        assert (
            fit_repository.get_retrieval_attempt_for_request(entity("running-retrieval-request"))
            == report.retrieval_attempts[1]
        )
        assert (
            combined_repository.get_combined_fit_attempt(entity("combined-attempt"))
            == report.combined_fit_attempts[0]
        )
        assert combined_repository.get_combined_fit_attempt(entity("finished-attempt")) == finished
        (interrupted_run,) = report.hypothesis_runs
        assert interrupted_run.completed_at == REOPENED_AT
        assert interrupted_run.diagnostics == ("interrupted_before:section_families",)
        assert interrupted_run.checkpoint.completed_stage_count == 2
        assert runs.get_run(interrupted_run.id) == interrupted_run
        assert runs.list_unfinished_runs() == ()

        assert all(item.status.terminal for item in fit_repository.list_fit_attempts())
        assert all(item.status.terminal for item in fit_repository.list_retrieval_attempts())
        assert all(
            item.status.terminal for item in combined_repository.list_combined_fit_attempts()
        )
        assert len(fit_repository.list_retrieval_attempts()) == 2
        assert len(combined_repository.list_combined_fit_attempts()) == 3

        # A closed attempt cannot be revived, and a second pass finds nothing to close.
        closed = report.fit_attempts[0]
        with pytest.raises(ValueError, match="terminal"):
            fit_repository.append_fit_attempt(
                replace(
                    closed,
                    revision_id=entity("fit-attempt-r4"),
                    revision=4,
                    supersedes_revision_id=closed.revision_id,
                    status=FitAttemptStatus.RUNNING,
                ),
                closed.revision_id,
            )
        again = recovery.interrupt_abandoned()
        assert again.interrupted_count == 0
        assert again.hypothesis_runs == ()
    finally:
        connection_.close()


def test_interrupted_attempt_does_not_resume_by_itself_and_starts_a_new_attempt_on_retry() -> None:
    connection_ = connection()
    try:
        recovery, _ = abandoned_project(connection_)
        recovery.interrupt_abandoned()
        fit_repository = SQLiteProfileFitRepository(connection_)
        combined_repository = SQLiteCombinedProfileMatchingRepository(connection_)

        replay = recovery.fitting.run(fit_request().id)
        assert replay.attempt.status is FitAttemptStatus.INTERRUPTED
        assert replay.alternatives == ()
        replayed_retrieval = recovery.retrieval.run(entity("running-retrieval-request"))
        assert replayed_retrieval.attempt.status is RetrievalAttemptStatus.INTERRUPTED
        assert replayed_retrieval.candidates == ()
        assert recovery.combined.interrupt_attempt(entity("finished-attempt")).status is (
            CombinedFitAttemptStatus.COMPLETED
        )

        # This fixture stores no frozen geometry, so the new attempt can only fail there.
        retried = recovery.fitting.retry(fit_request().id)
        assert retried.attempt.id != replay.attempt.id
        assert retried.attempt.status is FitAttemptStatus.FAILED
        assert retried.attempt.error_code == "ValueError"
        assert fit_repository.get_fit_attempt_for_request(fit_request().id) == retried.attempt
        restarted = recovery.combined.start_attempt(combined_request().id)
        assert restarted.id != entity("combined-attempt")
        assert restarted.status is CombinedFitAttemptStatus.QUEUED
        closed_combined = combined_repository.get_combined_fit_attempt(entity("combined-attempt"))
        assert closed_combined is not None
        assert closed_combined.status is CombinedFitAttemptStatus.INTERRUPTED
    finally:
        connection_.close()


def test_interrupt_records_the_time_it_was_assigned_not_the_time_it_was_requested() -> None:
    connection_ = connection()
    try:
        recovery, _ = abandoned_project(connection_)
        later = REOPENED_AT + timedelta(days=3)

        report = recovery.interrupt_abandoned(interrupted_at=later)

        assert report.interrupted_at == later
        assert all(item.updated_at == later for item in report.retrieval_attempts)
        assert all(item.completed_at == later for item in report.hypothesis_runs)
    finally:
        connection_.close()


def test_record_that_cannot_be_closed_is_reported_and_the_others_are_still_closed() -> None:
    class LockedFitting:
        def interrupt_abandoned(self, interrupted_at: datetime) -> tuple[ProfileFitAttempt, ...]:
            raise sqlite3.OperationalError("database is locked")

    connection_ = connection()
    try:
        recovery, _ = abandoned_project(connection_)
        connection_.execute("DELETE FROM hypothesis_run_nodes WHERE ordinal = 1")
        connection_.commit()
        fit_repository = SQLiteProfileFitRepository(connection_)

        report = AttemptRecoveryService(
            fitting=cast(ProfileFittingService, LockedFitting()),
            retrieval=recovery.retrieval,
            combined=recovery.combined,
            runs=SQLiteHypothesisRunRepository(connection_),
            clock=lambda: REOPENED_AT,
        ).interrupt_abandoned()

        assert report.interrupted_count == 4
        assert report.fit_attempts == () and report.hypothesis_runs == ()
        assert [(item.kind, item.error_type) for item in report.failures] == [
            ("fit", "OperationalError"),
            ("hypothesis_run", "ValueError"),
        ]
        assert report.failures[0].message == "database is locked"
        assert "missing nodes" in report.failures[1].message
        assert [item.status for item in fit_repository.list_fit_attempts()] == [
            FitAttemptStatus.RUNNING,
            FitAttemptStatus.QUEUED,
        ]

        # The next open finishes what this one could not; closed attempts stay closed.
        retried = recovery.interrupt_abandoned()
        assert [item.status for item in retried.fit_attempts] == [FitAttemptStatus.INTERRUPTED] * 2
        assert retried.interrupted_count == 2
        assert [item.kind for item in retried.failures] == ["hypothesis_run"]
    finally:
        connection_.close()
