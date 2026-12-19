from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from math import degrees
from typing import cast

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from matching_fixtures import BACKEND, Matching, reference_record
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLabel,
    QPushButton,
    QTableWidget,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import (
    ReferenceProfileRecord,
    ReferenceProfileSourceKind,
)
from reconstellate_core.profile_fitting import FitAttemptStatus, ProfileInterval
from reconstellate_core.profile_matching import RetrievalAttemptStatus
from reconstellate_core.units import LengthUnit
from reconstellate_desktop.background import (
    BackgroundTaskControl,
    BackgroundTaskProgress,
    BackgroundTaskSnapshot,
)
from reconstellate_desktop.localization import resolve_translation_key, tr
from reconstellate_desktop.matching_workspace import (
    PROFILE_RETRIEVAL_KIND,
    CandidateSearchWorkspace,
    FitPair,
    fit_detail_rows,
    present_candidates,
    present_fit,
    present_fit_refused,
)
from reconstellate_desktop.shell.panels import OperationPresentation
from reconstellate_desktop.shell.selection import SelectionContext, SelectionKind
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.library_sources import ReferenceProfileImportService
from reconstellate_services.operation_lifecycle import OperationState
from reconstellate_services.profile_fitting import (
    CandidateFitService,
    ProfileFitResult,
    ProfileFittingService,
)
from reconstellate_services.profile_fitting_backend import CalibratedPolylineIntervalFittingBackend
from reconstellate_services.profile_retrieval import (
    CandidateSearchService,
    MeanAbsoluteDescriptorScorer,
    ProfileRetrievalResult,
    ProfileRetrievalService,
)
from reconstellate_services.reference_corpus import (
    ProfileDescriptorService,
    ProfileIndexService,
)

NOT_REQUESTED = tr("matching_workspace.not_requested")
CURVE = tr("matching_fit.channel.profile_curve")


class HoldingRunner:
    """Background runner whose jobs wait for the test; a cancelled job can still finish."""

    def __init__(self) -> None:
        self.pending: dict[str, tuple] = {}
        self.cancelled: dict[str, tuple] = {}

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
        if key in self.pending:
            self.cancelled[key] = self.pending.pop(key)

    def snapshot(self, key: str) -> BackgroundTaskSnapshot | None:
        del key
        return None

    def shutdown(self) -> None:
        return None

    def finish(self, key: str) -> None:
        self._run(self.pending.pop(key))

    def finish_cancelled(self, key: str) -> None:
        """Deliver what a real runner would drop: proves the data guard, not the runner's."""
        self._run(self.cancelled.pop(key))

    @staticmethod
    def _run(job: tuple) -> None:
        operation, succeeded, failed = job
        try:
            result = operation()
        except Exception as error:  # noqa: BLE001 - mirrors the runner's failure path
            failed(error)
        else:
            succeeded(result)


class FailingScorer(MeanAbsoluteDescriptorScorer):
    def score(self, target, reference) -> float:
        raise RuntimeError("descriptor backend unavailable")


class RecoveringFitBackend(CalibratedPolylineIntervalFittingBackend):
    """Fails while armed, so that a retry has something different to report."""

    fail = True

    def fit(self, request, target, reference):
        if self.fail:
            raise RuntimeError("exact fitting unavailable")
        return super().fit(request, target, reference)


class LockedLibrary:
    """Library with no accepted profile at all."""

    def query(self, query=None) -> tuple:
        return ()


class UndescribableIndex:
    """Index stand-in whose backend refuses every target."""

    descriptor_name = BACKEND.descriptor_name
    descriptor_version = BACKEND.descriptor_version

    def references(self) -> tuple[ReferenceProfileRecord, ...]:
        return ()

    def ensure_references(self) -> tuple:
        return ()

    def ensure_accepted(self, profile_id: EntityId):
        raise ValueError("Profile outline has no two-dimensional extent; it cannot be described")


def workspace(
    matching: Matching,
    runner: HoldingRunner,
    *,
    retrieval: ProfileRetrievalService | None = None,
    index: ProfileIndexService | None = None,
    fitting: ProfileFittingService | None = None,
) -> CandidateSearchWorkspace:
    library = AcceptedProfileLibraryService(matching.library)
    index = index or ProfileIndexService(
        matching.library, ProfileDescriptorService(matching.library), BACKEND
    )
    service = retrieval or matching.retrieval
    fitter = fitting or matching.fitting
    return CandidateSearchWorkspace(
        library,
        CandidateSearchService(service, index),
        service,
        CandidateFitService(fitter, residual_tolerance_mm=2.0),
        fitter,
        index,
        runner,
    )


def finished_search(widget: CandidateSearchWorkspace, runner: HoldingRunner) -> None:
    """Run the search to completion, so that its candidates can be compared."""
    widget.start_search()
    runner.finish(next(iter(runner.pending)))


def select_only(view: QTableWidget, row: int) -> None:
    """Select exactly one row through the model, whatever keyboard state earlier tests left."""

    selection = view.selectionModel()
    assert selection is not None
    selection.clear()
    selection.select(
        view.model().index(row, 0),
        QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
    )


