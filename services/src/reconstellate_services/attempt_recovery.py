"""Close attempts that an earlier application session left queued or running."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from reconstellate_core.combined_profile_workflow import CombinedFitAttempt
from reconstellate_core.hypothesis_engine import HypothesisSearchRun
from reconstellate_core.profile_fitting import ProfileFitAttempt
from reconstellate_core.profile_matching import ProfileRetrievalAttempt

from reconstellate_services.combined_profile_workflow import CombinedProfileWorkflowService
from reconstellate_services.profile_fitting import ProfileFittingService
from reconstellate_services.profile_retrieval import ProfileRetrievalService
from reconstellate_services.repositories import HypothesisRunRepository


@dataclass(frozen=True, slots=True)
class RecoveryReport:
    """What one reopen pass closed; every item carries the same interruption time."""

    interrupted_at: datetime
    fit_attempts: tuple[ProfileFitAttempt, ...] = ()
    retrieval_attempts: tuple[ProfileRetrievalAttempt, ...] = ()
    combined_fit_attempts: tuple[CombinedFitAttempt, ...] = ()
    hypothesis_runs: tuple[HypothesisSearchRun, ...] = ()
    failures: tuple[RecoveryFailure, ...] = ()

    @property
    def interrupted_count(self) -> int:
        return (
            len(self.fit_attempts)
            + len(self.retrieval_attempts)
            + len(self.combined_fit_attempts)
            + len(self.hypothesis_runs)
        )


@dataclass(frozen=True, slots=True)
class RecoveryFailure:
    """An attempt the pass could not close; it stays unfinished and is reported."""

    kind: str
    error_type: str
    message: str


class AttemptRecoveryService:
    """Assign the terminal interrupted state to attempts abandoned by a closed application.

    Attempts run only inside the process that opened the project, so an attempt that is
    still queued or running when the project is opened again will never finish by itself.
    The pass is idempotent: it reports only what it closed, and a closed attempt is never
    revised again. Only operations with a checkpoint (hypothesis runs) can be continued,
    as a new run that references the interrupted one. A record that cannot be closed is
    reported as a failure instead of stopping the pass: the project stays reachable and
    the next open tries again.
    """

    def __init__(
        self,
        *,
        fitting: ProfileFittingService,
        retrieval: ProfileRetrievalService,
        combined: CombinedProfileWorkflowService,
        runs: HypothesisRunRepository,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._fitting = fitting
        self._retrieval = retrieval
        self._combined = combined
        self._runs = runs
        self._clock = clock or (lambda: datetime.now(UTC))

    @property
    def fitting(self) -> ProfileFittingService:
        return self._fitting

    @property
    def retrieval(self) -> ProfileRetrievalService:
        return self._retrieval

    @property
    def combined(self) -> CombinedProfileWorkflowService:
        return self._combined

    def interrupt_abandoned(self, *, interrupted_at: datetime | None = None) -> RecoveryReport:
        """Close every unfinished attempt; ``interrupted_at`` is the reopen time."""
        interrupted_at = interrupted_at or self._clock()
        failures: list[RecoveryFailure] = []
        return RecoveryReport(
            interrupted_at,
            _close("fit", self._fitting.interrupt_abandoned, interrupted_at, failures),
            _close("retrieval", self._retrieval.interrupt_abandoned, interrupted_at, failures),
            _close(
                "combined_fit",
                self._combined.interrupt_abandoned,
                interrupted_at,
                failures,
            ),
            _close("hypothesis_run", self._interrupt_runs, interrupted_at, failures),
            tuple(failures),
        )

    def _interrupt_runs(self, interrupted_at: datetime) -> tuple[HypothesisSearchRun, ...]:
        interrupted = tuple(
            run.interrupt(interrupted_at) for run in self._runs.list_unfinished_runs()
        )
        for run in interrupted:
            self._runs.save_run(run)
        return interrupted


def _close[T](
    kind: str,
    close: Callable[[datetime], tuple[T, ...]],
    interrupted_at: datetime,
    failures: list[RecoveryFailure],
) -> tuple[T, ...]:
    """Close one kind of attempt; a record that resists is reported, not raised."""
    try:
        return close(interrupted_at)
    except Exception as error:
        failures.append(RecoveryFailure(kind, type(error).__name__, str(error).strip() or kind))
        return ()
