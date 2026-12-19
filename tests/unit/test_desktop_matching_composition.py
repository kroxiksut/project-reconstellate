from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import cast

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from matching_fixtures import accepted_target, catalogued_library, project_connection
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QTableWidget
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import ReferenceProfileSourceKind
from reconstellate_core.profile_fitting import FitAttemptStatus
from reconstellate_core.profile_matching import RetrievalAttemptStatus
from reconstellate_desktop.background import (
    BackgroundTaskControl,
    BackgroundTaskProgress,
    BackgroundTaskSnapshot,
    InlineBackgroundRunner,
)
from reconstellate_desktop.composition.application import (
    ApplicationComposition,
    _workspace_registry,
    create_application,
)
from reconstellate_desktop.localization import tr
from reconstellate_desktop.main import create_main_window
from reconstellate_desktop.matching_workspace import CandidateSearchWorkspace
from reconstellate_desktop.profile_library_workspace import ProfileLibraryWorkspace
from reconstellate_desktop.qt_source_adapters import qt_source_adapters
from reconstellate_desktop.reference_corpus_dialog import ReferenceOrigin
from reconstellate_desktop.shell.close_guard import ProjectCloseGuardPresentation
from reconstellate_desktop.shell.main_window import ReconstellateMainWindow
from reconstellate_desktop.shell.panels import OperationsResultsPanel, ResultPresentation
from reconstellate_desktop.shell.preferences import UiPreferences
from reconstellate_desktop.shell.project_session import (
    ProjectServiceBundle,
    ProjectSessionToken,
    ProjectSummary,
)
from reconstellate_desktop.shell.selection import SelectionStore
from reconstellate_desktop.shell.workspaces import WorkspaceContext
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.operation_lifecycle import OperationLoss, ProjectCloseChoice
from reconstellate_services.source_workspace import SourcePageWorkspaceService
from reconstellate_storage.project_bootstrap import ProjectBootstrapper
from reconstellate_storage.repositories import (
    SQLiteProfileLibraryRepository,
    SQLiteSourceDocumentRepository,
)

TARGET_NAME = "Target vessel"
ORIGIN = ReferenceOrigin(
    display_name="Target vessel, published",
    source_kind=ReferenceProfileSourceKind.PUBLICATION,
    source_namespace="doi:10.0000/example",
    source_record_id="plate-1",
    source_citation="Example 2026, plate 1",
    licence_statement="CC BY 4.0",
)


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    return create_application([])


class HoldingRunner:
    """Background runner whose jobs wait for the test; a cancel drops the job like Qt's."""

    def __init__(self) -> None:
        self.pending: dict[str, tuple] = {}
        self.cancelled: list[str] = []
        self.shutdown_called = False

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
        self.shutdown_called = True

    def finish(self, key: str) -> None:
        operation, succeeded, failed = self.pending.pop(key)
        try:
            result = operation()
        except Exception as error:  # noqa: BLE001 - mirrors the runner's failure path
            failed(error)
        else:
            succeeded(result)


def _seeded_project(root: Path) -> Path:
    """A project whose library holds one accepted target and two catalogued references."""
    project = ProjectBootstrapper().create(root, "Matching")
    connection = project.database.connect()
    try:
        catalogued_library(connection)
    finally:
        connection.close()
    return root


def _open_window(
    root: Path,
) -> tuple[ReconstellateMainWindow, ApplicationComposition, HoldingRunner]:
    """A real main window over the default project services and a holding background."""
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
    composition.close_guard_decider = lambda _presentation: ProjectCloseChoice.CLOSE_NOW
    window = create_main_window(composition)
    window.open_project_at(root)
    return window, composition, background


def _matching(window: ReconstellateMainWindow) -> CandidateSearchWorkspace:
    window.activate_workspace("matching")
    workspace = window._workspace_host.active_root_widget  # noqa: SLF001
    assert isinstance(workspace, CandidateSearchWorkspace)
    return workspace


def _row_text(panel: OperationsResultsPanel, operation_id: str) -> str:
    rows = panel._lists["operations"]  # noqa: SLF001
    for index in range(rows.count()):
        item = rows.item(index)
        assert item is not None
        if item.data(Qt.ItemDataRole.UserRole) == operation_id:
            return cast(str, item.text())
    raise AssertionError(f"the operations queue has no row for {operation_id}")