def started_fit(widget: CandidateSearchWorkspace, runner: HoldingRunner, row: int = 0) -> str:
    """Compare the candidate of one table row; returns the key of the running fit."""
    select_only(table(widget), row)
    widget.compare_selected_candidate()
    return next(key for key in runner.pending if key.startswith("fit:"))


def fit_request_id(key: str) -> EntityId:
    return EntityId(key.removeprefix("fit:"))


def fit_table(widget: CandidateSearchWorkspace) -> QTableWidget:
    view = widget.findChild(QTableWidget, "matching.fit.alternatives")
    assert view is not None
    return view


def fit_headline(widget: CandidateSearchWorkspace) -> str:
    label = widget.findChild(QLabel, "matching.fit.state")
    assert label is not None
    return label.text()


def fit_detail(widget: CandidateSearchWorkspace) -> str:
    label = widget.findChild(QLabel, "matching.fit.detail")
    assert label is not None
    return label.text()


def fit_row_text(view: QTableWidget, row: int, column: int) -> str:
    item = view.item(row, column)
    assert item is not None
    return item.text()


def fit_details(widget: CandidateSearchWorkspace) -> dict[str, str]:
    """The inspector of the selected alternative: its rows by label."""
    view = widget.findChild(QTableWidget, "matching.fit.details")
    assert view is not None
    rows = {}
    for row in range(view.rowCount()):
        name, value = view.item(row, 0), view.item(row, 1)
        assert name is not None and value is not None
        rows[name.text()] = value.text()
    return rows


def millimetres(value: float) -> str:
    return tr("matching_fit.value_unit_value0_value1", value0=f"{value:.2f}", value1="mm")


def percent_text(interval: ProfileInterval) -> str:
    """The screen's wording for one interval of a curve, rounded as the screen rounds it."""
    return tr(
        "matching_fit.percent_value0_value1",
        value0=f"{100.0 * interval.start:.0f}",
        value1=f"{100.0 * interval.end:.0f}",
    )


def vessel_pair(matching: Matching) -> FitPair:
    return FitPair(matching.target_name, "ref-vessel", "mm")


def references_of(matching: Matching) -> dict[EntityId, ReferenceProfileRecord]:
    return {record.id: record for record in matching.index.references()}


def headline(widget: CandidateSearchWorkspace) -> str:
    label = widget.findChild(QLabel, "matching.state")
    assert label is not None
    return label.text()


def detail(widget: CandidateSearchWorkspace) -> str:
    label = widget.findChild(QLabel, "matching.detail")
    assert label is not None
    return label.text()


def table(widget: CandidateSearchWorkspace) -> QTableWidget:
    view = widget.findChild(QTableWidget, "matching.candidates")
    assert view is not None
    return view


def request_of(widget: CandidateSearchWorkspace) -> EntityId:
    """The request of the search this workspace shows; it must have started one."""

    request_id = widget.request_id
    assert request_id is not None
    return request_id


def cell_text(view: QTableWidget, row: int, column: int) -> str:
    item = view.item(row, column)
    assert item is not None
    return item.text()


def header_text(view: QTableWidget, column: int) -> str:
    item = view.horizontalHeaderItem(column)
    assert item is not None
    return item.text()


def test_candidate_rows_keep_every_component_separate() -> None:
    matching = Matching()
    try:
        result = matching.retrieval.run(matching.request())
        references = references_of(matching)

        presented = present_candidates(result, references)

        assert presented.status is RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES
        assert presented.headline == tr("matching_workspace.completed_value0", value0=2)
        assert presented.detail == tr(
            "matching_workspace.attempt_value0_value1_value2",
            value0=result.attempt.id,
            value1="completed_with_candidates",
            value2=result.attempt.correlation_id,
        )
        assert presented.context_requested is False
        assert [row.rank for row in presented.rows] == [1, 2]
        first = presented.rows[0]
        record = references[first.reference_id]
        assert first.title == tr(
            "matching_workspace.candidate_title_value0_value1_value2",
            value0=1,
            value1=record.display_name,
            value2=first.reference_id,
        )
        assert first.source == tr(
            "matching_workspace.candidate_source_value0_value1",
            value0=record.source_citation,
            value1=record.source_namespace,
        )
        geometry = next(
            item.score for item in result.candidates[0].components if item.name == "geometry"
        )
        assert [(cell.name, cell.text) for cell in first.scores] == [
            ("chronology", NOT_REQUESTED),
            ("culture", NOT_REQUESTED),
            ("geography", NOT_REQUESTED),
            ("geometry", f"{geometry:.2f}"),
        ]
        # The overall score is its own value for every candidate, next to its components.
        assert [(row.rank, row.overall) for row in presented.rows] == [
            (candidate.rank, f"{candidate.overall_score:.2f}") for candidate in result.candidates
        ]
    finally:
        matching.close()


