from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QLabel, QListWidget, QPushButton
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import FitAttemptStatus, ProfileFitAttempt
from reconstellate_desktop.background import (
    BackgroundTaskControl,
    BackgroundTaskProgress,
    BackgroundTaskSnapshot,
)
from reconstellate_desktop.composition.application import (
    ApplicationComposition,
    _workspace_registry,
    create_application,
    default_operation_close_policies,
)
from reconstellate_desktop.composition.raster_digitisation import OpenCVRasterDigitisationPort
from reconstellate_desktop.localization import tr
from reconstellate_desktop.main import create_main_window
from reconstellate_desktop.matching_workspace import (
    PROFILE_FIT_KIND,
    PROFILE_RETRIEVAL_KIND,
)
from reconstellate_desktop.qt_source_adapters import qt_source_adapters
from reconstellate_desktop.shell.close_guard import (
    ProjectCloseGuardDialog,
    ProjectCloseGuardPresentation,
    present_project_close,
)
from reconstellate_desktop.shell.main_window import ReconstellateMainWindow
from reconstellate_desktop.shell.preferences import UiPreferences
from reconstellate_desktop.shell.project_session import (
    ProjectServiceBundle,
    ProjectSessionFactory,
)
from reconstellate_desktop.shell.recovery_queue import present_recovery
from reconstellate_desktop.source_profile_workspace import (
    PAGE_RENDER_KIND,
    RASTER_DIGITISATION_KIND,
    SOURCE_INSPECTION_KIND,
    SOURCE_OPERATION_KINDS,
    SourceProfileWorkspace,
)
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.accepted_profile_workflow import AcceptedProfileWorkflowService
from reconstellate_services.attempt_recovery import (
    AttemptRecoveryService,
    RecoveryFailure,
    RecoveryReport,
)
from reconstellate_services.operation_lifecycle import (
    ActiveOperation,
    InterruptedOperationView,
    OperationClosePolicy,
    OperationLoss,
    OperationRecovery,
    OperationState,
    OperationStopRule,
    ProjectCloseChoice,
    ReopenProjection,
    plan_project_close,
)
from reconstellate_services.source_workspace import SourcePageWorkspaceService
from reconstellate_storage.migrations import apply_migrations
from reconstellate_storage.project_bootstrap import ProjectBootstrapper
from reconstellate_storage.repositories import (
    SQLiteProfileLibraryRepository,
    SQLiteSourceDocumentRepository,
)

REOPENED_AT = datetime(2026, 10, 6, 9, 30, tzinfo=UTC)
KIND = "shell.close_guard.operation_kind"


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    return create_application([])


