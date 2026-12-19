from __future__ import annotations

from datetime import UTC, datetime

import pytest
from reconstellate_core.combined_profile_workflow import (
    CombinedFitAttempt,
    CombinedFitAttemptStatus,
)
from reconstellate_core.hypothesis_engine import (
    HypothesisCandidateDraft,
    HypothesisResourceBudget,
    HypothesisScoreComponent,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import FitAttemptStatus, ProfileFitAttempt
from reconstellate_core.profile_matching import (
    ProfileRetrievalAttempt,
    RetrievalAttemptStatus,
)
from reconstellate_core.provenance import Parameter, Uncertainty
from reconstellate_services.attempt_recovery import RecoveryFailure, RecoveryReport
from reconstellate_services.hypothesis_engine import (
    HypothesisEngineService,
    StageCandidate,
)
from reconstellate_services.operation_lifecycle import (
    ActiveOperation,
    OperationClosePolicy,
    OperationLoss,
    OperationRecovery,
    OperationState,
    OperationStopRule,
    ProjectCloseChoice,
    plan_project_close,
    project_recovery,
)

NOW = datetime(2026, 10, 5, 7, 0, tzinfo=UTC)
REOPENED_AT = datetime(2026, 10, 6, 9, 30, tzinfo=UTC)
POLICIES = {
    "source_registration": OperationClosePolicy(
        "source_registration",
        OperationStopRule.END_WITHOUT_RESULT,
        OperationLoss.WHOLE_ATTEMPT,
    ),
    "page_render": OperationClosePolicy(
        "page_render", OperationStopRule.END_WITHOUT_RESULT, OperationLoss.NOTHING
    ),
    "orientation_sweep": OperationClosePolicy(
        "orientation_sweep", OperationStopRule.STOP_AT_BOUNDARY, OperationLoss.STAGE_IN_PROGRESS
    ),
}


def entity(value: str) -> EntityId:
    return EntityId(value)


def test_close_plan_names_what_each_active_operation_loses() -> None:
    queued = ActiveOperation(
        "SWP-queued", "orientation_sweep", "FRG-0014-R5", OperationState.QUEUED
    )
    inspecting = ActiveOperation(
        "source-registration", "source_registration", "scan-041.tif", OperationState.RUNNING
    )
    sweeping = ActiveOperation(
        "SWP-0004", "orientation_sweep", "FRG-0014-R5", OperationState.RUNNING, "section_families"
    )

    plan = plan_project_close((queued, inspecting, sweeping), POLICIES)

    assert [view.loss for view in plan.operations] == [
        OperationLoss.NOTHING,
        OperationLoss.WHOLE_ATTEMPT,
        OperationLoss.STAGE_IN_PROGRESS,
    ]
    assert [view.stop_rule for view in plan.operations] == [
        OperationStopRule.STOP_AT_BOUNDARY,
        OperationStopRule.END_WITHOUT_RESULT,
        OperationStopRule.STOP_AT_BOUNDARY,
    ]
    assert plan.operations[2].operation.stage == "section_families"
    assert plan.lost_if_closed_now == plan.operations[1:]
    # A queued job has nothing to lose, so it offers no boundary to wait for.
    assert not plan_project_close((queued,), POLICIES).can_stop_at_boundaries
    assert plan.can_stop_at_boundaries
    assert not plan_project_close((inspecting,), POLICIES).can_stop_at_boundaries
    assert plan_project_close((), POLICIES).operations == ()

    # A kind without a registered rule is a programming error, never a silent default.
    with pytest.raises(ValueError, match="merged_mesh_export"):
        plan_project_close(
            (
                ActiveOperation(
                    "EXP-A-0003", "merged_mesh_export", "ASM-0012-R3", OperationState.RUNNING
                ),
            ),
            POLICIES,
        )
    # A queued job has not reached any stage.
    with pytest.raises(ValueError, match="queued"):
        ActiveOperation(
            "SWP-queued", "orientation_sweep", "FRG-0014-R5", OperationState.QUEUED, "axis"
        )
    # A job the guard could not name would be listed as a blank row, so it is refused.
    with pytest.raises(ValueError, match="non-empty and trimmed"):
        ActiveOperation(" ", "source_registration", "scan-041.tif", OperationState.RUNNING)
    with pytest.raises(ValueError, match="non-empty and trimmed"):
        ActiveOperation("source-registration", "source_registration", " ", OperationState.RUNNING)
    with pytest.raises(ValueError, match="non-empty and trimmed"):
        ActiveOperation(
            "source-registration", "source_registration", "scan-041.tif", OperationState.RUNNING, ""
        )
    with pytest.raises(ValueError, match="non-empty and trimmed"):
        OperationClosePolicy(" ", OperationStopRule.END_WITHOUT_RESULT, OperationLoss.NOTHING)
    # A job that only rebuilds a view loses nothing, so it gives nothing to decide.
    rendering = ActiveOperation(
        "source-page-render", "page_render", "page-7", OperationState.RUNNING
    )
    view_only = plan_project_close((rendering, inspecting), POLICIES)
    assert [view.loss for view in view_only.operations] == [
        OperationLoss.NOTHING,
        OperationLoss.WHOLE_ATTEMPT,
    ]
    assert view_only.lost_if_closed_now == view_only.operations[1:]
    with pytest.raises(ValueError, match="cannot lose"):
        OperationClosePolicy("sweep", OperationStopRule.STOP_AT_BOUNDARY, OperationLoss.NOTHING)
    with pytest.raises(ValueError, match="cannot lose"):
        OperationClosePolicy(
            "sweep", OperationStopRule.END_WITHOUT_RESULT, OperationLoss.STAGE_IN_PROGRESS
        )
    # A job that stops at boundaries must say which boundary it has reached.
    with pytest.raises(ValueError, match="stage"):
        plan_project_close(
            (
                ActiveOperation(
                    "SWP-0004", "orientation_sweep", "FRG-0014-R5", OperationState.RUNNING
                ),
            ),
            POLICIES,
        )


def test_reopen_projection_tells_what_survived_and_which_recovery_is_allowed() -> None:
    checkpointed = _interrupted_run(prefix="checkpointed", completed_stages=2)
    untouched = _interrupted_run(prefix="untouched", completed_stages=0)
    fit = ProfileFitAttempt(
        id=entity("FIT-A-0222"),
        revision_id=entity("FIT-A-0222-r3"),
        revision=3,
        request_id=entity("FIT-REQ-0222"),
        status=FitAttemptStatus.INTERRUPTED,
        alternative_ids=(),
        started_at=NOW,
        updated_at=REOPENED_AT,
        correlation_id="FIT-A-0222-correlation",
        supersedes_revision_id=entity("FIT-A-0222-r2"),
    )
    retrieval = ProfileRetrievalAttempt(
        id=entity("RET-A-0031"),
        revision_id=entity("RET-A-0031-r2"),
        revision=2,
        request_id=entity("RET-REQ-0031"),
        status=RetrievalAttemptStatus.INTERRUPTED,
        candidate_ids=(),
        started_at=NOW,
        updated_at=REOPENED_AT,
        correlation_id="RET-A-0031-correlation",
        supersedes_revision_id=entity("RET-A-0031-r1"),
    )
    combined = CombinedFitAttempt(
        id=entity("CMB-A-0017"),
        revision_id=entity("CMB-A-0017-r3"),
        revision=3,
        request_snapshot_id=entity("CMB-REQ-0017"),
        status=CombinedFitAttemptStatus.INTERRUPTED,
        progress=(),
        correlation_id="CMB-A-0017-correlation",
        started_at=NOW,
        updated_at=REOPENED_AT,
        supersedes_revision_id=entity("CMB-A-0017-r2"),
    )
    report = RecoveryReport(
        REOPENED_AT,
        fit_attempts=(fit,),
        retrieval_attempts=(retrieval,),
        combined_fit_attempts=(combined,),
        hypothesis_runs=(checkpointed, untouched),
        failures=(RecoveryFailure("combined_fit", "OperationalError", "database is locked"),),
    )

    projection = project_recovery(report)

    assert projection.interrupted_at == REOPENED_AT
    assert [
        (item.kind, item.recovery, item.completed_stage_count, item.lost_stage, item.owner_id)
        for item in projection.interrupted
    ] == [
        ("profile_fit", OperationRecovery.RETRY_FROM_SCRATCH, None, None, "FIT-REQ-0222"),
        ("profile_retrieval", OperationRecovery.RETRY_FROM_SCRATCH, None, None, "RET-REQ-0031"),
        ("combined_fit", OperationRecovery.RETRY_FROM_SCRATCH, None, None, "CMB-REQ-0017"),
        (
            "hypothesis_run",
            OperationRecovery.CONTINUE_FROM_CHECKPOINT,
            2,
            "section_families",
            None,
        ),
        ("hypothesis_run", OperationRecovery.RETRY_FROM_SCRATCH, 0, "fragment_features", None),
    ]
    assert all(item.interrupted_at == REOPENED_AT for item in projection.interrupted)
    assert projection.unclosed == report.failures
    empty = project_recovery(RecoveryReport(REOPENED_AT))
    assert empty.interrupted == () and empty.unclosed == ()
    assert [choice.value for choice in ProjectCloseChoice] == [
        "return_to_project",
        "close_now",
        "stop_then_close",
    ]
    assert checkpointed.completed_at == untouched.completed_at == REOPENED_AT


def _interrupted_run(*, prefix: str, completed_stages: int):
    from reconstellate_core.hypothesis_engine import HypothesisSearchRun, HypothesisStage
    from reconstellate_domains import archaeology_branch_seeds

    class DyingProvider:
        provider_id = "lifecycle-provider"
        provider_version = "1.0"

        def generate(self, stage, parents, seeds, maximum_new_candidates):
            if stage is HypothesisStage.FRAGMENT_FEATURES and completed_stages == 0:
                raise KeyboardInterrupt()
            if stage is HypothesisStage.SECTION_FAMILIES and completed_stages == 2:
                raise KeyboardInterrupt()

            def draft(name: str, score: float) -> HypothesisCandidateDraft:
                return HypothesisCandidateDraft(
                    entity(f"{prefix}-payload-{name}"),
                    "lifecycle-provider",
                    "1.0",
                    (Parameter("candidate", name),),
                    (HypothesisScoreComponent("geometry", score, 1.0, 0.02),),
                    score,
                    Uncertainty(confidence=score, standard_deviation=0.02),
                    10,
                )

            if not parents:
                return tuple(
                    StageCandidate(
                        seed.branch_key, (), draft(f"{stage.value}-{seed.branch_key}", 0.8)
                    )
                    for seed in seeds[:1]
                )
            return tuple(
                StageCandidate(
                    parent.branch_key,
                    (parent.id,),
                    draft(f"{stage.value}-{parent.branch_key}", parent.aggregate_score),
                )
                for parent in parents
            )

    saved: list[HypothesisSearchRun] = []
    counter = iter(range(1000))
    with pytest.raises(KeyboardInterrupt):
        HypothesisEngineService(
            clock=lambda: NOW,
            monotonic=lambda: 0.0,
            id_factory=lambda: entity(f"{prefix}-{next(counter)}"),
        ).run(
            DyingProvider(),
            (),
            archaeology_branch_seeds(),
            HypothesisResourceBudget(100, 4, 60.0, 1_000_000),
            (Parameter("mode", prefix),),
            checkpoint_sink=saved.append,
        )
    assert saved[-1].checkpoint.completed_stage_count == completed_stages
    return saved[-1].interrupt(REOPENED_AT)