def test_context_verdicts_are_shown_per_component_when_a_context_was_requested() -> None:
    matching = Matching()
    try:
        result = matching.retrieval.run(matching.request())
        best = result.candidates[0]
        scored = replace(
            best,
            components=tuple(
                replace(
                    component,
                    score={"culture": 1.0, "chronology": 0.0}.get(component.name, component.score),
                )
                for component in best.components
            ),
        )

        presented = present_candidates(
            ProfileRetrievalResult(result.request, result.attempt, (scored,)),
            references_of(matching),
        )

        assert presented.context_requested is True
        assert [(cell.name, cell.text) for cell in presented.rows[0].scores] == [
            ("chronology", tr("matching_workspace.time_apart")),
            ("culture", tr("matching_workspace.culture_matches")),
            ("geography", NOT_REQUESTED),
            (
                "geometry",
                f"{next(item.score for item in scored.components if item.name == 'geometry'):.2f}",
            ),
        ]
    finally:
        matching.close()


def test_every_attempt_state_is_named_and_a_failure_names_its_code() -> None:
    matching = Matching()
    try:
        references = references_of(matching)

        failed = ProfileRetrievalService(
            matching.repository, matching.corpus, scorer=FailingScorer()
        )
        failure = failed.run(matching.request())
        shown = present_candidates(failure, references)
        assert shown.status is RetrievalAttemptStatus.FAILED
        assert shown.headline == tr("matching_workspace.failed")
        assert shown.detail == tr(
            "matching_workspace.failed_detail_value0_value1_value2_value3",
            value0="RuntimeError",
            value1="descriptor backend unavailable",
            value2=failure.attempt.id,
            value3=failure.attempt.correlation_id,
        )
        assert shown.rows == ()

        prepared = matching.retrieval.prepare(matching.request())
        cancelled = matching.retrieval.cancel(prepared.request.id)
        assert present_candidates(cancelled, references).headline == tr(
            "matching_workspace.cancelled"
        )

        empty = matching.retrieval.run(matching.request(source_namespaces=("missing-corpus",)))
        assert present_candidates(empty, references).headline == tr(
            "matching_workspace.no_candidates"
        )

        running = matching.retrieval.prepare(matching.request())
        interrupted = matching.retrieval.interrupt(running.request.id)
        assert present_candidates(
            ProfileRetrievalResult(
                running.request,
                interrupted,
                (),
            ),
            references,
        ).headline == tr("matching_workspace.interrupted")
    finally:
        matching.close()


def test_search_runs_in_the_background_and_lists_ranked_candidates() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    rows: list[OperationPresentation] = []
    widget.operation_changed.connect(rows.append)
    try:
        target = widget.findChild(QComboBox, "matching.target")
        assert target is not None and target.count() == 1
        assert table(widget).rowCount() == 0

        widget.start_search()

        (active,) = widget.active_operations()
        assert active.kind == PROFILE_RETRIEVAL_KIND
        assert active.state is OperationState.RUNNING
        # The owner is what the close guard shows the researcher.
        assert active.owner == matching.target_name
        (running,) = rows
        assert running.id == active.operation_id
        assert running.label == tr(
            "matching_workspace.operation_label_value0", value0=matching.target_name
        )
        assert running.status == tr("shell.main_window.running") and running.actions == ("cancel",)
        assert table(widget).rowCount() == 0  # nothing is shown before the worker is done
        assert widget.findChild(QPushButton, "matching.cancel") is not None

        runner.finish(active.operation_id)

        assert widget.active_operations() == ()
        assert rows[-1].status == tr("shell.main_window.completed") and rows[-1].actions == ()
        result = matching.retrieval.outcome(request_of(widget))
        shown = present_candidates(result, references_of(matching))
        view = table(widget)
        assert view.rowCount() == 2
        assert [cell_text(view, row, 0) for row in range(2)] == [item.title for item in shown.rows]
        assert [header_text(view, column) for column in range(view.columnCount())] == [
            tr("matching_workspace.column.reference"),
            tr("matching_workspace.column.source"),
            tr("matching_workspace.column.overall"),
            tr("matching_workspace.column.geometry"),
        ]
        assert headline(widget) == tr("matching_workspace.completed_value0", value0=2)
        # A finished search is not retried: the researcher starts a new one from the setup.
        retry = widget.findChild(QPushButton, "matching.retry")
        back = widget.findChild(QPushButton, "matching.back")
        assert retry is not None and retry.isHidden()
        assert back is not None and not back.isHidden()
    finally:
        widget.deleteLater()
        matching.close()