class HoldingRunner:
    """Background runner whose jobs stay pending until the test finishes them."""

    def __init__(self) -> None:
        self.pending: dict[str, tuple] = {}
        self.cancelled: list[str] = []

    def submit(
        self,
        key: str,
        operation: Callable[[], object],
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> None:
        self.pending[key] = (operation, succeeded, failed)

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
        del owner_project_id, owner_entity_id, progressed
        self.pending[key] = (operation, succeeded, failed)

    def cancel(self, key: str) -> None:
        self.cancelled.append(key)
        self.pending.pop(key, None)

    def snapshot(self, key: str) -> BackgroundTaskSnapshot | None:
        del key
        return None

    def shutdown(self) -> None:
        return None

    def finish(self, key: str) -> None:
        operation, succeeded, failed = self.pending.pop(key)
        try:
            result = operation()
        except Exception as error:  # noqa: BLE001 - mirrors the runner's failure path
            failed(error)
        else:
            succeeded(result)


def write_png(path: Path, colour: str = "white") -> None:
    """Write a tiny PNG; another colour is other content, so it registers as a new source."""

    image = QImage(12, 8, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    assert image.save(str(path), cast(bytes, "PNG"))


def interrupted_fit(name: str, request: str) -> ProfileFitAttempt:
    return ProfileFitAttempt(
        id=EntityId(name),
        revision_id=EntityId(f"{name}-r3"),
        revision=3,
        request_id=EntityId(request),
        status=FitAttemptStatus.INTERRUPTED,
        alternative_ids=(),
        started_at=REOPENED_AT,
        updated_at=REOPENED_AT,
        correlation_id=f"{name}-correlation",
        supersedes_revision_id=EntityId(f"{name}-r2"),
    )


def test_source_workspace_reports_every_job_it_launches_until_it_ends(tmp_path: Path) -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    runner = HoldingRunner()
    repository = SQLiteSourceDocumentRepository(connection)
    service = SourcePageWorkspaceService(repository, qt_source_adapters())
    widget = SourceProfileWorkspace(service, background_runner=runner)
    path = tmp_path / "sheet.png"
    write_png(path)
    try:
        assert widget.active_operations() == ()

        widget.register_path_async(path, lambda source: None, lambda error: None)

        assert widget.active_operations() == (
            ActiveOperation(
                "source-inspection",
                SOURCE_INSPECTION_KIND,
                "sheet.png",
                OperationState.RUNNING,
            ),
        )
        runner.finish("source-inspection")
        (source,) = service.list_sources()
        (page,) = service.list_pages(source.id)
        assert widget.active_operations() == (
            ActiveOperation(
                "source-page-render", PAGE_RENDER_KIND, str(page.id), OperationState.RUNNING
            ),
        )
        runner.finish("source-page-render")
        assert widget.active_operations() == ()

        second = tmp_path / "second.png"
        write_png(second)
        widget.register_path_async(second, lambda source: None, lambda error: None)
        assert [item.owner for item in widget.active_operations()] == ["second.png"]
        widget.cancel_source_inspection()

        assert widget.active_operations() == ()
        assert runner.cancelled == ["source-inspection"]

        third = tmp_path / "third.png"
        write_png(third, "black")
        widget.register_path_async(third, lambda source: None, lambda error: None)
        runner.finish("source-inspection")
        assert [item.kind for item in widget.active_operations()] == [PAGE_RENDER_KIND]

        # Closing the project cancels every job the workspace still reports, the page
        # render included: a late render must not reach the closed project session.
        widget.teardown_project()

        assert widget.active_operations() == ()
        assert runner.cancelled == ["source-inspection", "source-page-render"]
        assert set(SOURCE_OPERATION_KINDS) == {
            SOURCE_INSPECTION_KIND,
            PAGE_RENDER_KIND,
            RASTER_DIGITISATION_KIND,
        }
    finally:
        widget.deleteLater()
        connection.close()


def _guarded_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, image: bool = False
) -> tuple[ReconstellateMainWindow, ApplicationComposition, HoldingRunner]:
    background = HoldingRunner()
    base = ApplicationComposition.create_default()
    composition = ApplicationComposition(
        base.session_factory,
        base.selection,
        base.actions,
        _workspace_registry(background),
        background,
        UiPreferences(),
    )
    window = create_main_window(composition)
    if image:
        source_path = tmp_path / "scan-041.png"
        write_png(source_path)
    else:
        source_path = tmp_path / "scan-041.tif"
        source_path.write_bytes(b"inspection remains pending")
    from reconstellate_desktop.shell import main_window as main_window_module

    monkeypatch.setattr(
        main_window_module.QFileDialog,
        "getOpenFileName",
        lambda *_args, **_kwargs: (str(source_path), ""),
    )
    window.create_project_at(tmp_path / "project", "Guard")
    return window, composition, background


def _always(choice: ProjectCloseChoice):
    return lambda _presentation: choice


def test_closing_a_project_with_active_jobs_asks_what_will_be_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window, composition, background = _guarded_window(tmp_path, monkeypatch)
    asked: list[ProjectCloseGuardPresentation] = []
    try:
        window._choose_source()  # noqa: SLF001
        assert len(background.pending) == 1
        composition.close_guard_decider = lambda presentation: (
            asked.append(presentation) or ProjectCloseChoice.RETURN_TO_PROJECT
        )

        assert window.close_project() is False

        assert window.project_summary is not None
        assert background.cancelled == [] and len(background.pending) == 1
        (presentation,) = asked
        (row,) = presentation.operations
        assert row.operation_id == "source-inspection"
        assert row.loss is OperationLoss.WHOLE_ATTEMPT
        assert row.rule == tr("shell.close_guard.rule.end_without_result")
        assert row.label == f"{tr(f'{KIND}.source_inspection')} · scan-041.tif"
        assert row.stage is None
        assert presentation.title == tr("shell.close_guard.title")
        assert presentation.summary == tr("shell.close_guard.summary_value0", value0=1)
        assert presentation.lost_now == (
            f"{row.label} · {tr('shell.close_guard.loss.whole_attempt')}",
        )
        assert presentation.offers_stop is False

        # Switching to another project closes this one, so the same guard applies.
        ProjectBootstrapper().create(tmp_path / "other", "Other")
        with pytest.raises(RuntimeError, match="active operations"):
            window.open_project_at(tmp_path / "other")
        assert window.project_summary is not None
        assert window.project_summary.display_name == "Guard"
        assert background.cancelled == [] and len(background.pending) == 1
        assert len(asked) == 2

        composition.close_guard_decider = _always(ProjectCloseChoice.CLOSE_NOW)

        assert window.close_project() is True

        assert window.project_summary is None
        assert background.cancelled == ["source-inspection"]
        # Without an active job the guard is not consulted at all.
        asked.clear()
        composition.close_guard_decider = lambda presentation: (
            asked.append(presentation) or ProjectCloseChoice.CLOSE_NOW
        )
        assert window.close_project() is True
        assert asked == []
    finally:
        composition.close_guard_decider = _always(ProjectCloseChoice.CLOSE_NOW)
        window.close()


def test_window_that_cannot_ask_refuses_to_close_over_a_running_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window, composition, background = _guarded_window(tmp_path, monkeypatch)
    try:
        window._choose_source()  # noqa: SLF001

        assert not window.isVisible()
        assert window.close_project() is False
        assert window.close() is False
        assert window.project_summary is not None
        assert background.cancelled == [] and len(background.pending) == 1
    finally:
        composition.close_guard_decider = _always(ProjectCloseChoice.CLOSE_NOW)
        window.close()
    assert window.project_summary is None


def test_a_job_that_loses_nothing_needs_no_decision() -> None:
    policies = {
        "page_render": OperationClosePolicy(
            "page_render", OperationStopRule.END_WITHOUT_RESULT, OperationLoss.NOTHING
        ),
    }
    rendering = ActiveOperation(
        "source-page-render", "page_render", "page-7", OperationState.RUNNING
    )
    plan = plan_project_close((rendering,), policies)

    presentation = present_project_close(plan)

    assert presentation.operations[0].loss is OperationLoss.NOTHING
    assert presentation.lost_now == ()
    assert plan.lost_if_closed_now == ()


def test_close_guard_dialog_offers_stopping_only_when_the_plan_can_stop() -> None:
    policies = {
        "source_inspection": OperationClosePolicy(
            "source_inspection",
            OperationStopRule.END_WITHOUT_RESULT,
            OperationLoss.WHOLE_ATTEMPT,
        ),
        "orientation_sweep": OperationClosePolicy(
            "orientation_sweep", OperationStopRule.STOP_AT_BOUNDARY, OperationLoss.STAGE_IN_PROGRESS
        ),
    }
    inspecting = ActiveOperation(
        "source-inspection", "source_inspection", "scan.tif", OperationState.RUNNING
    )
    without = present_project_close(plan_project_close((inspecting,), policies))
    assert without.offers_stop is False
    dialog = ProjectCloseGuardDialog(without)
    try:
        assert dialog.windowTitle() == tr("shell.close_guard.title")
        assert dialog.findChild(QPushButton, "close_guard.stop_then_close") is None
        texts = [label.text() for label in dialog.findChildren(QLabel)]
        assert without.summary in texts
        assert tr("shell.close_guard.close_now_loses") in texts
        assert all(item in texts for item in without.lost_now)
        back = dialog.findChild(QPushButton, "close_guard.return")
        assert back is not None and back.isDefault()
        back.click()
        assert dialog.choice() is ProjectCloseChoice.RETURN_TO_PROJECT
    finally:
        dialog.deleteLater()

    sweeping = ActiveOperation(
        "SWP-0004",
        "orientation_sweep",
        "FRG-0014-R5",
        OperationState.RUNNING,
        "section_families",
    )
    with_stop = present_project_close(plan_project_close((sweeping, inspecting), policies))
    assert with_stop.offers_stop is True
    assert with_stop.operations[0].label == f"{tr(f'{KIND}.orientation_sweep')} · FRG-0014-R5"
    assert with_stop.operations[0].stage == "section_families"
    assert with_stop.operations[0].rule == tr("shell.close_guard.rule.stop_at_boundary")
    assert with_stop.title == tr("shell.close_guard.title")
    assert with_stop.summary == tr("shell.close_guard.summary_value0", value0=2)
    assert with_stop.lost_now == (
        f"{tr(f'{KIND}.orientation_sweep')} · FRG-0014-R5 · "
        f"{tr('shell.close_guard.loss.stage_in_progress')}",
        f"{tr(f'{KIND}.source_inspection')} · scan.tif · "
        f"{tr('shell.close_guard.loss.whole_attempt')}",
    )
    dialog = ProjectCloseGuardDialog(with_stop)
    try:
        stop = dialog.findChild(QPushButton, "close_guard.stop_then_close")
        assert stop is not None and stop.isDefault()
        rows = dialog.findChild(QListWidget, "close_guard.operations")
        assert rows is not None and rows.count() == 2
        assert rows.item(0).text() == (
            f"{tr(f'{KIND}.orientation_sweep')} · FRG-0014-R5 · section_families"
            f" · {tr('shell.close_guard.rule.stop_at_boundary')}"
        )
        assert rows.item(1).text() == (
            f"{tr(f'{KIND}.source_inspection')} · scan.tif"
            f" · {tr('shell.close_guard.rule.end_without_result')}"
        )
        texts = [label.text() for label in dialog.findChildren(QLabel)]
        assert with_stop.summary in texts
        assert all(item in texts for item in with_stop.lost_now)
        close_now = dialog.findChild(QPushButton, "close_guard.close_now")
        assert close_now is not None
        close_now.click()
        assert dialog.choice() is ProjectCloseChoice.CLOSE_NOW
    finally:
        dialog.deleteLater()


def test_default_close_policies_cover_every_kind_the_workspaces_launch() -> None:
    policies = default_operation_close_policies()

    assert set(policies) == set(SOURCE_OPERATION_KINDS) | {
        PROFILE_RETRIEVAL_KIND,
        PROFILE_FIT_KIND,
    }
    assert {policy.loss_when_running for policy in policies.values()} == {
        OperationLoss.NOTHING,
        OperationLoss.WHOLE_ATTEMPT,
    }
    # A search keeps no checkpoint, so closing over it loses the whole attempt and offers
    # no stage to stop at.
    retrieval = policies[PROFILE_RETRIEVAL_KIND]
    assert retrieval.stop_rule is OperationStopRule.END_WITHOUT_RESULT
    assert retrieval.loss_when_running is OperationLoss.WHOLE_ATTEMPT
    # An exact fit stores its alternatives once, at the end: the same loss, the same rule.
    fit = policies[PROFILE_FIT_KIND]
    assert fit.stop_rule is OperationStopRule.END_WITHOUT_RESULT
    assert fit.loss_when_running is OperationLoss.WHOLE_ATTEMPT


def test_a_running_job_that_loses_nothing_does_not_stop_closing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window, composition, background = _guarded_window(tmp_path, monkeypatch, image=True)
    asked: list[ProjectCloseGuardPresentation] = []
    composition.close_guard_decider = lambda presentation: (
        asked.append(presentation) or ProjectCloseChoice.RETURN_TO_PROJECT
    )
    try:
        window._choose_source()  # noqa: SLF001
        background.finish("source-inspection")
        host = window._workspace_host  # noqa: SLF001
        assert [operation.kind for operation in host.active_operations()] == [PAGE_RENDER_KIND]

        # The decider keeps every project it is asked about; a page render gives it
        # nothing to decide, so closing proceeds.
        assert window.close_project() is True

        assert asked == []
        assert window.project_summary is None
        assert host.active_operations() == ()
    finally:
        composition.close_guard_decider = _always(ProjectCloseChoice.CLOSE_NOW)
        window.close()


def test_a_stop_then_close_choice_never_closes_before_the_job_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window, composition, background = _guarded_window(tmp_path, monkeypatch)
    composition.close_guard_decider = _always(ProjectCloseChoice.STOP_THEN_CLOSE)
    try:
        window._choose_source()  # noqa: SLF001

        # Nothing waits for a stage boundary yet; the shell must refuse rather than
        # close as if the researcher had accepted the loss.
        with pytest.raises(NotImplementedError, match="job coordinator"):
            window.close_project()

        assert window.project_summary is not None
        assert background.cancelled == [] and len(background.pending) == 1
    finally:
        composition.close_guard_decider = _always(ProjectCloseChoice.CLOSE_NOW)
        window.close()


def test_a_job_without_a_close_rule_keeps_the_project_open_and_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window, composition, background = _guarded_window(tmp_path, monkeypatch)
    try:
        window._choose_source()  # noqa: SLF001
        composition.operation_close_policies = {}

        # A kind without a rule is never closed over silently.
        assert window.close_project() is False

        assert window.project_summary is not None
        assert background.cancelled == [] and len(background.pending) == 1
        warnings = window._operations._lists["warnings"]  # noqa: SLF001
        texts = [warnings.item(index).text() for index in range(warnings.count())]
        title = tr("shell.main_window.operation_close_policy_missing")
        assert sum(text.startswith(title) for text in texts) == 1
        assert window.statusBar().currentMessage().startswith(title)
    finally:
        composition.operation_close_policies = default_operation_close_policies()
        composition.close_guard_decider = _always(ProjectCloseChoice.CLOSE_NOW)
        window.close()


def test_interrupted_rows_say_what_survived_and_which_recovery_is_allowed() -> None:
    checkpointed = InterruptedOperationView(
        "SWP-0004",
        "hypothesis_run",
        None,
        REOPENED_AT,
        OperationRecovery.CONTINUE_FROM_CHECKPOINT,
        completed_stage_count=2,
        lost_stage="section_families",
    )
    fresh_sweep = InterruptedOperationView(
        "SWP-0005",
        "hypothesis_run",
        None,
        REOPENED_AT,
        OperationRecovery.RETRY_FROM_SCRATCH,
        completed_stage_count=0,
        lost_stage="fragment_features",
    )
    attempt = InterruptedOperationView(
        "FIT-A-0222",
        "profile_fit",
        "FIT-REQ-0222",
        REOPENED_AT,
        OperationRecovery.RETRY_FROM_SCRATCH,
    )

    presented = present_recovery(
        ReopenProjection(REOPENED_AT, (checkpointed, fresh_sweep, attempt))
    )

    interrupted = tr("shell.recovery.interrupted")
    before = tr("shell.recovery.interrupted_before_value0", value0="section_families")
    assert [(row.id, row.label, row.status) for row in presented.interrupted] == [
        (
            "interrupted:hypothesis_run:SWP-0004",
            f"{tr('shell.recovery.hypothesis_run')} SWP-0004",
            f"{interrupted} · {before} · {tr('shell.recovery.stages_saved_value0', value0=2)}"
            f" · {tr('shell.recovery.continue_from_checkpoint')}",
        ),
        (
            "interrupted:hypothesis_run:SWP-0005",
            f"{tr('shell.recovery.hypothesis_run')} SWP-0005",
            f"{interrupted} · "
            f"{tr('shell.recovery.interrupted_before_value0', value0='fragment_features')}"
            f" · {tr('shell.recovery.retry_from_scratch')}",
        ),
        (
            "interrupted:profile_fit:FIT-A-0222",
            f"{tr('shell.recovery.profile_fit')} FIT-REQ-0222",
            f"{interrupted} · {tr('shell.recovery.retry_from_scratch')}",
        ),
    ]
    assert all(row.actions == () for row in presented.interrupted)
    assert presented.summary == tr("shell.recovery.summary_value0", value0=3)


def _recovering_session_factory(recovery: object) -> ProjectSessionFactory:
    adapters = qt_source_adapters()

    def build_services(connection: sqlite3.Connection) -> ProjectServiceBundle:
        source_repository = SQLiteSourceDocumentRepository(connection)
        library = AcceptedProfileLibraryService(SQLiteProfileLibraryRepository(connection))
        return ProjectServiceBundle(
            SourcePageWorkspaceService(source_repository, adapters),
            library,
            source_repository,
            AcceptedProfileWorkflowService(source_repository, library),
            OpenCVRasterDigitisationPort(source_repository),
            attempt_recovery=cast(AttemptRecoveryService, recovery),
        )

    return ProjectSessionFactory(ProjectBootstrapper(), build_services)


def test_reopened_project_lists_interrupted_operations_and_resumes_nothing(
    tmp_path: Path,
) -> None:
    report = RecoveryReport(
        REOPENED_AT,
        fit_attempts=(interrupted_fit("FIT-A-0222", "FIT-REQ-0222"),),
        failures=(RecoveryFailure("combined_fit", "OperationalError", "database is locked"),),
    )

    class Recovery:
        calls = 0

        def interrupt_abandoned(self) -> RecoveryReport:
            self.calls += 1
            return report

    recovery = Recovery()
    base = ApplicationComposition.create_default()
    composition = ApplicationComposition(
        _recovering_session_factory(recovery),
        base.selection,
        base.actions,
        base.workspaces,
        base.background,
        base.preferences,
    )
    window = create_main_window(composition)
    try:
        window.create_project_at(tmp_path / "project", "Recovery")

        assert recovery.calls == 1
        panel = window._operations  # noqa: SLF001
        rows = panel._lists["operations"]  # noqa: SLF001
        assert rows.count() == 1
        row = rows.item(0)
        role = Qt.ItemDataRole.UserRole
        assert row.data(role) == "interrupted:profile_fit:FIT-A-0222"
        assert row.text() == (
            f"{tr('shell.recovery.profile_fit')} FIT-REQ-0222"
            f" · {tr('shell.recovery.interrupted')} · {tr('shell.recovery.retry_from_scratch')}"
        )
        assert row.data(role + 1) == ()
        assert (
            window.findChild(QPushButton, "operation.interrupted:profile_fit:FIT-A-0222.retry")
            is None
        )
        with pytest.raises(ValueError, match="unavailable"):
            panel.request_operation_action("interrupted:profile_fit:FIT-A-0222", "retry")
        warning_list = panel._lists["warnings"]  # noqa: SLF001
        warnings = [warning_list.item(index).text() for index in range(warning_list.count())]
        assert any("database is locked" in text for text in warnings)
        assert window.statusBar().currentMessage() == tr("shell.recovery.summary_value0", value0=1)
    finally:
        composition.close_guard_decider = _always(ProjectCloseChoice.CLOSE_NOW)
        window.close()


def test_project_without_interrupted_work_shows_no_recovery_rows(tmp_path: Path) -> None:
    class NothingInterrupted:
        calls = 0

        def interrupt_abandoned(self) -> RecoveryReport:
            self.calls += 1
            return RecoveryReport(REOPENED_AT)

    recovery = NothingInterrupted()
    base = ApplicationComposition.create_default()
    composition = ApplicationComposition(
        _recovering_session_factory(recovery),
        base.selection,
        base.actions,
        base.workspaces,
        base.background,
        base.preferences,
    )
    window = create_main_window(composition)
    try:
        window.create_project_at(tmp_path / "project", "Clean")

        assert recovery.calls == 1
        panel = window._operations  # noqa: SLF001
        rows = panel._lists["operations"]  # noqa: SLF001
        assert rows.count() == 1
        assert rows.item(0).data(Qt.ItemDataRole.UserRole) is None
        warnings = panel._lists["warnings"]  # noqa: SLF001
        assert warnings.count() == 1
        assert warnings.item(0).data(Qt.ItemDataRole.UserRole) is None
        assert window.statusBar().currentMessage() == ""
    finally:
        window.close()