def _queue_ids(panel: OperationsResultsPanel) -> list[object]:
    """Ids of the rows the operations queue lists; a placeholder row has none."""
    rows = panel._lists["operations"]  # noqa: SLF001
    ids = [rows.item(index).data(Qt.ItemDataRole.UserRole) for index in range(rows.count())]
    return [item_id for item_id in ids if item_id is not None]


def _cell_text(table: QTableWidget, row: int, column: int) -> str:
    item = table.item(row, column)
    assert item is not None
    return item.text()


def _queue_button(panel: OperationsResultsPanel, name: str) -> QPushButton | None:
    """A queue row's button once the event loop retired the row it replaced."""

    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return panel.findChild(QPushButton, name)


def test_default_project_bundle_runs_a_candidate_search_on_the_project_connection(
    tmp_path: Path,
) -> None:
    composition = ApplicationComposition.create_default()
    session = composition.session_factory.create()
    try:
        session.open_project(_seeded_project(tmp_path / "bundle"))
        services = session.services
        index = services.profile_index
        retrieval = services.profile_retrieval
        assert index is not None and retrieval is not None
        assert services.attempt_recovery is not None
        assert (index.descriptor_name, index.descriptor_version) == ("bbox-outline-summary", "1.0")

        search = services.candidate_search
        assert search is not None
        (item,) = services.profile_library.query()
        target = item.metadata.profile_id

        started = search.start(target, idempotency_key="composed-search", actor_id="researcher")
        result = retrieval.complete(started.prepared, retrieval.execute(started.prepared))

        assert result.attempt.status is RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES
        assert [candidate.reference_profile_id for candidate in result.candidates] == [
            EntityId("ref-vessel"),
            EntityId("ref-bowl"),
        ]
    finally:
        session.close()


def test_matching_workspace_says_when_its_services_are_not_composed(tmp_path: Path) -> None:
    connection = project_connection()
    library = SQLiteProfileLibraryRepository(connection)
    bundle = ProjectServiceBundle(
        SourcePageWorkspaceService(
            SQLiteSourceDocumentRepository(connection), qt_source_adapters()
        ),
        AcceptedProfileLibraryService(library),
    )
    context = WorkspaceContext(
        ProjectSummary(EntityId("project-1"), "Project", tmp_path),
        ProjectSessionToken(EntityId("project-1"), 1),
        bundle,
        SelectionStore(),
    )

    controller = _workspace_registry(InlineBackgroundRunner()).get("matching").factory(context)

    label = controller.root_widget
    assert isinstance(label, QLabel)
    assert label.text() == tr("shell.workspaces.matching_services_are_unavailable")


def test_search_is_one_queue_row_and_its_cancel_returns_to_the_workspace(tmp_path: Path) -> None:
    window, _composition, background = _open_window(_seeded_project(tmp_path / "cancel"))
    try:
        workspace = _matching(window)
        workspace.start_search()
        key = f"retrieval:{workspace.request_id}"
        assert key in background.pending
        panel = window._operations  # noqa: SLF001
        assert _row_text(panel, key) == (
            f"{tr('matching_workspace.operation_label_value0', value0=TARGET_NAME)}"
            f" · {tr('shell.main_window.running')}"
        )
        cancel = _queue_button(panel, f"operation.{key}.cancel")
        assert cancel is not None

        cancel.click()

        assert background.cancelled == [key]
        assert workspace.active_operations() == ()
        assert _row_text(panel, key).endswith(tr("shell.main_window.cancelled"))
        assert _queue_button(panel, f"operation.{key}.cancel") is None
        # The attempt is closed now, not when the worker would have ended.
        session = window._session  # noqa: SLF001
        assert session is not None
        retrieval = session.services.profile_retrieval
        assert retrieval is not None
        request_id = workspace.request_id
        assert request_id is not None
        assert retrieval.outcome(request_id).attempt.status is RetrievalAttemptStatus.CANCELLED
        with pytest.raises(ValueError, match="unavailable"):
            panel.request_operation_action(key, "cancel")
    finally:
        window.close()