def test_cancel_keeps_the_search_cancelled_even_when_the_worker_finishes_late() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    rows: list[OperationPresentation] = []
    widget.operation_changed.connect(rows.append)
    try:
        widget.start_search()
        (active,) = widget.active_operations()

        widget.cancel_search()

        assert widget.active_operations() == ()
        assert list(runner.cancelled) == [active.operation_id]
        assert headline(widget) == tr("matching_workspace.cancelled")
        retry = widget.findChild(QPushButton, "matching.retry")
        assert retry is not None and not retry.isHidden() and retry.isEnabled()
        # The queue row names the outcome and stops offering the cancel.
        assert rows[-1] == OperationPresentation(
            active.operation_id,
            tr("matching_workspace.operation_label_value0", value0=matching.target_name),
            tr("shell.main_window.cancelled"),
        )

        runner.finish_cancelled(active.operation_id)

        assert headline(widget) == tr("matching_workspace.cancelled")
        assert table(widget).rowCount() == 0
        outcome = matching.retrieval.outcome(request_of(widget))
        assert outcome.attempt.status is RetrievalAttemptStatus.CANCELLED
        assert outcome.candidates == ()
    finally:
        widget.deleteLater()
        matching.close()


def test_worker_failure_names_its_code_and_a_new_search_can_be_started() -> None:
    matching = Matching()
    runner = HoldingRunner()
    failing = ProfileRetrievalService(matching.repository, matching.corpus, scorer=FailingScorer())
    widget = workspace(matching, runner, retrieval=failing)
    rows: list[OperationPresentation] = []
    widget.operation_changed.connect(rows.append)
    try:
        widget.start_search()
        (active,) = widget.active_operations()
        runner.finish(active.operation_id)

        assert widget.active_operations() == ()
        assert headline(widget) == tr("matching_workspace.failed")
        # The queue row names the failure and stops offering the cancel.
        assert rows[-1] == OperationPresentation(
            active.operation_id,
            tr("matching_workspace.operation_label_value0", value0=matching.target_name),
            tr("shell.main_window.failed"),
        )
        assert "RuntimeError" in detail(widget) and "descriptor backend unavailable" in detail(
            widget
        )
        retry = widget.findChild(QPushButton, "matching.retry")
        assert retry is not None and not retry.isHidden() and retry.isEnabled()

        widget.start_search()

        assert widget.active_operations() != ()
        assert widget.request_id != active.operation_id.removeprefix("retrieval:")
    finally:
        widget.deleteLater()
        matching.close()


def test_a_target_that_cannot_be_described_is_reported_and_nothing_is_started() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner, index=cast(ProfileIndexService, UndescribableIndex()))
    try:
        widget.start_search()

        assert widget.active_operations() == () and runner.pending == {}
        assert widget.request_id is None
        assert headline(widget) == tr("matching_workspace.not_started")
        assert detail(widget) == tr(
            "matching_workspace.not_started_detail_value0",
            value0="Profile outline has no two-dimensional extent; it cannot be described",
        )
        run = widget.findChild(QPushButton, "matching.run")
        assert run is not None and run.isEnabled()
    finally:
        widget.deleteLater()
        matching.close()


def test_a_selected_library_profile_becomes_the_target_and_teardown_ends_its_queue_row() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    rows: list[OperationPresentation] = []
    widget.operation_changed.connect(rows.append)
    try:
        widget.apply_selection(
            SelectionContext(
                EntityId("project-1"),
                SelectionKind.PROFILE,
                (matching.target.id,),
                matching.target.id,
                "library",
            )
        )
        target = widget.findChild(QComboBox, "matching.target")
        assert target is not None and target.currentData() == matching.target.id

        widget.start_search()
        (active,) = widget.active_operations()

        widget.teardown_project()

        assert widget.active_operations() == ()
        assert list(runner.cancelled) == [active.operation_id]
        # The queue row stops offering a cancel that nobody is left to handle.
        interrupted = OperationPresentation(
            active.operation_id,
            tr("matching_workspace.operation_label_value0", value0=matching.target_name),
            tr("shell.recovery.interrupted"),
        )
        assert rows[-1] == interrupted
        # A worker that ends after the project closed changes nothing.
        runner.finish_cancelled(active.operation_id)

        assert rows[-1] == interrupted
        # Closing the project does not rewrite history: the attempt stays running until the
        # next opening closes it as interrupted.
        assert (
            matching.retrieval.outcome(request_of(widget)).attempt.status
            is RetrievalAttemptStatus.RUNNING
        )
    finally:
        widget.deleteLater()
        matching.close()


def test_without_an_accepted_profile_the_search_cannot_start() -> None:
    matching = Matching()
    runner = HoldingRunner()
    index = ProfileIndexService(
        matching.library, ProfileDescriptorService(matching.library), BACKEND
    )
    widget = CandidateSearchWorkspace(
        cast(AcceptedProfileLibraryService, LockedLibrary()),
        CandidateSearchService(matching.retrieval, index),
        matching.retrieval,
        CandidateFitService(matching.fitting, residual_tolerance_mm=2.0),
        matching.fitting,
        index,
        runner,
    )
    try:
        run = widget.findChild(QPushButton, "matching.run")
        assert run is not None and not run.isEnabled()
        widget.start_search()
        assert widget.active_operations() == () and runner.pending == {}
    finally:
        widget.deleteLater()
        matching.close()


