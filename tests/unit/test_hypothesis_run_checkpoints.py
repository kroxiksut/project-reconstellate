from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from reconstellate_core.hypothesis_engine import (
    STAGE_ORDER,
    HypothesisCandidateDraft,
    HypothesisResourceBudget,
    HypothesisRunStatus,
    HypothesisScoreComponent,
    HypothesisSearchRun,
    HypothesisStage,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Uncertainty
from reconstellate_domains import archaeology_branch_seeds
from reconstellate_services.hypothesis_engine import (
    HypothesisEngineService,
    StageCandidate,
)

NOW = datetime(2026, 10, 5, 7, 0, tzinfo=UTC)
CLOSED_AT = NOW + timedelta(minutes=12)
PARAMETERS = (Parameter("mode", "checkpoints"),)


def entity(value: str) -> EntityId:
    return EntityId(value)


def ids(prefix: str):
    values = iter(entity(f"{prefix}-{index}") for index in range(1000))
    return lambda: next(values)


def budget(**changes) -> HypothesisResourceBudget:
    values = {
        "maximum_candidates": 100,
        "maximum_active_per_stage": 4,
        "maximum_seconds": 60.0,
        "maximum_memory_bytes": 1_000_000,
    }
    values.update(changes)
    return HypothesisResourceBudget(**values)


def draft(name: str, score: float) -> HypothesisCandidateDraft:
    return HypothesisCandidateDraft(
        entity(f"payload-{name}"),
        "baseline-stage-provider",
        "1.0",
        (Parameter("candidate", name),),
        (
            HypothesisScoreComponent("geometry", score, 0.8, 0.02),
            HypothesisScoreComponent("support", score, 0.2, 0.02),
        ),
        score,
        Uncertainty(confidence=score, standard_deviation=0.02),
        10,
    )


class StageRecordingProvider:
    """Baseline provider that records requested stages and can die inside one."""

    provider_id = "stage-recording"
    provider_version = "1.0"

    def __init__(
        self,
        *,
        crash_at: HypothesisStage | None = None,
        error: BaseException = RuntimeError("backend down"),
    ) -> None:
        self.stages: list[HypothesisStage] = []
        self._crash_at = crash_at
        self._error = error

    def generate(self, stage, parents, seeds, maximum_new_candidates):
        self.stages.append(stage)
        if stage is self._crash_at:
            raise self._error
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


def service(prefix: str, monotonic=None) -> HypothesisEngineService:
    return HypothesisEngineService(
        clock=lambda: NOW, monotonic=monotonic or (lambda: 0.0), id_factory=ids(prefix)
    )


def test_checkpoint_reaches_the_application_after_every_completed_stage() -> None:
    saved: list[HypothesisSearchRun] = []

    result = service("k").run(
        StageRecordingProvider(),
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        checkpoint_sink=saved.append,
    )

    assert result.status is HypothesisRunStatus.COMPLETED
    assert len(saved) == len(STAGE_ORDER) + 1
    for index, checkpoint in enumerate(saved):
        assert checkpoint.status is HypothesisRunStatus.IN_PROGRESS
        assert checkpoint.status.terminal is False
        assert checkpoint.id == result.id
        assert checkpoint.completed_at is None
        assert checkpoint.checkpoint.completed_stage_count == index
        assert checkpoint.checkpoint.candidate_count == len(checkpoint.graph.nodes)
        assert checkpoint.graph.nodes == result.graph.nodes[: len(checkpoint.graph.nodes)]
        assert {node.stage for node in checkpoint.graph.nodes} == set(STAGE_ORDER[:index])
        assert checkpoint.graph.ranks == ()
    assert saved[0].graph.nodes == ()
    assert saved[-1].graph.nodes == result.graph.nodes
    assert result.graph.ranks


def test_interrupted_checkpoint_continues_from_the_saved_stage_after_the_application_closed() -> (
    None
):
    saved: list[HypothesisSearchRun] = []
    provider = StageRecordingProvider(crash_at=STAGE_ORDER[2], error=KeyboardInterrupt())

    with pytest.raises(KeyboardInterrupt):
        service("i").run(
            provider,
            (),
            archaeology_branch_seeds(),
            budget(),
            PARAMETERS,
            checkpoint_sink=saved.append,
        )

    assert [item.checkpoint.completed_stage_count for item in saved] == [0, 1, 2]
    interrupted = saved[-1].interrupt(CLOSED_AT)
    assert interrupted.status is HypothesisRunStatus.INTERRUPTED
    assert interrupted.status.terminal
    assert interrupted.completed_at == CLOSED_AT
    assert interrupted.diagnostics == ("interrupted_before:section_families",)

    retry = StageRecordingProvider()
    saved.clear()
    resumed = service("i-continuation").run(
        retry,
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        resume_from=interrupted,
        checkpoint_sink=saved.append,
    )

    assert resumed.status is HypothesisRunStatus.COMPLETED
    assert resumed.resumed_from_run_id == interrupted.id
    assert resumed.resumed_from_run_id != resumed.id
    assert resumed.graph.nodes[: len(interrupted.graph.nodes)] == interrupted.graph.nodes
    assert tuple(retry.stages) == STAGE_ORDER[2:]
    assert [item.checkpoint.completed_stage_count for item in saved] == [2, 3, 4, 5, 6]
    assert {item.id for item in saved} == {resumed.id}
    assert interrupted.diagnostics == ("interrupted_before:section_families",)
    assert interrupted.status is HypothesisRunStatus.INTERRUPTED


def test_time_budget_exhaustion_keeps_the_last_stage_and_continues_with_a_fresh_allowance() -> None:
    saved: list[HypothesisSearchRun] = []
    ticks = iter([0.0, 0.0, 0.0, 3600.0])

    first = service("t", monotonic=lambda: next(ticks, 3600.0)).run(
        StageRecordingProvider(),
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        checkpoint_sink=saved.append,
    )

    assert first.status is HypothesisRunStatus.BUDGET_EXHAUSTED
    assert first.diagnostics == ("time_budget_exhausted",)
    assert first.checkpoint.completed_stage_count == 2
    assert [item.checkpoint.completed_stage_count for item in saved] == [0, 1, 2]

    retry = StageRecordingProvider()
    saved.clear()
    resumed = service("t-continuation").run(
        retry,
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        resume_from=first,
        checkpoint_sink=saved.append,
    )

    assert resumed.status is HypothesisRunStatus.COMPLETED
    assert resumed.resumed_from_run_id == first.id
    assert tuple(retry.stages) == STAGE_ORDER[2:]
    assert [item.checkpoint.completed_stage_count for item in saved] == [2, 3, 4, 5, 6]


def test_candidate_budget_exhaustion_ends_the_continuation_without_running_a_stage() -> None:
    saved: list[HypothesisSearchRun] = []

    first = service("b").run(
        StageRecordingProvider(),
        (),
        archaeology_branch_seeds(),
        budget(maximum_candidates=4),
        PARAMETERS,
        checkpoint_sink=saved.append,
    )

    assert first.status is HypothesisRunStatus.BUDGET_EXHAUSTED
    assert first.diagnostics == ("candidate_budget_exhausted",)
    assert first.checkpoint.completed_stage_count == 1
    assert [item.checkpoint.completed_stage_count for item in saved] == [0, 1]

    retry = StageRecordingProvider()
    saved.clear()
    again = service("b-continuation").run(
        retry,
        (),
        archaeology_branch_seeds(),
        budget(maximum_candidates=4),
        PARAMETERS,
        resume_from=first,
        checkpoint_sink=saved.append,
    )

    assert again.status is HypothesisRunStatus.BUDGET_EXHAUSTED
    assert again.diagnostics == ("candidate_budget_exhausted",)
    assert again.resumed_from_run_id == first.id
    assert again.checkpoint.candidate_count == 4
    assert tuple(retry.stages) == ()
    assert [item.checkpoint.completed_stage_count for item in saved] == [1]
    assert all(item.id == again.id for item in saved)


def test_failed_stage_continues_from_its_checkpoint_and_keeps_the_failure_diagnostic() -> None:
    saved: list[HypothesisSearchRun] = []
    broken = StageRecordingProvider(crash_at=STAGE_ORDER[3], error=RuntimeError("backend down"))

    failed = service("f").run(
        broken,
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        checkpoint_sink=saved.append,
    )

    assert failed.status is HypothesisRunStatus.FAILED
    assert failed.diagnostics == ("provider_failure:profile_approximations:RuntimeError",)
    assert failed.checkpoint.completed_stage_count == 3
    assert [item.checkpoint.completed_stage_count for item in saved] == [0, 1, 2, 3]

    retry = StageRecordingProvider()
    resumed = service("f-continuation").run(
        retry,
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        resume_from=failed,
    )

    assert resumed.status is HypothesisRunStatus.COMPLETED
    assert resumed.resumed_from_run_id == failed.id
    assert tuple(retry.stages) == STAGE_ORDER[3:]
    assert failed.diagnostics == ("provider_failure:profile_approximations:RuntimeError",)


def test_no_checkpoint_is_offered_when_the_memory_budget_ends_the_run() -> None:
    saved: list[HypothesisSearchRun] = []

    result = service("e").run(
        StageRecordingProvider(),
        (),
        archaeology_branch_seeds(),
        budget(maximum_memory_bytes=30),
        PARAMETERS,
        checkpoint_sink=saved.append,
    )

    assert result.status is HypothesisRunStatus.BUDGET_EXHAUSTED
    assert result.diagnostics == ("memory_budget_exhausted",)
    assert result.checkpoint.completed_stage_count == 1
    assert [item.checkpoint.completed_stage_count for item in saved] == [0]


def test_unwritable_checkpoint_stops_the_run_at_the_last_saved_stage() -> None:
    saved: list[HypothesisSearchRun] = []

    def sink(checkpoint: HypothesisSearchRun) -> None:
        if len(saved) == 3:
            raise OSError("disk full")
        saved.append(checkpoint)

    provider = StageRecordingProvider()

    result = service("d").run(
        provider,
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        checkpoint_sink=sink,
    )

    assert result.status is HypothesisRunStatus.FAILED
    assert result.diagnostics == ("checkpoint_failure:section_families:OSError",)
    assert [item.checkpoint.completed_stage_count for item in saved] == [0, 1, 2]
    assert result.checkpoint.completed_stage_count == 3
    assert tuple(provider.stages) == STAGE_ORDER[:3]


def test_unwritable_registration_runs_no_stage() -> None:
    def sink(checkpoint: HypothesisSearchRun) -> None:
        raise OSError("disk full")

    provider = StageRecordingProvider()

    result = service("r").run(
        provider,
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        checkpoint_sink=sink,
    )

    assert result.status is HypothesisRunStatus.FAILED
    assert result.diagnostics == ("checkpoint_failure:run_start:OSError",)
    assert result.checkpoint.completed_stage_count == 0
    assert result.graph.nodes == ()
    assert tuple(provider.stages) == ()


def test_checkpoint_counts_the_nodes_and_the_snapshot_of_its_graph() -> None:
    saved: list[HypothesisSearchRun] = []
    result = service("g").run(
        StageRecordingProvider(),
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        checkpoint_sink=saved.append,
    )

    with pytest.raises(ValueError, match="count the nodes"):
        replace(result, checkpoint=replace(result.checkpoint, candidate_count=99))
    with pytest.raises(ValueError, match="snapshot of its graph"):
        replace(
            result,
            checkpoint=replace(result.checkpoint, parameter_snapshot_hash="0" * 64),
        )


def test_run_states_distinguish_running_from_finished() -> None:
    assert HypothesisRunStatus.IN_PROGRESS.terminal is False
    assert all(
        status.terminal
        for status in HypothesisRunStatus
        if status is not HypothesisRunStatus.IN_PROGRESS
    )
    saved: list[HypothesisSearchRun] = []
    result = service("s").run(
        StageRecordingProvider(),
        (),
        archaeology_branch_seeds(),
        budget(),
        PARAMETERS,
        checkpoint_sink=saved.append,
    )
    running = saved[0]

    with pytest.raises(ValueError, match="completion time"):
        replace(result, completed_at=None)
    with pytest.raises(ValueError, match="in-progress"):
        replace(running, completed_at=NOW)
    with pytest.raises(ValueError, match="in-progress"):
        result.interrupt(CLOSED_AT)
    with pytest.raises(ValueError, match="before it starts"):
        running.interrupt(NOW - timedelta(seconds=1))
    with pytest.raises(ValueError, match="timezone-aware"):
        running.interrupt(datetime(2026, 10, 5, 7, 12))