def test_finished_search_shows_ranked_candidates_and_completes_its_queue_row(
    tmp_path: Path,
) -> None:
    window, _composition, background = _open_window(_seeded_project(tmp_path / "finish"))
    try:
        workspace = _matching(window)
        workspace.start_search()
        key = f"retrieval:{workspace.request_id}"

        background.finish(key)

        table = workspace.findChild(QTableWidget, "matching.candidates")
        assert table is not None
        assert [_cell_text(table, row, 0) for row in range(table.rowCount())] == [
            tr(
                "matching_workspace.candidate_title_value0_value1_value2",
                value0=1,
                value1="ref-vessel",
                value2=EntityId("ref-vessel"),
            ),
            tr(
                "matching_workspace.candidate_title_value0_value1_value2",
                value0=2,
                value1="ref-bowl",
                value2=EntityId("ref-bowl"),
            ),
        ]
        panel = window._operations  # noqa: SLF001
        assert _row_text(panel, key).endswith(tr("shell.main_window.completed"))
        assert _queue_button(panel, f"operation.{key}.cancel") is None
    finally:
        window.close()


def test_closing_over_a_search_loses_the_attempt_and_reopening_says_so(tmp_path: Path) -> None:
    root = _seeded_project(tmp_path / "reopen")
    window, composition, background = _open_window(root)
    asked: list[ProjectCloseGuardPresentation] = []
    try:
        workspace = _matching(window)
        workspace.start_search()
        key = f"retrieval:{workspace.request_id}"
        request_id = workspace.request_id
        assert request_id is not None
        session = window._session  # noqa: SLF001
        assert session is not None
        retrieval = session.services.profile_retrieval
        assert retrieval is not None
        attempt_id = retrieval.outcome(request_id).attempt.id
        composition.close_guard_decider = lambda presentation: (
            asked.append(presentation) or ProjectCloseChoice.RETURN_TO_PROJECT
        )

        assert window.close_project() is False

        (row,) = asked[0].operations
        assert row.operation_id == key
        assert row.loss is OperationLoss.WHOLE_ATTEMPT
        assert row.rule == tr("shell.close_guard.rule.end_without_result")
        assert (
            row.label
            == f"{tr('shell.close_guard.operation_kind.profile_retrieval')} · {TARGET_NAME}"
        )
        composition.close_guard_decider = lambda _presentation: ProjectCloseChoice.CLOSE_NOW

        assert window.close_project() is True

        assert background.cancelled == [key]
        assert window._operation_queue_views == {}  # noqa: SLF001

        window.open_project_at(root)

        session = window._session  # noqa: SLF001
        assert session is not None
        retrieval = session.services.profile_retrieval
        assert retrieval is not None
        assert retrieval.outcome(request_id).attempt.status is RetrievalAttemptStatus.INTERRUPTED
        panel = window._operations  # noqa: SLF001
        # One row for the attempt: the queue was emptied when its project closed.
        assert _queue_ids(panel) == [f"interrupted:profile_retrieval:{attempt_id}"]
        assert _row_text(panel, f"interrupted:profile_retrieval:{attempt_id}") == (
            f"{tr('shell.recovery.profile_retrieval')} {request_id}"
            f" · {tr('shell.recovery.interrupted')} · {tr('shell.recovery.retry_from_scratch')}"
        )
        # Nothing resumes: the reopened workspace starts at its setup screen.
        reopened = _matching(window)
        assert reopened is not workspace
        assert reopened.request_id is None
        assert reopened.active_operations() == ()
    finally:
        composition.close_guard_decider = lambda _presentation: ProjectCloseChoice.CLOSE_NOW
        window.close()


def test_profile_accepted_while_matching_is_open_becomes_a_target(tmp_path: Path) -> None:
    root = tmp_path / "late-target"
    ProjectBootstrapper().create(root, "Late")
    window, _composition, _background = _open_window(root)
    try:
        workspace = _matching(window)
        no_targets = workspace.findChild(QLabel, "matching.no_targets")
        assert no_targets is not None and not no_targets.isHidden()
        connection = ProjectBootstrapper().open(root).database.connect()
        try:
            source, observed, decision = accepted_target(connection)
            AcceptedProfileLibraryService(
                SQLiteProfileLibraryRepository(connection)
            ).register_accepted(observed, decision, source.id, "Late vessel")
        finally:
            connection.close()

        # What the review workspace's change signal triggers in the shell.
        window._refresh_project_entities()  # noqa: SLF001

        assert workspace.selected_target_id == observed.id
        assert no_targets.isHidden()
    finally:
        window.close()