def test_a_reference_that_cannot_be_described_is_named_and_left_out() -> None:
    matching = Matching()
    runner = HoldingRunner()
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
    widget = workspace(matching, runner)
    try:
        notice = widget.findChild(QLabel, "matching.unindexed")
        assert notice is not None and notice.isHidden()

        widget.start_search()
        (active,) = widget.active_operations()
        runner.finish(active.operation_id)

        # An empty or short result can now be read: one reference never took part.
        assert not notice.isHidden()
        assert notice.text() == tr(
            "matching_workspace.unindexed_value0_value1", value0=1, value1="ref-line"
        )
        assert "no two-dimensional extent" in notice.toolTip()
        assert table(widget).rowCount() == 2
    finally:
        widget.deleteLater()
        matching.close()


def _import(matching: Matching, record: ReferenceProfileRecord) -> None:
    ReferenceProfileImportService(matching.library).import_profile(
        record.reference,
        display_name=record.display_name,
        source_kind=record.source_kind,
        source_namespace=record.source_namespace,
        source_record_id=record.source_record_id,
        source_citation=record.source_citation,
        origin_fingerprint=record.origin_fingerprint,
        licence_statement=record.licence_statement,
        importer_id="test",
        importer_version="1",
    )


def test_compare_precisely_fits_the_selected_candidate_and_shows_its_values() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    rows: list[OperationPresentation] = []
    widget.operation_changed.connect(rows.append)
    try:
        finished_search(widget, runner)
        widget.compare_selected_candidate()
        assert runner.pending == {}  # no candidate selected: nothing is compared
        candidates = table(widget)
        compare = widget.findChild(QPushButton, "matching.compare")
        assert compare is not None and not compare.isEnabled()  # no candidate chosen yet
        select_only(candidates, 0)
        assert compare.isEnabled()
        candidates.selectAll()
        assert not compare.isEnabled()  # one pair is compared at a time
        pair = tr(
            "matching_fit.pair_value0_value1", value0=matching.target_name, value1="ref-vessel"
        )
        label = tr(
            "matching_fit.operation_label_value0_value1",
            value0=matching.target_name,
            value1="ref-vessel",
        )

        key = started_fit(widget, runner)

        (active,) = widget.active_operations()
        assert active.kind == "profile_fit"
        assert active.state is OperationState.RUNNING
        # The close guard names the pair, not an id.
        assert active.owner == pair
        assert rows[-1] == OperationPresentation(
            key, label, tr("shell.main_window.running"), ("cancel",)
        )
        assert not compare.isEnabled()  # one comparison at a time
        assert fit_table(widget).rowCount() == 0  # nothing before the worker is done
        assert fit_headline(widget) == tr("matching_fit.running")
        assert not candidates.isVisibleTo(widget)
        cancel = widget.findChild(QPushButton, "matching.fit.cancel")
        back = widget.findChild(QPushButton, "matching.fit.back")
        assert cancel is not None and not cancel.isHidden()
        assert back is not None and back.isHidden()

        runner.finish(key)

        assert widget.active_operations() == ()
        assert rows[-1] == OperationPresentation(key, label, tr("shell.main_window.completed"))
        # An ended comparison offers neither its cancel nor a retry of a finished result.
        cancel = widget.findChild(QPushButton, "matching.fit.cancel")
        retry = widget.findChild(QPushButton, "matching.fit.retry")
        assert cancel is not None and cancel.isHidden()
        assert retry is not None and retry.isHidden()
        alternatives = matching.fitting.outcome(fit_request_id(key)).alternatives
        best, second = alternatives[:2]
        listed = fit_table(widget)
        assert [header_text(listed, column) for column in range(listed.columnCount())] == [
            tr("matching_fit.column.rank"),
            tr("matching_fit.column.score"),
            tr("matching_fit.column.channel"),
            tr("matching_fit.column.reference_interval"),
            tr("matching_fit.column.direction"),
            tr("matching_fit.column.rms"),
            tr("matching_fit.column.maximum"),
            tr("matching_fit.column.ties"),
        ]
        # Every placement is a row of its own. The target is a straight piece, so several
        # places tie within the uncertainty: none of them is hidden behind the best.
        places = range(len(alternatives))
        assert len(alternatives) >= 3
        assert sum(item.within_uncertainty_of_best for item in alternatives) >= 2
        assert listed.rowCount() == len(alternatives)
        assert [fit_row_text(listed, row, 0) for row in places] == [
            str(item.rank) for item in alternatives
        ]
        assert [fit_row_text(listed, row, 1) for row in places] == [
            f"{item.combined_score:.3f}" for item in alternatives
        ]
        assert [fit_row_text(listed, row, 2) for row in places] == [CURVE] * len(alternatives)
        assert [fit_row_text(listed, row, 7) for row in places] == [
            tr("matching_fit.within_uncertainty_of_best") if item.within_uncertainty_of_best else ""
            for item in alternatives
        ]
        assert fit_headline(widget) == tr("matching_fit.completed_value0", value0=len(alternatives))
        shown_pair = widget.findChild(QLabel, "matching.fit.pair")
        assert shown_pair is not None and shown_pair.text() == pair

        # The best alternative is selected, and every stored value of it can be read.
        metric = best.metrics[0]
        summary = metric.summary
        component = best.score_components[0]
        deviation = best.uncertainty.standard_deviation
        assert deviation is not None
        curve = tr("matching_fit.channel.profile_curve")
        first_details = fit_details(widget)
        assert first_details == {
            tr("matching_fit.score"): f"{best.combined_score:.3f}",
            tr("matching_fit.component_value0", value0=component.name): tr(
                "matching_fit.component_value0_value1_value2",
                value0=f"{component.score:.3f}",
                value1=f"{component.weight:.2f}",
                value2=component.explanation,
            ),
            tr("matching_fit.scale"): f"{best.transform.scale:.3f}",
            tr("matching_fit.rotation"): tr(
                "matching_fit.degrees_value0",
                value0=f"{degrees(best.transform.rotation_radians):+.1f}",
            ),
            tr("matching_fit.translation"): tr(
                "matching_fit.translation_value0_value1_value2",
                value0=f"{best.transform.translation_x:+.1f}",
                value1=f"{best.transform.translation_y:+.1f}",
                value2="mm",
            ),
            tr("matching_fit.height_direction"): resolve_translation_key(
                f"matching_fit.direction.{best.height_direction.value}"
            ),
            tr("matching_fit.reference_height_offset"): tr(
                "matching_fit.percent_value0", value0=f"{100.0 * best.reference_height_offset:.0f}"
            ),
            tr("matching_fit.intervals_value0", value0=curve): tr(
                "matching_fit.intervals_value0_value1",
                value0=percent_text(metric.target_interval),
                value1=percent_text(metric.reference_interval),
            ),
            tr("matching_fit.rms_value0", value0=curve): millimetres(summary.root_mean_square),
            tr("matching_fit.maximum_value0", value0=curve): millimetres(summary.maximum_absolute),
            tr("matching_fit.mean_value0", value0=curve): millimetres(summary.mean_absolute),
            tr("matching_fit.samples_value0", value0=curve): "32",
            tr("matching_fit.coverage_value0", value0=curve): tr(
                "matching_fit.percent_value0", value0="100"
            ),
            tr("matching_fit.tolerance"): millimetres(2.0),
            tr("matching_fit.uncertainty"): millimetres(deviation),
            tr("matching_fit.uncertainty_note"): best.uncertainty.note or "",
            tr("matching_fit.warnings"): tr("matching_fit.no_warnings"),
            tr("matching_fit.method"): tr(
                "matching_fit.method_value0_value1_value2",
                value0="profile-fitting.exact",
                value1="calibrated-polyline-interval",
                value2="1.1",
            ),
        }

        select_only(listed, 1)

        # The inspector follows the selected row: the second placement is another placement.
        second_details = fit_details(widget)
        assert second_details[tr("matching_fit.height_direction")] == resolve_translation_key(
            f"matching_fit.direction.{second.height_direction.value}"
        )
        assert (
            second_details[tr("matching_fit.translation")]
            != first_details[tr("matching_fit.translation")]
        )

        back.click()

        assert candidates.isVisibleTo(widget)
        assert table(widget).rowCount() == 2
    finally:
        widget.deleteLater()
        matching.close()


