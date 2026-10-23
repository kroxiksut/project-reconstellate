"""Small Qt background runner with per-key late-result suppression."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from threading import Event
from time import monotonic
from typing import Protocol

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class BackgroundTaskState(StrEnum):
    RUNNING = "running"
    CANCEL_REQUESTED = "cancel_requested"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class BackgroundTaskProgress:
    task_id: str
    owner_project_id: str | None
    owner_entity_id: str | None
    stage: str
    message_key: str
    current: int | None
    total: int | None
    recorded_at: datetime

    def __post_init__(self) -> None:
        if not self.task_id.strip() or not self.stage.strip() or not self.message_key.strip():
            raise ValueError("Task progress identity, stage and message key must not be empty")
        if (self.current is None) != (self.total is None):
            raise ValueError("Task progress current and total must be present together")
        if self.current is not None and (
            self.current < 0 or self.total is None or self.total <= 0 or self.current > self.total
        ):
            raise ValueError("Task progress current/total values are invalid")
        if self.recorded_at.tzinfo is None:
            raise ValueError("Task progress timestamp must be timezone-aware")


@dataclass(frozen=True, slots=True)
class BackgroundTaskSnapshot:
    task_id: str
    key: str
    generation: int
    state: BackgroundTaskState
    submitted_at: datetime
    completed_at: datetime | None = None
    previous_task_id: str | None = None
    error_type: str | None = None


class BackgroundRunner(Protocol):
    def submit(
        self,
        key: str,
        operation: Callable[[], object],
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> None: ...

    def cancel(self, key: str) -> None: ...

    def submit_with_progress(
        self,
        key: str,
        owner_project_id: str | None,
        owner_entity_id: str | None,
        operation: Callable[[BackgroundTaskControl], object],
        progressed: Callable[[BackgroundTaskProgress], None],
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> None: ...

    def snapshot(self, key: str) -> BackgroundTaskSnapshot | None: ...


BackgroundProgressReporter = Callable[[str, str, int | None, int | None], None]


class BackgroundTaskControl:
    """Worker-facing progress and cooperative-cancellation boundary."""

    def __init__(self, reporter: BackgroundProgressReporter, cancelled: Event) -> None:
        self._reporter = reporter
        self._cancelled = cancelled

    def report(
        self,
        stage: str,
        message_key: str,
        current: int | None = None,
        total: int | None = None,
    ) -> None:
        self._reporter(stage, message_key, current, total)

    def cancellation_requested(self) -> bool:
        return self._cancelled.is_set()


class InlineBackgroundRunner:
    """Deterministic runner for component tests and lightweight embedding."""

    def __init__(self) -> None:
        self._generations: dict[str, int] = {}
        self._snapshots: dict[str, BackgroundTaskSnapshot] = {}

    def submit(
        self,
        key: str,
        operation: Callable[[], object],
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> None:
        generation = self._generations.get(key, 0) + 1
        self._generations[key] = generation
        previous = self._snapshots.get(key)
        snapshot = BackgroundTaskSnapshot(
            f"{key}:{generation}",
            key,
            generation,
            BackgroundTaskState.RUNNING,
            datetime.now(UTC),
            previous_task_id=None if previous is None else previous.task_id,
        )
        self._snapshots[key] = snapshot
        try:
            result = operation()
        except Exception as error:
            self._snapshots[key] = replace(
                snapshot,
                state=BackgroundTaskState.FAILED,
                completed_at=datetime.now(UTC),
                error_type=type(error).__name__,
            )
            failed(error)
        else:
            self._snapshots[key] = replace(
                snapshot,
                state=BackgroundTaskState.SUCCEEDED,
                completed_at=datetime.now(UTC),
            )
            succeeded(result)

    def cancel(self, key: str) -> None:
        snapshot = self._snapshots.get(key)
        if snapshot is not None and snapshot.state is BackgroundTaskState.RUNNING:
            self._snapshots[key] = replace(
                snapshot,
                state=BackgroundTaskState.CANCEL_REQUESTED,
            )

    def submit_with_progress(
        self,
        key: str,
        owner_project_id: str | None,
        owner_entity_id: str | None,
        operation: Callable[[BackgroundTaskControl], object],
        progressed: Callable[[BackgroundTaskProgress], None],
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> None:
        def run() -> object:
            task_id = f"{key}:{self._generations.get(key, 0) + 1}"

            def report(stage: str, message: str, current: int | None, total: int | None) -> None:
                progressed(
                    BackgroundTaskProgress(
                        task_id,
                        owner_project_id,
                        owner_entity_id,
                        stage,
                        message,
                        current,
                        total,
                        datetime.now(UTC),
                    )
                )

            return operation(BackgroundTaskControl(report, Event()))

        self.submit(key, run, succeeded, failed)

    def snapshot(self, key: str) -> BackgroundTaskSnapshot | None:
        return self._snapshots.get(key)


class _TaskSignals(QObject):
    succeeded = Signal(str, int, object)
    failed = Signal(str, int, object)
    progressed = Signal(str, int, object)


class _Task(QRunnable):
    def __init__(
        self,
        key: str,
        generation: int,
        operation: Callable[[], object],
        signals: _TaskSignals,
    ) -> None:
        super().__init__()
        self._key = key
        self._generation = generation
        self._operation = operation
        self._signals = signals

    def run(self) -> None:
        try:
            result = self._operation()
        except Exception as error:
            self._signals.failed.emit(self._key, self._generation, error)
        else:
            self._signals.succeeded.emit(self._key, self._generation, result)


class _ProgressTask(QRunnable):
    def __init__(
        self,
        key: str,
        generation: int,
        operation: Callable[[BackgroundTaskControl], object],
        control: BackgroundTaskControl,
        signals: _TaskSignals,
    ) -> None:
        super().__init__()
        self._key = key
        self._generation = generation
        self._operation = operation
        self._control = control
        self._signals = signals

    def run(self) -> None:
        try:
            result = self._operation(self._control)
        except Exception as error:
            self._signals.failed.emit(self._key, self._generation, error)
        else:
            self._signals.succeeded.emit(self._key, self._generation, result)


class _ThrottledProgressReporter:
    def __init__(
        self,
        key: str,
        generation: int,
        task_id: str,
        owner_project_id: str | None,
        owner_entity_id: str | None,
        signals: _TaskSignals,
        minimum_interval_seconds: float,
    ) -> None:
        self._key = key
        self._generation = generation
        self._task_id = task_id
        self._owner_project_id = owner_project_id
        self._owner_entity_id = owner_entity_id
        self._signals = signals
        self._minimum_interval_seconds = minimum_interval_seconds
        self._last_emitted_at: float | None = None

    def __call__(
        self,
        stage: str,
        message_key: str,
        current: int | None = None,
        total: int | None = None,
    ) -> None:
        now = monotonic()
        terminal_count = current is not None and total is not None and current == total
        if (
            self._last_emitted_at is not None
            and not terminal_count
            and now - self._last_emitted_at < self._minimum_interval_seconds
        ):
            return
        progress = BackgroundTaskProgress(
            self._task_id,
            self._owner_project_id,
            self._owner_entity_id,
            stage,
            message_key,
            current,
            total,
            datetime.now(UTC),
        )
        self._last_emitted_at = now
        self._signals.progressed.emit(self._key, self._generation, progress)


class QtBackgroundRunner(QObject):
    """Run non-SQLite work on a thread pool and ignore superseded results."""

    def __init__(
        self,
        parent: QObject | None = None,
        maximum_threads: int = 2,
        minimum_progress_interval_ms: int = 100,
    ) -> None:
        super().__init__(parent)
        if minimum_progress_interval_ms < 0:
            raise ValueError("Progress interval must not be negative")
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(maximum_threads)
        self._signals = _TaskSignals(self)
        self._signals.succeeded.connect(self._deliver_success)
        self._signals.failed.connect(self._deliver_failure)
        self._signals.progressed.connect(self._deliver_progress)
        self._minimum_progress_interval_seconds = minimum_progress_interval_ms / 1000.0
        self._generations: dict[str, int] = {}
        self._callbacks: dict[
            str, tuple[int, Callable[[object], None], Callable[[Exception], None]]
        ] = {}
        self._snapshots: dict[str, BackgroundTaskSnapshot] = {}
        self._history: dict[str, list[BackgroundTaskSnapshot]] = {}
        self._progress_callbacks: dict[
            str, tuple[int, Callable[[BackgroundTaskProgress], None]]
        ] = {}
        self._cancellation_events: dict[tuple[str, int], Event] = {}

    def submit(
        self,
        key: str,
        operation: Callable[[], object],
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> None:
        generation, _snapshot = self._start_task(key, succeeded, failed)
        self._pool.start(_Task(key, generation, operation, self._signals))

    def submit_with_progress(
        self,
        key: str,
        owner_project_id: str | None,
        owner_entity_id: str | None,
        operation: Callable[[BackgroundTaskControl], object],
        progressed: Callable[[BackgroundTaskProgress], None],
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> None:
        generation, snapshot = self._start_task(key, succeeded, failed)
        self._progress_callbacks[key] = (generation, progressed)
        reporter = _ThrottledProgressReporter(
            key,
            generation,
            snapshot.task_id,
            owner_project_id,
            owner_entity_id,
            self._signals,
            self._minimum_progress_interval_seconds,
        )
        cancellation = Event()
        self._cancellation_events[(key, generation)] = cancellation
        control = BackgroundTaskControl(reporter, cancellation)
        self._pool.start(_ProgressTask(key, generation, operation, control, self._signals))

    def _start_task(
        self,
        key: str,
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> tuple[int, BackgroundTaskSnapshot]:
        previous = self._snapshots.get(key)
        if previous is not None and previous.state in {
            BackgroundTaskState.RUNNING,
            BackgroundTaskState.CANCEL_REQUESTED,
        }:
            superseded = replace(
                previous,
                state=BackgroundTaskState.SUPERSEDED,
                completed_at=datetime.now(UTC),
            )
            self._snapshots[key] = superseded
            self._record_history(superseded)
        self._progress_callbacks.pop(key, None)
        generation = self._generations.get(key, 0) + 1
        self._generations[key] = generation
        snapshot = BackgroundTaskSnapshot(
            f"{key}:{generation}",
            key,
            generation,
            BackgroundTaskState.RUNNING,
            datetime.now(UTC),
            previous_task_id=None if previous is None else previous.task_id,
        )
        self._snapshots[key] = snapshot
        self._callbacks[key] = (generation, succeeded, failed)
        return generation, snapshot

    def cancel(self, key: str) -> None:
        snapshot = self._snapshots.get(key)
        if snapshot is not None and snapshot.state is BackgroundTaskState.RUNNING:
            cancellation = self._cancellation_events.get((key, snapshot.generation))
            if cancellation is not None:
                cancellation.set()
            self._snapshots[key] = replace(
                snapshot,
                state=BackgroundTaskState.CANCEL_REQUESTED,
            )
        self._generations[key] = self._generations.get(key, 0) + 1
        self._callbacks.pop(key, None)
        self._progress_callbacks.pop(key, None)

    def snapshot(self, key: str) -> BackgroundTaskSnapshot | None:
        return self._snapshots.get(key)

    def history(self, key: str) -> tuple[BackgroundTaskSnapshot, ...]:
        return tuple(self._history.get(key, ()))

    def shutdown(self) -> None:
        for key, snapshot in tuple(self._snapshots.items()):
            if snapshot.state is BackgroundTaskState.RUNNING:
                cancellation = self._cancellation_events.get((key, snapshot.generation))
                if cancellation is not None:
                    cancellation.set()
                self._snapshots[key] = replace(
                    snapshot,
                    state=BackgroundTaskState.CANCEL_REQUESTED,
                )
                self._generations[key] = self._generations.get(key, 0) + 1
        self._callbacks.clear()
        self._progress_callbacks.clear()
        self._pool.clear()

    def _deliver_progress(self, key: str, generation: int, value: object) -> None:
        callback = self._progress_callbacks.get(key)
        snapshot = self._snapshots.get(key)
        if (
            callback is None
            or callback[0] != generation
            or snapshot is None
            or snapshot.generation != generation
            or snapshot.state is not BackgroundTaskState.RUNNING
            or not isinstance(value, BackgroundTaskProgress)
        ):
            return
        callback[1](value)

    def _deliver_success(self, key: str, generation: int, result: object) -> None:
        if self._complete_cancelled(key, generation):
            return
        callbacks = self._callbacks.get(key)
        if callbacks is None or callbacks[0] != generation:
            return
        self._callbacks.pop(key, None)
        self._progress_callbacks.pop(key, None)
        self._complete(key, BackgroundTaskState.SUCCEEDED)
        callbacks[1](result)

    def _deliver_failure(self, key: str, generation: int, error: object) -> None:
        if self._complete_cancelled(key, generation):
            return
        callbacks = self._callbacks.get(key)
        if callbacks is None or callbacks[0] != generation:
            return
        self._callbacks.pop(key, None)
        self._progress_callbacks.pop(key, None)
        exception = error if isinstance(error, Exception) else RuntimeError(str(error))
        self._complete(key, BackgroundTaskState.FAILED, type(exception).__name__)
        callbacks[2](exception)

    def _complete_cancelled(self, key: str, generation: int) -> bool:
        snapshot = self._snapshots.get(key)
        if (
            snapshot is None
            or snapshot.generation != generation
            or snapshot.state is not BackgroundTaskState.CANCEL_REQUESTED
        ):
            return False
        self._complete(key, BackgroundTaskState.CANCELLED)
        return True

    def _complete(
        self,
        key: str,
        state: BackgroundTaskState,
        error_type: str | None = None,
    ) -> None:
        snapshot = self._snapshots[key]
        completed = replace(
            snapshot,
            state=state,
            completed_at=datetime.now(UTC),
            error_type=error_type,
        )
        self._snapshots[key] = completed
        self._cancellation_events.pop((key, snapshot.generation), None)
        self._record_history(completed)

    def _record_history(self, snapshot: BackgroundTaskSnapshot) -> None:
        history = self._history.setdefault(snapshot.key, [])
        if not history or history[-1].task_id != snapshot.task_id:
            history.append(snapshot)