def test_a_profile_linked_in_the_library_reaches_an_open_matching_workspace(
    tmp_path: Path,
) -> None:
    window, _composition, background = _open_window(_seeded_project(tmp_path / "linked"))
    try:
        matching = _matching(window)
        two = tr("matching_workspace.corpus_total_value0", value0=2)
        assert two in matching.corpus_summary.text()

        window.activate_workspace("profile-library")
        library = window._workspace_host.active_root_widget  # noqa: SLF001
        assert isinstance(library, ProfileLibraryWorkspace)
        library.link_selected_to_corpus(ORIGIN)
        window.activate_workspace("matching")

        # The same workspace learned about the corpus without being recreated.
        assert window._workspace_host.active_root_widget is matching  # noqa: SLF001
        three = tr("matching_workspace.corpus_total_value0", value0=3)
        assert three in matching.corpus_summary.text()
        assert matching.namespace_combo.findData("doi:10.0000/example") >= 0
        matching.start_search()
        request_id = matching.request_id
        assert request_id is not None
        background.finish(f"retrieval:{request_id}")

        table = matching.findChild(QTableWidget, "matching.candidates")
        assert table is not None
        assert table.rowCount() == 3
    finally:
        window.close()


def test_closing_a_project_empties_the_queue_and_reopening_lists_only_recovery(
    tmp_path: Path,
) -> None:
    root = _seeded_project(tmp_path / "queue")
    window, _composition, background = _open_window(root)
    try:
        workspace = _matching(window)
        workspace.start_search()
        request_id = workspace.request_id
        assert request_id is not None
        background.finish(f"retrieval:{request_id}")
        panel = window._operations  # noqa: SLF001
        assert _queue_ids(panel) == [f"retrieval:{request_id}"]
        # Warnings, their technical details and results belong to the same project.
        panel.add_warning_with_details(
            "Project requires attention", technical_details="ValueError: example"
        )
        panel.upsert_result(ResultPresentation(f"retrieval:{request_id}", "Search", "persisted"))

        assert window.close_project() is True

        # With no project open there is nothing left of the closed one to act on or read.
        labels = panel._tab_labels()  # noqa: SLF001
        for name in panel.TABS:
            rows = panel._lists[name]  # noqa: SLF001
            assert rows.count() == 1, name
            assert rows.item(0).text() == tr(
                "shell.panels.no_value0_yet", value0=labels[name].lower()
            )

        window.open_project_at(root)

        # A finished search is history inside the project, not an interrupted attempt.
        assert _queue_ids(panel) == []
    finally:
        window.close()


def test_switching_projects_shows_only_the_new_projects_queue(tmp_path: Path) -> None:
    second = ProjectBootstrapper().create(tmp_path / "second", "Second")
    window, _composition, background = _open_window(_seeded_project(tmp_path / "first"))
    try:
        workspace = _matching(window)
        workspace.start_search()
        request_id = workspace.request_id
        assert request_id is not None
        background.finish(f"retrieval:{request_id}")
        panel = window._operations  # noqa: SLF001
        assert _queue_ids(panel) == [f"retrieval:{request_id}"]

        window.open_project_at(second.root)

        assert _queue_ids(panel) == []
    finally:
        window.close()


def _started_fit(window: ReconstellateMainWindow, background: HoldingRunner) -> str:
    """Compare the best candidate of a finished search in the window; returns the fit's key."""
    workspace = _matching(window)
    workspace.start_search()
    request_id = workspace.request_id
    assert request_id is not None
    background.finish(f"retrieval:{request_id}")
    table = workspace.findChild(QTableWidget, "matching.candidates")
    assert table is not None and table.rowCount() == 2
    table.selectRow(0)
    workspace.compare_selected_candidate()
    fit_request_id = workspace.fit_request_id
    assert fit_request_id is not None
    return f"fit:{fit_request_id}"


FIT_LABEL = tr(
    "matching_fit.operation_label_value0_value1", value0=TARGET_NAME, value1="ref-vessel"
)