def test_cancel_keeps_the_fit_cancelled_even_when_the_worker_finishes_late() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    rows: list[OperationPresentation] = []
    widget.operation_changed.connect(rows.append)
    try:
        finished_search(widget, runner)
        key = started_fit(widget, runner)

        widget.cancel_fit()

        assert widget.active_operations() == ()
        assert list(runner.cancelled) == [key]
        assert fit_headline(widget) == tr("matching_fit.cancelled")
        retry = widget.findChild(QPushButton, "matching.fit.retry")
        assert retry is not None and not retry.isHidden() and retry.isEnabled()
        # The queue row names the outcome and stops offering the cancel.
        assert rows[-1].id == key
        assert rows[-1].status == tr("shell.main_window.cancelled") and rows[-1].actions == ()

        runner.finish_cancelled(key)

        assert fit_headline(widget) == tr("matching_fit.cancelled")
        assert fit_table(widget).rowCount() == 0
        outcome = matching.fitting.outcome(fit_request_id(key))
        assert outcome.attempt.status is FitAttemptStatus.CANCELLED
        assert outcome.alternatives == ()
    finally:
        widget.deleteLater()
        matching.close()


def test_the_queue_cancels_the_operation_it_names() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    try:
        finished_search(widget, runner)
        key = started_fit(widget, runner)

        assert widget.cancel_operation(f"retrieval:{EntityId.new()}") is False
        assert widget.cancel_operation(key) is True

        assert widget.active_operations() == ()
        assert list(runner.cancelled) == [key]
        assert matching.fitting.outcome(fit_request_id(key)).attempt.status is (
            FitAttemptStatus.CANCELLED
        )

        # A search launched afterwards is cancelled by its own row, not by the fit's.
        widget.show_setup()
        widget.start_search()
        search_key = next(iter(runner.pending))
        assert widget.cancel_operation(key) is False
        assert widget.active_operations() != ()
        assert widget.cancel_operation(search_key) is True
        assert matching.retrieval.outcome(request_of(widget)).attempt.status is (
            RetrievalAttemptStatus.CANCELLED
        )
    finally:
        widget.deleteLater()
        matching.close()


