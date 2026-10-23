from __future__ import annotations

import os
from datetime import UTC, datetime
from threading import Event

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEventLoop, QThread, QTimer
from PySide6.QtWidgets import QApplication
from reconstellate_desktop.background import (
    BackgroundTaskProgress,
    BackgroundTaskState,
    InlineBackgroundRunner,
    QtBackgroundRunner,
)


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    instance = QApplication.instance()
    if not isinstance(instance, QApplication):
        instance = QApplication([])
    return instance


def test_background_runner_suppresses_superseded_result() -> None:
    runner = QtBackgroundRunner(maximum_threads=1)
    gate = Event()
    results: list[str] = []
    errors: list[Exception] = []
    loop = QEventLoop()

    def old_operation() -> str:
        gate.wait(timeout=1.0)
        return "old"

    def receive(result: object) -> None:
        results.append(str(result))
        loop.quit()

    runner.submit("render", old_operation, receive, errors.append)
    runner.submit("render", lambda: "new", receive, errors.append)
    gate.set()
    QTimer.singleShot(2_000, loop.quit)
    loop.exec()
    runner.shutdown()

    assert results == ["new"]
    assert errors == []
    snapshot = runner.snapshot("render")
    assert snapshot is not None
    assert snapshot.state is BackgroundTaskState.SUCCEEDED
    assert snapshot.previous_task_id == "render:1"
    assert runner.history("render")[0].state is BackgroundTaskState.SUPERSEDED


def test_background_runner_maps_worker_failure() -> None:
    runner = QtBackgroundRunner(maximum_threads=1)
    errors: list[Exception] = []
    loop = QEventLoop()

    def fail() -> object:
        raise ValueError("decoder failed")

    def receive_error(error: Exception) -> None:
        errors.append(error)
        loop.quit()

    runner.submit("render", fail, lambda _result: loop.quit(), receive_error)
    QTimer.singleShot(2_000, loop.quit)
    loop.exec()
    runner.shutdown()

    assert len(errors) == 1
    assert str(errors[0]) == "decoder failed"
    snapshot = runner.snapshot("render")
    assert snapshot is not None
    assert snapshot.state is BackgroundTaskState.FAILED
    assert snapshot.error_type == "ValueError"


def test_background_runner_cancel_is_cooperative_and_suppresses_callback() -> None:
    runner = QtBackgroundRunner(maximum_threads=1)
    started = Event()
    gate = Event()
    results: list[object] = []
    errors: list[Exception] = []

    def operation() -> str:
        started.set()
        gate.wait(timeout=1.0)
        return "late"

    runner.submit("render", operation, results.append, errors.append)
    assert started.wait(timeout=1.0)
    runner.cancel("render")
    requested = runner.snapshot("render")
    assert requested is not None
    assert requested.state is BackgroundTaskState.CANCEL_REQUESTED
    gate.set()
    loop = QEventLoop()
    QTimer.singleShot(250, loop.quit)
    loop.exec()
    runner.shutdown()

    assert results == []
    assert errors == []
    completed = runner.snapshot("render")
    assert completed is not None
    assert completed.state is BackgroundTaskState.CANCELLED


def test_background_runner_shutdown_suppresses_active_callback() -> None:
    runner = QtBackgroundRunner(maximum_threads=1)
    started = Event()
    gate = Event()
    results: list[object] = []

    def operation() -> str:
        started.set()
        gate.wait(timeout=1.0)
        return "late"

    runner.submit("render", operation, results.append, lambda _error: None)
    assert started.wait(timeout=1.0)
    runner.shutdown()
    snapshot = runner.snapshot("render")
    assert snapshot is not None
    assert snapshot.state is BackgroundTaskState.CANCEL_REQUESTED
    gate.set()
    loop = QEventLoop()
    QTimer.singleShot(250, loop.quit)
    loop.exec()

    assert results == []
    completed = runner.snapshot("render")
    assert completed is not None
    assert completed.state is BackgroundTaskState.CANCELLED


def test_background_runner_delivers_callback_on_owner_qt_thread() -> None:
    runner = QtBackgroundRunner(maximum_threads=1)
    callback_threads: list[QThread] = []
    loop = QEventLoop()

    def receive(_result: object) -> None:
        callback_threads.append(QThread.currentThread())
        loop.quit()

    runner.submit("thread", lambda: "done", receive, lambda _error: loop.quit())
    QTimer.singleShot(2_000, loop.quit)
    loop.exec()
    runner.shutdown()

    application = QApplication.instance()
    assert isinstance(application, QApplication)
    assert callback_threads == [application.thread()]


def test_inline_runner_exposes_terminal_snapshot_and_retry_lineage() -> None:
    runner = InlineBackgroundRunner()
    results: list[object] = []
    runner.submit("preview", lambda: "first", results.append, lambda _error: None)
    first = runner.snapshot("preview")
    runner.submit("preview", lambda: "second", results.append, lambda _error: None)
    second = runner.snapshot("preview")

    assert first is not None and first.state is BackgroundTaskState.SUCCEEDED
    assert second is not None and second.state is BackgroundTaskState.SUCCEEDED
    assert second.previous_task_id == first.task_id
    assert results == ["first", "second"]


def test_background_progress_payload_validates_identity_counts_and_timestamp() -> None:
    progress = BackgroundTaskProgress(
        "task:1",
        "project",
        "source",
        "fingerprint",
        "source.fingerprint.reading",
        4,
        10,
        datetime.now(UTC),
    )
    assert progress.current == 4
    with pytest.raises(ValueError, match="present together"):
        BackgroundTaskProgress(
            "task:2",
            None,
            None,
            "decode",
            "source.decode",
            1,
            None,
            datetime.now(UTC),
        )


def test_background_progress_is_throttled_and_delivered_on_owner_thread() -> None:
    runner = QtBackgroundRunner(maximum_threads=1, minimum_progress_interval_ms=10_000)
    received: list[BackgroundTaskProgress] = []
    callback_threads: list[QThread] = []
    loop = QEventLoop()

    def operation(control) -> str:
        for current in range(1, 11):
            control.report("decode", "source.decode", current, 10)
        return "done"

    def progressed(value: BackgroundTaskProgress) -> None:
        received.append(value)
        callback_threads.append(QThread.currentThread())

    runner.submit_with_progress(
        "decode",
        "project-1",
        "source-1",
        operation,
        progressed,
        lambda _result: loop.quit(),
        lambda _error: loop.quit(),
    )
    QTimer.singleShot(2_000, loop.quit)
    loop.exec()
    runner.shutdown()

    application = QApplication.instance()
    assert isinstance(application, QApplication)
    assert [item.current for item in received] == [1, 10]
    assert all(item.owner_project_id == "project-1" for item in received)
    assert callback_threads == [application.thread(), application.thread()]


def test_background_runner_rejects_negative_progress_interval() -> None:
    with pytest.raises(ValueError, match="interval"):
        QtBackgroundRunner(minimum_progress_interval_ms=-1)