def test_default_project_bundle_compares_a_candidate_exactly(tmp_path: Path) -> None:
    composition = ApplicationComposition.create_default()
    session = composition.session_factory.create()
    try:
        session.open_project(_seeded_project(tmp_path / "bundle-fit"))
        services = session.services
        search = services.candidate_search
        retrieval = services.profile_retrieval
        fit = services.candidate_fit
        fitting = services.profile_fitting
        assert search is not None and retrieval is not None
        assert fit is not None and fitting is not None
        (item,) = services.profile_library.query()
        started = search.start(
            item.metadata.profile_id, idempotency_key="composed-search", actor_id="researcher"
        )
        (best, _second) = retrieval.complete(
            started.prepared, retrieval.execute(started.prepared)
        ).candidates

        prepared = fit.start(best.id, actor_id="researcher")

        assert prepared.result is None
        assert prepared.attempt.status is FitAttemptStatus.RUNNING
        # The comparison states the tolerance it counts the residual in: two millimetres.
        assert [(item.name, item.value) for item in prepared.request.parameters] == [
            ("residual_tolerance", 2.0)
        ]
        result = fitting.complete(prepared, fitting.execute(prepared))
        assert result.attempt.status is FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES
        # The search keeps several places of its own: nothing is ranked twice or dropped.
        ranks = [alternative.rank for alternative in result.alternatives]
        assert len(ranks) >= 2 and ranks == list(range(1, len(ranks) + 1))
    finally:
        session.close()


def test_fit_is_one_queue_row_and_its_cancel_returns_to_the_workspace(
    tmp_path: Path,
) -> None:
    window, _composition, background = _open_window(_seeded_project(tmp_path / "fit-cancel"))
    try:
        key = _started_fit(window, background)
        assert key in background.pending
        workspace = _matching(window)
        (active,) = workspace.active_operations()
        assert active.kind == "profile_fit"
        panel = window._operations  # noqa: SLF001
        assert _row_text(panel, key) == f"{FIT_LABEL} · {tr('shell.main_window.running')}"
        cancel = _queue_button(panel, f"operation.{key}.cancel")
        assert cancel is not None

        cancel.click()

        assert background.cancelled == [key]
        assert workspace.active_operations() == ()
        assert _row_text(panel, key).endswith(tr("shell.main_window.cancelled"))
        assert _queue_button(panel, f"operation.{key}.cancel") is None
        # The attempt is closed now, not when the worker would have ended.
        session = window._session  # noqa: SLF001
        assert session is not None
        fitting = session.services.profile_fitting
        assert fitting is not None
        request_id = workspace.fit_request_id
        assert request_id is not None
        assert fitting.outcome(request_id).attempt.status is FitAttemptStatus.CANCELLED
    finally:
        window.close()


def test_closing_over_a_fit_loses_the_attempt_and_reopening_says_so(tmp_path: Path) -> None:
    root = _seeded_project(tmp_path / "fit-reopen")
    window, composition, background = _open_window(root)
    asked: list[ProjectCloseGuardPresentation] = []
    try:
        key = _started_fit(window, background)
        workspace = _matching(window)
        request_id = workspace.fit_request_id
        assert request_id is not None
        session = window._session  # noqa: SLF001
        assert session is not None
        fitting = session.services.profile_fitting
        assert fitting is not None
        attempt_id = fitting.outcome(request_id).attempt.id
        composition.close_guard_decider = lambda presentation: (
            asked.append(presentation) or ProjectCloseChoice.RETURN_TO_PROJECT
        )

        assert window.close_project() is False

        (row,) = asked[0].operations
        assert row.operation_id == key
        assert row.loss is OperationLoss.WHOLE_ATTEMPT
        assert row.rule == tr("shell.close_guard.rule.end_without_result")
        pair = tr("matching_fit.pair_value0_value1", value0=TARGET_NAME, value1="ref-vessel")
        assert row.label == (f"{tr('shell.close_guard.operation_kind.profile_fit')} · {pair}")
        composition.close_guard_decider = lambda _presentation: ProjectCloseChoice.CLOSE_NOW

        assert window.close_project() is True

        assert background.cancelled == [key]
        window.open_project_at(root)

        session = window._session  # noqa: SLF001
        assert session is not None
        fitting = session.services.profile_fitting
        assert fitting is not None
        assert fitting.outcome(request_id).attempt.status is FitAttemptStatus.INTERRUPTED
        panel = window._operations  # noqa: SLF001
        interrupted = f"interrupted:profile_fit:{attempt_id}"
        assert _queue_ids(panel) == [interrupted]
        assert _row_text(panel, interrupted) == (
            f"{tr('shell.recovery.profile_fit')} {request_id}"
            f" · {tr('shell.recovery.interrupted')} · {tr('shell.recovery.retry_from_scratch')}"
        )
        # Nothing resumes: the reopened workspace starts at its setup screen.
        reopened = _matching(window)
        assert reopened.fit_request_id is None
        assert reopened.active_operations() == ()
    finally:
        composition.close_guard_decider = lambda _presentation: ProjectCloseChoice.CLOSE_NOW
        window.close()