def test_a_failed_fit_names_its_code_and_a_retry_starts_a_new_attempt() -> None:
    matching = Matching()
    runner = HoldingRunner()
    backend = RecoveringFitBackend()
    widget = workspace(
        matching, runner, fitting=ProfileFittingService(matching.repository, backend)
    )
    rows: list[OperationPresentation] = []
    widget.operation_changed.connect(rows.append)
    try:
        finished_search(widget, runner)
        key = started_fit(widget, runner)
        runner.finish(key)

        assert widget.active_operations() == ()
        assert fit_headline(widget) == tr("matching_fit.failed")
        assert "RuntimeError" in fit_detail(widget)
        assert "exact fitting unavailable" in fit_detail(widget)
        assert rows[-1].id == key
        assert rows[-1].status == tr("shell.main_window.failed") and rows[-1].actions == ()
        failed = matching.fitting.outcome(fit_request_id(key)).attempt

        backend.fail = False
        retry = widget.findChild(QPushButton, "matching.fit.retry")
        assert retry is not None and not retry.isHidden()
        retry.click()

        (again,) = widget.active_operations()
        assert again.operation_id == key  # the same comparison, not a second request
        assert fit_headline(widget) == tr("matching_fit.running")
        runner.finish(key)

        recovered = matching.fitting.outcome(fit_request_id(key))
        assert recovered.attempt.status is FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES
        assert fit_headline(widget) == tr(
            "matching_fit.completed_value0", value0=len(recovered.alternatives)
        )
        # The failed attempt stays in history next to the one that recovered.
        assert [(item.id, item.status) for item in matching.repository.list_fit_attempts()] == [
            (failed.id, FitAttemptStatus.FAILED),
            (recovered.attempt.id, FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES),
        ]
    finally:
        widget.deleteLater()
        matching.close()


def test_asking_for_the_same_comparison_again_shows_its_result_without_a_new_job() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    try:
        finished_search(widget, runner)
        key = started_fit(widget, runner)
        runner.finish(key)
        listed = fit_table(widget)
        scores = [fit_row_text(listed, row, 1) for row in range(listed.rowCount())]
        assert len(scores) >= 2

        select_only(table(widget), 0)
        widget.compare_selected_candidate()

        assert widget.active_operations() == () and runner.pending == {}
        assert fit_headline(widget) == tr("matching_fit.completed_value0", value0=len(scores))
        assert [fit_row_text(listed, row, 1) for row in range(len(scores))] == scores
        assert len(matching.repository.list_fit_attempts()) == 1
    finally:
        widget.deleteLater()
        matching.close()


def test_a_pair_in_different_units_is_refused_with_both_units_named() -> None:
    matching = Matching()
    record = reference_record(
        ((0.0, 0.0), (5.0, 0.0), (7.0, 2.0), (9.0, 4.5), (9.5, 5.0)),
        "ref-bowl-cm",
        "other-corpus",
    )
    profile = record.reference.profile
    assert profile is not None
    _import(
        matching,
        replace(
            record,
            reference=replace(
                record.reference, profile=replace(profile, unit=LengthUnit.CENTIMETRE)
            ),
        ),
    )
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    try:
        finished_search(widget, runner)
        view = table(widget)
        row = next(
            index for index in range(view.rowCount()) if "ref-bowl-cm" in cell_text(view, index, 0)
        )
        select_only(view, row)

        widget.compare_selected_candidate()

        assert widget.active_operations() == () and runner.pending == {}
        assert fit_headline(widget) == tr("matching_fit.not_started")
        assert fit_detail(widget) == tr(
            "matching_fit.not_started_detail_value0",
            value0="Fit geometry uses different units: target in mm, reference in cm",
        )
        assert not table(widget).isVisibleTo(widget)
        shown_pair = widget.findChild(QLabel, "matching.fit.pair")
        assert shown_pair is not None
        assert shown_pair.text() == tr(
            "matching_fit.pair_value0_value1", value0=matching.target_name, value1="ref-bowl-cm"
        )
    finally:
        widget.deleteLater()
        matching.close()


def test_teardown_ends_the_fit_queue_row_and_a_late_result_changes_nothing() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    rows: list[OperationPresentation] = []
    widget.operation_changed.connect(rows.append)
    try:
        finished_search(widget, runner)
        key = started_fit(widget, runner)
        label = tr(
            "matching_fit.operation_label_value0_value1",
            value0=matching.target_name,
            value1="ref-vessel",
        )

        widget.teardown_project()

        assert widget.active_operations() == ()
        assert list(runner.cancelled) == [key]
        assert rows[-1] == OperationPresentation(key, label, tr("shell.recovery.interrupted"))
        runner.finish_cancelled(key)

        assert rows[-1] == OperationPresentation(key, label, tr("shell.recovery.interrupted"))
        # Closing the project does not rewrite history: the next opening closes the attempt.
        assert (
            matching.fitting.outcome(fit_request_id(key)).attempt.status is FitAttemptStatus.RUNNING
        )
    finally:
        widget.deleteLater()
        matching.close()


