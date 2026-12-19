"""Typed read-only projections for closing a project and for what reopening closed.

Widgets render these values and report the researcher's choice. They never decide
what an operation loses, which stop rule applies or which recovery is allowed:
those come from the policy each operation's service registers here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from reconstellate_services.attempt_recovery import RecoveryFailure, RecoveryReport

_INTERRUPTED_BEFORE = "interrupted_before:"


class OperationState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"


class OperationStopRule(StrEnum):
    """What an operation's service does when the application goes away."""

    END_WITHOUT_RESULT = "end_without_result"
    STOP_AT_BOUNDARY = "stop_at_boundary"


class OperationLoss(StrEnum):
    """What disappears when the application stops an operation now."""

    NOTHING = "nothing"
    STAGE_IN_PROGRESS = "stage_in_progress"
    WHOLE_ATTEMPT = "whole_attempt"


class ProjectCloseChoice(StrEnum):
    RETURN_TO_PROJECT = "return_to_project"
    CLOSE_NOW = "close_now"
    STOP_THEN_CLOSE = "stop_then_close"


class OperationRecovery(StrEnum):
    """What a researcher may start for an interrupted operation."""

    NONE = "none"
    RETRY_FROM_SCRATCH = "retry_from_scratch"
    CONTINUE_FROM_CHECKPOINT = "continue_from_checkpoint"


@dataclass(frozen=True, slots=True)
class ActiveOperation:
    """A job that is queued or running inside the application right now."""

    operation_id: str
    kind: str
    owner: str
    state: OperationState
    stage: str | None = None

    def __post_init__(self) -> None:
        for value in (self.operation_id, self.kind, self.owner):
            if not value.strip() or value != value.strip():
                raise ValueError("Active operation identity must be non-empty and trimmed")
        if self.state is OperationState.QUEUED and self.stage is not None:
            raise ValueError("A queued operation has not reached a stage")
        if self.stage is not None and (not self.stage.strip() or self.stage != self.stage.strip()):
            raise ValueError("Active operation stage must be non-empty and trimmed")


@dataclass(frozen=True, slots=True)
class OperationClosePolicy:
    """The rule a service registers for one operation kind.

    ``loss_when_running`` is what disappears when a running job is stopped: a
    job that only rebuilds a view loses nothing, because the view is requested
    again; a job that writes its result once loses the whole attempt.
    """

    kind: str
    stop_rule: OperationStopRule
    loss_when_running: OperationLoss

    def __post_init__(self) -> None:
        if not self.kind.strip() or self.kind != self.kind.strip():
            raise ValueError("Operation close policy kind must be non-empty and trimmed")
        allowed = (
            (OperationLoss.STAGE_IN_PROGRESS,)
            if self.stop_rule is OperationStopRule.STOP_AT_BOUNDARY
            else (OperationLoss.NOTHING, OperationLoss.WHOLE_ATTEMPT)
        )
        if self.loss_when_running not in allowed:
            raise ValueError(
                f"A job that stops with {self.stop_rule.value} cannot lose "
                f"{self.loss_when_running.value}"
            )


@dataclass(frozen=True, slots=True)
class ActiveOperationCloseView:
    operation: ActiveOperation
    stop_rule: OperationStopRule
    loss: OperationLoss


@dataclass(frozen=True, slots=True)
class ProjectClosePlan:
    operations: tuple[ActiveOperationCloseView, ...]

    @property
    def lost_if_closed_now(self) -> tuple[ActiveOperationCloseView, ...]:
        return tuple(view for view in self.operations if view.loss is not OperationLoss.NOTHING)

    @property
    def can_stop_at_boundaries(self) -> bool:
        return any(view.loss is OperationLoss.STAGE_IN_PROGRESS for view in self.operations)


def plan_project_close(
    operations: Iterable[ActiveOperation], policies: Mapping[str, OperationClosePolicy]
) -> ProjectClosePlan:
    """Name, for every active operation, its stop rule and what closing now loses.

    A job that loses nothing still appears in the plan: closing cancels it, but
    it gives the researcher nothing to decide.
    """
    views = []
    for operation in operations:
        policy = policies.get(operation.kind)
        if policy is None or policy.kind != operation.kind:
            raise ValueError(f"No close policy for operation kind: {operation.kind}")
        if operation.state is OperationState.QUEUED:
            loss = OperationLoss.NOTHING
        elif policy.stop_rule is OperationStopRule.STOP_AT_BOUNDARY and operation.stage is None:
            raise ValueError(
                f"A running operation that stops at boundaries must report its stage: "
                f"{operation.operation_id}"
            )
        else:
            loss = policy.loss_when_running
        views.append(ActiveOperationCloseView(operation, policy.stop_rule, loss))
    return ProjectClosePlan(tuple(views))


@dataclass(frozen=True, slots=True)
class InterruptedOperationView:
    operation_id: str
    kind: str
    owner_id: str | None
    interrupted_at: datetime
    recovery: OperationRecovery
    completed_stage_count: int | None = None
    lost_stage: str | None = None


@dataclass(frozen=True, slots=True)
class ReopenProjection:
    """What the reopen pass closed and what it could not close."""

    interrupted_at: datetime
    interrupted: tuple[InterruptedOperationView, ...] = ()
    unclosed: tuple[RecoveryFailure, ...] = ()


def project_recovery(report: RecoveryReport) -> ReopenProjection:
    """Project a reopen pass: per attempt what survived and which recovery is allowed."""
    # Each attempt kind names its owner differently, so the owner is read per kind.
    views = [
        InterruptedOperationView(
            str(attempt.id),
            "profile_fit",
            str(attempt.request_id),
            report.interrupted_at,
            OperationRecovery.RETRY_FROM_SCRATCH,
        )
        for attempt in report.fit_attempts
    ]
    views += [
        InterruptedOperationView(
            str(attempt.id),
            "profile_retrieval",
            str(attempt.request_id),
            report.interrupted_at,
            OperationRecovery.RETRY_FROM_SCRATCH,
        )
        for attempt in report.retrieval_attempts
    ]
    views += [
        InterruptedOperationView(
            str(attempt.id),
            "combined_fit",
            str(attempt.request_snapshot_id),
            report.interrupted_at,
            OperationRecovery.RETRY_FROM_SCRATCH,
        )
        for attempt in report.combined_fit_attempts
    ]
    for run in report.hypothesis_runs:
        completed = run.checkpoint.completed_stage_count
        views.append(
            InterruptedOperationView(
                str(run.id),
                "hypothesis_run",
                None,
                report.interrupted_at,
                (
                    OperationRecovery.CONTINUE_FROM_CHECKPOINT
                    if completed > 0
                    else OperationRecovery.RETRY_FROM_SCRATCH
                ),
                completed,
                next(
                    (
                        item.removeprefix(_INTERRUPTED_BEFORE)
                        for item in run.diagnostics
                        if item.startswith(_INTERRUPTED_BEFORE)
                    ),
                    None,
                ),
            )
        )
    return ReopenProjection(report.interrupted_at, tuple(views), report.failures)