def test_fit_presentation_keeps_a_tied_and_a_clear_alternative_apart() -> None:
    matching = Matching()
    try:
        result = matching.fitting.run(matching.fit_request(matching.candidate()))
        best, second = result.alternatives[:2]
        assert best.within_uncertainty_of_best and second.within_uncertainty_of_best
        clear = ProfileFitResult(
            result.request,
            result.attempt,
            (best, replace(second, within_uncertainty_of_best=False)),
        )

        presented = present_fit(clear, vessel_pair(matching))

        assert presented.status is FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES
        assert presented.pair == tr(
            "matching_fit.pair_value0_value1", value0=matching.target_name, value1="ref-vessel"
        )
        assert [row.ties for row in presented.rows] == [
            tr("matching_fit.within_uncertainty_of_best"),
            "",
        ]
        empty = ProfileFitResult(
            result.request,
            replace(result.attempt, status=FitAttemptStatus.COMPLETED_NO_FIT, alternative_ids=()),
            (),
        )
        assert present_fit(empty, vessel_pair(matching)).headline == tr("matching_fit.no_fit")
        assert present_fit(empty, vessel_pair(matching)).rows == ()

        reason = "Fit geometry uses different units: target in mm, reference in cm"
        refused = present_fit_refused(ValueError(reason), vessel_pair(matching))
        assert refused.status is None and refused.rows == ()
        assert refused.pair == tr(
            "matching_fit.pair_value0_value1", value0=matching.target_name, value1="ref-vessel"
        )
        warned = replace(best, warnings=("base differs", "rim differs"))
        rows = dict(fit_detail_rows(warned, "mm"))
        assert rows[tr("matching_fit.warnings")] == "base differs; rim differs"
        # The tolerance the score is counted in is read off the comparison's own parameters.
        assert rows[tr("matching_fit.tolerance")] == millimetres(2.0)
        # A comparison stored before the score was counted in tolerances states none: no
        # value is invented for it, and the rest of its inspector stays as it was.
        earlier = replace(best, provenance=replace(best.provenance, parameters=()))
        earlier_rows = dict(fit_detail_rows(earlier, "mm"))
        assert tr("matching_fit.tolerance") not in earlier_rows
        rms_row = tr("matching_fit.rms_value0", value0=CURVE)
        assert earlier_rows[rms_row] == rows[rms_row]
        assert refused.headline == tr("matching_fit.not_started")
        assert refused.detail == tr("matching_fit.not_started_detail_value0", value0=reason)
    finally:
        matching.close()


def test_the_best_alternative_is_opened_whatever_keys_are_held() -> None:
    matching = Matching()
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    try:
        widget.show()
        finished_search(widget, runner)
        key = started_fit(widget, runner)
        # A Shift held while the fit ends: Qt then reads a row choice as a range from nowhere.
        QTest.keyClick(widget, Qt.Key.Key_W, Qt.KeyboardModifier.ShiftModifier)
        assert QApplication.keyboardModifiers() is Qt.KeyboardModifier.ShiftModifier

        runner.finish(key)

        assert QApplication.keyboardModifiers() is Qt.KeyboardModifier.ShiftModifier
        assert tr("matching_fit.score") in fit_details(widget)
    finally:
        QTest.keyRelease(widget, Qt.Key.Key_Shift, Qt.KeyboardModifier.NoModifier)
        assert QApplication.keyboardModifiers() is Qt.KeyboardModifier.NoModifier
        widget.deleteLater()
        matching.close()


def test_the_targets_own_record_is_marked_among_the_candidates() -> None:
    matching = Matching()
    own = ReferenceProfileImportService(matching.library).link_accepted(
        matching.target.id,
        display_name="Target vessel, published",
        source_kind=ReferenceProfileSourceKind.PUBLICATION,
        source_namespace="doi:10.0000/example",
        source_record_id="plate-1",
        source_citation="Example 2026, plate 1",
        licence_statement="CC BY 4.0",
    )
    runner = HoldingRunner()
    widget = workspace(matching, runner)
    try:
        finished_search(widget, runner)
        view = table(widget)
        titles = [cell_text(view, row, 0) for row in range(view.rowCount())]

        # The target is in the corpus: it ranks first, and the row says why.
        assert titles[0] == tr(
            "matching_workspace.candidate_title_own_value0_value1_value2",
            value0=1,
            value1="Target vessel, published",
            value2=own.id,
        )
        assert len(titles) == 3
        assert all("own record" not in title for title in titles[1:])
    finally:
        widget.deleteLater()
        matching.close()
