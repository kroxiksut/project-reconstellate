"""Qt workspace for candidate retrieval and exact comparison.

The researcher sets up a search, reads its candidates and compares one of them exactly
with the target. Every value comes from application services. The workspace never ranks
a candidate, never fits a pair, never decides what a candidate means and never writes a
match hypothesis.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from math import degrees
from typing import cast
from uuid import uuid4

from PySide6.QtCore import QItemSelectionModel, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import ReferenceProfileRecord
from reconstellate_core.profile_fitting import (
    FitAttemptStatus,
    ProfileFitAlternative,
    ProfileFitRequest,
    ProfileHeightDirection,
    ProfileInterval,
    ResidualChannel,
    SurfaceFitMetrics,
)
from reconstellate_core.profile_matching import (
    ProfileRetrievalCandidate,
    ProfileRetrievalRequest,
    RetrievalAttemptStatus,
    RetrievalScoreComponent,
)
from reconstellate_services.accepted_profile_library import (
    AcceptedProfileLibraryService,
    ProfileLibraryItem,
)
from reconstellate_services.operation_lifecycle import ActiveOperation, OperationState
from reconstellate_services.profile_fitting import (
    CandidateFitService,
    PreparedProfileFit,
    ProfileFitResult,
    ProfileFittingService,
)
from reconstellate_services.profile_retrieval import (
    CandidateSearchService,
    ProfileRetrievalResult,
    ProfileRetrievalService,
)
from reconstellate_services.reference_corpus import IndexedReference, ProfileIndexService

from reconstellate_desktop.background import BackgroundRunner
from reconstellate_desktop.localization import resolve_translation_key, tr
from reconstellate_desktop.shell.panels import OperationPresentation
from reconstellate_desktop.shell.selection import SelectionContext, SelectionKind

PROFILE_RETRIEVAL_KIND = "profile_retrieval"
PROFILE_FIT_KIND = "profile_fit"
_OPERATION_PREFIX = "retrieval:"
_FIT_PREFIX = "fit:"
_SETUP_PAGE, _RESULTS_PAGE, _COMPARISON_PAGE = 0, 1, 2

_FIXED_COLUMNS = (
    "matching_workspace.column.reference",
    "matching_workspace.column.source",
    "matching_workspace.column.overall",
)
# Component columns follow the reading order of the screen, not the stored alphabetical one.
_COMPONENT_COLUMNS = (
    ("geometry", "matching_workspace.column.geometry"),
    ("culture", "matching_workspace.column.culture"),
    ("chronology", "matching_workspace.column.time"),
    ("geography", "matching_workspace.column.distance"),
)
_CONTEXT_COMPONENTS = frozenset({"culture", "chronology", "geography"})
# An attempt in one of these states offers to start the search again.
_RETRYABLE = frozenset(
    {
        RetrievalAttemptStatus.FAILED,
        RetrievalAttemptStatus.CANCELLED,
        RetrievalAttemptStatus.INTERRUPTED,
    }
)
_VERDICTS = {
    "culture": ("matching_workspace.culture_matches", "matching_workspace.culture_differs"),
    "chronology": ("matching_workspace.time_overlaps", "matching_workspace.time_apart"),
    "geography": ("matching_workspace.distance_within", "matching_workspace.distance_outside"),
}
# An exact fit in one of these states offers to run the comparison again.
_FIT_RETRYABLE = frozenset({FitAttemptStatus.FAILED, FitAttemptStatus.CANCELLED})
_FIT_COLUMNS = (
    ("rank", "matching_fit.column.rank"),
    ("score", "matching_fit.column.score"),
    ("channel", "matching_fit.column.channel"),
    ("reference_interval", "matching_fit.column.reference_interval"),
    ("direction", "matching_fit.column.direction"),
    ("rms", "matching_fit.column.rms"),
    ("maximum", "matching_fit.column.maximum"),
    ("ties", "matching_fit.column.ties"),
)
_DETAIL_HEADERS = ("matching_fit.details.name", "matching_fit.details.value")


@dataclass(frozen=True, slots=True)
class ScoreCell:
    """One ranking component of a candidate, already resolved to display text."""

    name: str
    text: str


@dataclass(frozen=True, slots=True)
class CandidateRow:
    rank: int
    reference_id: EntityId
    title: str
    source: str
    overall: str
    scores: tuple[ScoreCell, ...]


@dataclass(frozen=True, slots=True)
class CandidateSearchPresentation:
    """One attempt's outcome and its ranked rows; ``status`` is None when nothing started."""

    status: RetrievalAttemptStatus | None
    headline: str
    detail: str
    context_requested: bool
    rows: tuple[CandidateRow, ...]


@dataclass(frozen=True, slots=True)
class FitPair:
    """The compared pair as the researcher knows it, and the unit both are drawn in."""

    target: str
    reference: str
    unit: str


@dataclass(frozen=True, slots=True)
class FitAlternativeRow:
    """One alternative of an exact fit over one residual channel, resolved to display text."""

    rank: str
    score: str
    channel: str
    reference_interval: str
    direction: str
    rms: str
    maximum: str
    ties: str


@dataclass(frozen=True, slots=True)
class FitPresentation:
    """One exact-fit attempt's outcome and its ranked alternatives.

    ``status`` is None when the comparison was refused before an attempt existed.
    """

    status: FitAttemptStatus | None
    headline: str
    detail: str
    pair: str
    rows: tuple[FitAlternativeRow, ...]


def _score_text(component: RetrievalScoreComponent) -> str:
    if component.score is None:
        return tr("matching_workspace.not_requested")
    if component.name == "geometry":
        return f"{component.score:.2f}"
    matched, apart = _VERDICTS[component.name]
    return resolve_translation_key(matched if component.score == 1.0 else apart)


def present_candidates(
    result: ProfileRetrievalResult, references: Mapping[EntityId, ReferenceProfileRecord]
) -> CandidateSearchPresentation:
    """Project one retrieval result: every component stays a separate, inspectable value."""
    status = result.attempt.status
    attempt = result.attempt
    if status is RetrievalAttemptStatus.FAILED:
        headline = tr("matching_workspace.failed")
        detail = tr(
            "matching_workspace.failed_detail_value0_value1_value2_value3",
            value0=attempt.error_code or "",
            value1=attempt.diagnostics or "",
            value2=attempt.id,
            value3=attempt.correlation_id,
        )
    else:
        detail = tr(
            "matching_workspace.attempt_value0_value1_value2",
            value0=attempt.id,
            value1=status.value,
            value2=attempt.correlation_id,
        )
        if status is RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES:
            headline = tr("matching_workspace.completed_value0", value0=len(result.candidates))
        elif status is RetrievalAttemptStatus.COMPLETED_NO_CANDIDATES:
            headline = tr("matching_workspace.no_candidates")
        elif status is RetrievalAttemptStatus.CANCELLED:
            headline = tr("matching_workspace.cancelled")
        elif status is RetrievalAttemptStatus.INTERRUPTED:
            headline = tr("matching_workspace.interrupted")
        else:
            headline = tr("matching_workspace.running")
    rows = []
    context_requested = False
    target_id = result.request.target_profile_id
    for candidate in result.candidates:
        record = references.get(candidate.reference_profile_id)
        for component in candidate.components:
            if component.name in _CONTEXT_COMPONENTS and component.score is not None:
                context_requested = True
        rows.append(
            CandidateRow(
                rank=candidate.rank,
                reference_id=candidate.reference_profile_id,
                title=_candidate_title(candidate, record, target_id),
                source=_source_text(candidate, record),
                overall=f"{candidate.overall_score:.2f}",
                scores=tuple(
                    ScoreCell(component.name, _score_text(component))
                    for component in candidate.components
                ),
            )
        )
    return CandidateSearchPresentation(status, headline, detail, context_requested, tuple(rows))


def _candidate_title(
    candidate: ProfileRetrievalCandidate,
    record: ReferenceProfileRecord | None,
    target_id: EntityId,
) -> str:
    """The candidate's rank, name and id; the target's own record in the corpus says so.

    The corpus may hold the very profile that is being searched for. Its perfect match
    is no finding, so the row is marked rather than left to be taken for one.
    """
    name = str(candidate.reference_profile_id) if record is None else record.display_name
    if record is not None and record.reference.observed_profile_id == target_id:
        return tr(
            "matching_workspace.candidate_title_own_value0_value1_value2",
            value0=candidate.rank,
            value1=name,
            value2=candidate.reference_profile_id,
        )
    return tr(
        "matching_workspace.candidate_title_value0_value1_value2",
        value0=candidate.rank,
        value1=name,
        value2=candidate.reference_profile_id,
    )


def _source_text(
    candidate: ProfileRetrievalCandidate, record: ReferenceProfileRecord | None
) -> str:
    if record is None:
        return tr("matching_workspace.reference_unavailable")
    return tr(
        "matching_workspace.candidate_source_value0_value1",
        value0=record.source_citation,
        value1=record.source_namespace,
    )


def present_not_started(error: Exception) -> CandidateSearchPresentation:
    """The search was refused before an attempt existed; nothing was run or written."""
    return CandidateSearchPresentation(
        None,
        tr("matching_workspace.not_started"),
        tr("matching_workspace.not_started_detail_value0", value0=error),
        False,
        (),
    )


def _fit_items(
    alternatives: tuple[ProfileFitAlternative, ...],
) -> tuple[tuple[ProfileFitAlternative, SurfaceFitMetrics], ...]:
    """One table row per alternative and residual channel, in the stored order."""
    return tuple(
        (alternative, metric) for alternative in alternatives for metric in alternative.metrics
    )


def _percent(value: float) -> str:
    return f"{100.0 * value:.0f}"


def _interval_text(interval: ProfileInterval) -> str:
    return tr(
        "matching_fit.percent_value0_value1",
        value0=_percent(interval.start),
        value1=_percent(interval.end),
    )


def _measured(value: float, unit: str) -> str:
    """A physical value with its unit; the unit is data, so it is never translated."""
    text = f"{value:.2f}"
    if not unit:
        return text
    return tr("matching_fit.value_unit_value0_value1", value0=text, value1=unit)


def _channel_text(channel: ResidualChannel) -> str:
    return resolve_translation_key(f"matching_fit.channel.{channel.value}")


def _direction_text(direction: ProfileHeightDirection) -> str:
    return resolve_translation_key(f"matching_fit.direction.{direction.value}")


def _pair_text(pair: FitPair) -> str:
    return tr("matching_fit.pair_value0_value1", value0=pair.target, value1=pair.reference)


def _residual_tolerance(alternative: ProfileFitAlternative) -> float | None:
    """The length the score counts the residual in, as the comparison's request stated it.

    A comparison made before the score was counted in tolerances states none, and its
    inspector keeps the rows it was computed with.
    """
    for parameter in alternative.provenance.parameters:
        if parameter.name == "residual_tolerance" and isinstance(parameter.value, (int, float)):
            return float(parameter.value)
    return None


def fit_detail_rows(alternative: ProfileFitAlternative, unit: str) -> tuple[tuple[str, str], ...]:
    """Every stored value of one alternative as inspector rows, each under its own label."""
    transform = alternative.transform
    provenance = alternative.provenance
    uncertainty = alternative.uncertainty
    rows: list[tuple[str, str]] = [
        (tr("matching_fit.score"), f"{alternative.combined_score:.3f}"),
        *(
            (
                tr("matching_fit.component_value0", value0=component.name),
                tr(
                    "matching_fit.component_value0_value1_value2",
                    value0=(
                        tr("matching_fit.not_scored")
                        if component.score is None
                        else f"{component.score:.3f}"
                    ),
                    value1=f"{component.weight:.2f}",
                    value2=component.explanation,
                ),
            )
            for component in alternative.score_components
        ),
        (tr("matching_fit.scale"), f"{transform.scale:.3f}"),
        (
            tr("matching_fit.rotation"),
            tr("matching_fit.degrees_value0", value0=f"{degrees(transform.rotation_radians):+.1f}"),
        ),
        (
            tr("matching_fit.translation"),
            tr(
                "matching_fit.translation_value0_value1_value2",
                value0=f"{transform.translation_x:+.1f}",
                value1=f"{transform.translation_y:+.1f}",
                value2=unit,
            ),
        ),
        (tr("matching_fit.height_direction"), _direction_text(alternative.height_direction)),
        (
            tr("matching_fit.reference_height_offset"),
            tr("matching_fit.percent_value0", value0=_percent(alternative.reference_height_offset)),
        ),
    ]
    for metric in alternative.metrics:
        name = _channel_text(metric.channel)
        summary = metric.summary
        rows.extend(
            (
                (
                    tr("matching_fit.intervals_value0", value0=name),
                    tr(
                        "matching_fit.intervals_value0_value1",
                        value0=_interval_text(metric.target_interval),
                        value1=_interval_text(metric.reference_interval),
                    ),
                ),
                (
                    tr("matching_fit.rms_value0", value0=name),
                    _measured(summary.root_mean_square, unit),
                ),
                (
                    tr("matching_fit.maximum_value0", value0=name),
                    _measured(summary.maximum_absolute, unit),
                ),
                (
                    tr("matching_fit.mean_value0", value0=name),
                    _measured(summary.mean_absolute, unit),
                ),
                (tr("matching_fit.samples_value0", value0=name), str(summary.sample_count)),
                (
                    tr("matching_fit.coverage_value0", value0=name),
                    tr("matching_fit.percent_value0", value0=_percent(summary.coverage)),
                ),
            )
        )
    tolerance = _residual_tolerance(alternative)
    if tolerance is not None:
        rows.append((tr("matching_fit.tolerance"), _measured(tolerance, unit)))
    if uncertainty.standard_deviation is not None:
        rows.append(
            (tr("matching_fit.uncertainty"), _measured(uncertainty.standard_deviation, unit))
        )
    if uncertainty.confidence is not None:
        rows.append((tr("matching_fit.confidence"), f"{uncertainty.confidence:.2f}"))
    if uncertainty.note is not None:
        rows.append((tr("matching_fit.uncertainty_note"), uncertainty.note))
    rows.append(
        (
            tr("matching_fit.warnings"),
            "; ".join(alternative.warnings)
            if alternative.warnings
            else tr("matching_fit.no_warnings"),
        )
    )
    rows.append(
        (
            tr("matching_fit.method"),
            tr(
                "matching_fit.method_value0_value1_value2",
                value0=provenance.method_id,
                value1=provenance.implementation_id,
                value2=provenance.implementation_version or "",
            ),
        )
    )
    return tuple(rows)


def present_fit(result: ProfileFitResult, pair: FitPair) -> FitPresentation:
    """Project one exact-fit attempt: every alternative and channel stays visible on its own."""
    status = result.attempt.status
    attempt = result.attempt
    if status is FitAttemptStatus.FAILED:
        headline = tr("matching_fit.failed")
        detail = tr(
            "matching_fit.failed_detail_value0_value1_value2_value3",
            value0=attempt.error_code or "",
            value1=attempt.diagnostics or "",
            value2=attempt.id,
            value3=attempt.correlation_id,
        )
    else:
        detail = tr(
            "matching_fit.attempt_value0_value1_value2",
            value0=attempt.id,
            value1=status.value,
            value2=attempt.correlation_id,
        )
        if status is FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES:
            headline = tr("matching_fit.completed_value0", value0=len(result.alternatives))
        elif status is FitAttemptStatus.COMPLETED_NO_FIT:
            headline = tr("matching_fit.no_fit")
        elif status is FitAttemptStatus.CANCELLED:
            headline = tr("matching_fit.cancelled")
        else:
            headline = tr("matching_fit.running")
    rows = tuple(
        FitAlternativeRow(
            rank=str(alternative.rank),
            score=f"{alternative.combined_score:.3f}",
            channel=_channel_text(metric.channel),
            reference_interval=_interval_text(metric.reference_interval),
            direction=_direction_text(alternative.height_direction),
            rms=_measured(metric.summary.root_mean_square, pair.unit),
            maximum=_measured(metric.summary.maximum_absolute, pair.unit),
            ties=(
                tr("matching_fit.within_uncertainty_of_best")
                if alternative.within_uncertainty_of_best
                else ""
            ),
        )
        for alternative, metric in _fit_items(result.alternatives)
    )
    return FitPresentation(status, headline, detail, _pair_text(pair), rows)


def present_fit_refused(error: Exception, pair: FitPair) -> FitPresentation:
    """The comparison was refused before an attempt existed; nothing was run or written."""
    return FitPresentation(
        None,
        tr("matching_fit.not_started"),
        tr("matching_fit.not_started_detail_value0", value0=error),
        _pair_text(pair),
        (),
    )


def _terminal_status(status: RetrievalAttemptStatus | FitAttemptStatus) -> str:
    """The operations-queue wording for one ended attempt state."""
    if status.value == "failed":
        return tr("shell.main_window.failed")
    if status.value == "cancelled":
        return tr("shell.main_window.cancelled")
    if status.value == "interrupted":
        return tr("shell.recovery.interrupted")
    if status.terminal:
        return tr("shell.main_window.completed")
    return tr("shell.main_window.running")


class CandidateSearchWorkspace(QWidget):
    """Set up and run candidate retrieval for one accepted profile, then compare a candidate."""

    operation_changed = Signal(object)

    def __init__(
        self,
        library: AcceptedProfileLibraryService,
        search: CandidateSearchService,
        retrieval: ProfileRetrievalService,
        fit: CandidateFitService,
        fitting: ProfileFittingService,
        index: ProfileIndexService,
        background_runner: BackgroundRunner,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._library = library
        self._search = search
        self._retrieval = retrieval
        self._fit = fit
        self._fitting = fitting
        self._index = index
        self._background_runner = background_runner
        self._targets: dict[EntityId, ProfileLibraryItem] = {}
        self._references: dict[EntityId, ReferenceProfileRecord] = {}
        self._unindexed: tuple[IndexedReference, ...] = ()
        self._request: ProfileRetrievalRequest | None = None
        self._candidates: tuple[ProfileRetrievalCandidate, ...] = ()
        self._active_operations: dict[str, ActiveOperation] = {}
        self._operation_labels: dict[str, str] = {}
        self._fit_request: ProfileFitRequest | None = None
        self._fit_pair: FitPair | None = None
        self._fit_prepared: PreparedProfileFit | None = None
        self._fit_alternatives: tuple[ProfileFitAlternative, ...] = ()
        self._accept_job_results = True
        self._build_ui()
        self.refresh()

    @property
    def request_id(self) -> EntityId | None:
        """The request of the search this workspace shows, once one was created."""
        return None if self._request is None else self._request.id

    @property
    def fit_request_id(self) -> EntityId | None:
        """The request of the exact comparison this workspace shows, once one was created."""
        return None if self._fit_request is None else self._fit_request.id

    @property
    def selected_target_id(self) -> EntityId | None:
        value = self.target_combo.currentData()
        return value if isinstance(value, EntityId) else None

    def refresh(self, *_args) -> None:
        """Reload accepted profiles and the reference corpus from the services."""
        selected = self.selected_target_id
        self._targets = {item.metadata.profile_id: item for item in self._library.query()}
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        for profile_id, item in self._targets.items():
            label = tr(
                "matching_workspace.target_item_value0_value1",
                value0=item.metadata.display_name,
                value1=profile_id,
            )
            self.target_combo.addItem(label, profile_id)
        self.target_combo.setCurrentIndex(max(self.target_combo.findData(selected), 0))
        self.target_combo.blockSignals(False)
        self._references = {record.id: record for record in self._index.references()}
        self._replace_namespaces()
        if self._request is not None:
            self._reload_outcome()
        self._update_setup()

    def apply_selection(self, selection: SelectionContext) -> None:
        """A profile selected in the library or the navigator becomes the target."""
        if selection.kind is not SelectionKind.PROFILE:
            return
        index = self.target_combo.findData(selection.primary_id)
        if index >= 0:
            self.target_combo.setCurrentIndex(index)

    def start_search(self) -> None:
        """Index what is missing, freeze the request and hand the ranking to a worker."""
        if self._active_operations:
            return
        target = self.selected_target_id
        if target is None:
            return
        try:
            started = self._search.start(
                target,
                idempotency_key=f"candidate-search:{uuid4()}",
                actor_id="researcher",
                source_namespaces=self._selected_namespaces(),
                required_tags=self._required_tags(),
            )
        except (OSError, RuntimeError, ValueError) as error:
            self._show_not_started(error)
            return
        self._unindexed = started.unindexed
        self._references = {record.id: record for record in self._index.references()}
        self._show_unindexed()
        self._request = started.prepared.request
        prepared = started.prepared
        key = f"{_OPERATION_PREFIX}{self._request.id}"
        # The owner is what the close guard shows the researcher, so it is the name.
        self._operation_labels[key] = tr(
            "matching_workspace.operation_label_value0", value0=self._target_name(target)
        )
        if prepared.result is not None:
            self._show(prepared.result)
            self._operation_labels.pop(key, None)
            return
        self._active_operations[key] = ActiveOperation(
            key, PROFILE_RETRIEVAL_KIND, self._target_name(target), OperationState.RUNNING
        )
        self._candidates = ()
        self._fill(
            CandidateSearchPresentation(
                prepared.attempt.status,
                tr("matching_workspace.running"),
                tr(
                    "matching_workspace.attempt_value0_value1_value2",
                    value0=prepared.attempt.id,
                    value1=prepared.attempt.status.value,
                    value2=prepared.attempt.correlation_id,
                ),
                False,
                (),
            )
        )
        self._pages.setCurrentIndex(_RESULTS_PAGE)
        self._emit_operation(key, tr("shell.main_window.running"), ("cancel",))

        # The runner delivers an untyped value; the ranking is what the worker returned.
        def completed(result: object) -> None:
            candidates = cast(tuple[ProfileRetrievalCandidate, ...], result)
            self._complete(lambda: self._retrieval.complete(prepared, candidates))

        def failed(error: object) -> None:
            self._complete(lambda: self._retrieval.fail(prepared, cast(Exception, error)))

        self._background_runner.submit(
            key,
            lambda: self._retrieval.execute(prepared),
            self._settled(key, completed),
            self._settled(key, failed),
        )

    def cancel_search(self) -> None:
        """Close the running search as cancelled; a worker that finishes later changes nothing."""
        request = self._request
        if request is None:
            return
        key = f"{_OPERATION_PREFIX}{request.id}"
        if key not in self._active_operations:
            return
        self._cancel_operation(key)
        self._complete(lambda: self._retrieval.cancel(request.id))

    def compare_selected_candidate(self) -> None:
        """Compare the selected candidate exactly: the worker fits, the owner thread stores."""
        if self._active_operations:
            return
        candidate = self._selected_candidate()
        if candidate is None:
            return
        self._request_fit(
            candidate.id,
            FitPair(
                self._target_name_of_search(),
                self._reference_name(candidate.reference_profile_id),
                self._target_unit(),
            ),
        )

    def cancel_fit(self) -> None:
        """Close the running fit as cancelled; a worker that finishes later changes nothing."""
        prepared = self._fit_prepared
        if prepared is None:
            return
        key = f"{_FIT_PREFIX}{prepared.request.id}"
        if key not in self._active_operations:
            return
        self._cancel_operation(key)
        self._complete_fit(lambda: self._fitting.cancel(prepared.request.id))

    def retry_fit(self) -> None:
        """Run the shown comparison again; an attempt that ended badly stays in history."""
        request, pair = self._fit_request, self._fit_pair
        if self._active_operations or request is None or pair is None:
            return
        self._request_fit(request.retrieval_candidate_id, pair)

    def cancel_operation(self, operation_id: str) -> bool:
        """Route a cancel requested from the shell's operations queue."""
        if operation_id not in self._active_operations:
            return False
        if operation_id.startswith(_FIT_PREFIX):
            self.cancel_fit()
        else:
            self.cancel_search()
        return True

    def active_operations(self) -> tuple[ActiveOperation, ...]:
        """Searches and exact fits this workspace launched and that have not settled yet."""
        return tuple(self._active_operations.values())

    def teardown_project(self) -> None:
        """Stop delivering results before the shell closes the project storage session.

        The attempts are not rewritten here: each stays running in storage, and the next
        opening of the project closes it as interrupted. The queue rows say so and offer
        nothing, because no one is left to handle their cancel.
        """
        self._accept_job_results = False
        for key in tuple(self._active_operations):
            self._cancel_operation(key)
            self._emit_operation(key, tr("shell.recovery.interrupted"))
            self._operation_labels.pop(key, None)

    def refresh_entities(self) -> None:
        """Profiles accepted while this workspace is open must become targets here too."""

        self.refresh()

    def connect_operation_changed(self, callback: Callable[[OperationPresentation], None]) -> None:
        self.operation_changed.connect(callback)

    def show_setup(self) -> None:
        self._pages.setCurrentIndex(_SETUP_PAGE)
        self._update_setup()

    def show_results(self) -> None:
        """Leave the comparison and return to the candidates of the search."""
        self._pages.setCurrentIndex(_RESULTS_PAGE)
        self._update_results_actions()

    def _request_fit(self, candidate_id: EntityId, pair: FitPair) -> None:
        """Ask the use case for one comparison; a refusal is shown, nothing is started."""
        try:
            prepared = self._fit.start(candidate_id, actor_id="researcher")
        except (OSError, RuntimeError, ValueError) as error:
            self._fit_pair = pair
            self._fit_alternatives = ()
            self._show_fit(present_fit_refused(error, pair))
            return
        self._launch_fit(prepared, pair)

    def _launch_fit(self, prepared: PreparedProfileFit, pair: FitPair) -> None:
        """Show what the use case prepared and hand the fitting to a worker."""
        self._fit_pair = pair
        self._fit_request = prepared.request
        key = f"{_FIT_PREFIX}{prepared.request.id}"
        self._operation_labels[key] = tr(
            "matching_fit.operation_label_value0_value1",
            value0=pair.target,
            value1=pair.reference,
        )
        if prepared.result is not None:
            self._show_fit_result(prepared.result)
            self._operation_labels.pop(key, None)
            return
        self._fit_prepared = prepared
        # The owner is what the close guard shows the researcher, so it is the pair.
        self._active_operations[key] = ActiveOperation(
            key, PROFILE_FIT_KIND, _pair_text(pair), OperationState.RUNNING
        )
        self._fit_alternatives = ()
        self._show_fit(present_fit(ProfileFitResult(prepared.request, prepared.attempt, ()), pair))
        self._emit_operation(key, tr("shell.main_window.running"), ("cancel",))

        # The runner delivers an untyped value; the alternatives are what the worker returned.
        def completed(alternatives: object) -> None:
            ranked = cast(tuple[ProfileFitAlternative, ...], alternatives)
            self._complete_fit(lambda: self._fitting.complete(prepared, ranked))

        def failed(error: object) -> None:
            self._complete_fit(lambda: self._fitting.fail(prepared, cast(Exception, error)))

        self._background_runner.submit(
            key,
            lambda: self._fitting.execute(prepared),
            self._settled(key, completed),
            self._settled(key, failed),
        )

    def _complete(self, settle: Callable[[], ProfileRetrievalResult]) -> None:
        try:
            result = settle()
        except (OSError, RuntimeError, ValueError) as error:
            self._show_not_started(error)
            return
        self._show(result)

    def _show_not_started(self, error: Exception) -> None:
        """A search that was refused before it started is reported where its results would be."""
        self._candidates = ()
        self._fill(present_not_started(error))
        self._pages.setCurrentIndex(_RESULTS_PAGE)
        self._update_setup()

    def _complete_fit(self, settle: Callable[[], ProfileFitResult]) -> None:
        pair = self._fit_pair
        assert pair is not None  # a fit is only completed for a pair that was started
        try:
            result = settle()
        except (OSError, RuntimeError, ValueError) as error:
            self._fit_prepared = None
            self._fit_alternatives = ()
            self._show_fit(present_fit_refused(error, pair))
            return
        self._show_fit_result(result)

    def _show(self, result: ProfileRetrievalResult) -> None:
        """Show one search outcome on the page of its candidates."""
        self._candidates = result.candidates
        self._fill(present_candidates(result, self._references))
        self._pages.setCurrentIndex(_RESULTS_PAGE)
        if self._request is not None:
            self._emit_operation(
                f"{_OPERATION_PREFIX}{self._request.id}", _terminal_status(result.attempt.status)
            )

    def _show_fit_result(self, result: ProfileFitResult) -> None:
        self._fit_prepared = None
        self._fit_alternatives = result.alternatives
        pair = self._fit_pair
        assert pair is not None  # a fit result is only shown for a pair that was started
        self._show_fit(present_fit(result, pair))
        self._emit_operation(
            f"{_FIT_PREFIX}{result.request.id}", _terminal_status(result.attempt.status)
        )

    def _show_fit(self, presented: FitPresentation) -> None:
        self._fill_fit(presented)
        self._pages.setCurrentIndex(_COMPARISON_PAGE)

    def _reload_outcome(self) -> None:
        """Refill the candidates of the shown search; the page the researcher is on stays."""
        request = self._request
        if request is None or self._active_operations:
            return
        try:
            outcome = self._retrieval.outcome(request.id)
        except (OSError, RuntimeError, ValueError):
            return
        self._candidates = outcome.candidates
        self._fill(present_candidates(outcome, self._references))

    def _fill(self, presented: CandidateSearchPresentation) -> None:
        self.state_label.setText(presented.headline)
        self.detail_label.setText(presented.detail)
        component_columns = tuple(
            (name, key)
            for name, key in _COMPONENT_COLUMNS
            if name == "geometry" or presented.context_requested
        )
        columns = (*_FIXED_COLUMNS, *(key for _, key in component_columns))
        self.candidates_table.clear()
        self.candidates_table.setColumnCount(len(columns))
        self.candidates_table.setHorizontalHeaderLabels(
            [resolve_translation_key(key) for key in columns]
        )
        self.candidates_table.setRowCount(len(presented.rows))
        for row, item in enumerate(presented.rows):
            texts = {cell.name: cell.text for cell in item.scores}
            values = (
                item.title,
                item.source,
                item.overall,
                *(texts[name] for name, _ in component_columns),
            )
            for column, text in enumerate(values):
                self.candidates_table.setItem(row, column, QTableWidgetItem(text))
        status = presented.status
        running = status is not None and not status.terminal
        self.cancel_button.setVisible(running)
        self.retry_button.setVisible(status is None or status in _RETRYABLE)
        self.back_button.setVisible(not running)
        self._update_results_actions()

    def _fill_fit(self, presented: FitPresentation) -> None:
        self.fit_state_label.setText(presented.headline)
        self.fit_pair_label.setText(presented.pair)
        self.fit_detail_label.setText(presented.detail)
        self.fit_table.clear()
        self.fit_table.setColumnCount(len(_FIT_COLUMNS))
        self.fit_table.setHorizontalHeaderLabels(
            [resolve_translation_key(key) for _, key in _FIT_COLUMNS]
        )
        self.fit_table.setRowCount(len(presented.rows))
        for row, item in enumerate(presented.rows):
            for column, (name, _key) in enumerate(_FIT_COLUMNS):
                self.fit_table.setItem(row, column, QTableWidgetItem(getattr(item, name)))
        status = presented.status
        running = status is not None and not status.terminal
        self.fit_cancel_button.setVisible(running)
        self.fit_retry_button.setVisible(status is None or status in _FIT_RETRYABLE)
        self.fit_back_button.setVisible(not running)
        if presented.rows:
            # The best alternative is what the researcher opens first.
            self._select_only_row(self.fit_table, 0)
        else:
            self._fill_fit_details(())
        self._update_results_actions()

    @staticmethod
    def _select_only_row(table: QTableWidget, row: int) -> None:
        """Select one row outright; a held modifier key must not turn the choice into a range."""

        index = table.model().index(row, 0)
        selection = table.selectionModel()
        selection.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.NoUpdate)
        selection.select(
            index,
            QItemSelectionModel.SelectionFlag.ClearAndSelect
            | QItemSelectionModel.SelectionFlag.Rows,
        )

    def _show_selected_alternative(self) -> None:
        rows = {index.row() for index in self.fit_table.selectedIndexes()}
        items = _fit_items(self._fit_alternatives)
        if len(rows) != 1:
            return
        row = rows.pop()
        if row >= len(items):
            return
        alternative, _metric = items[row]
        pair = self._fit_pair
        self._fill_fit_details(fit_detail_rows(alternative, "" if pair is None else pair.unit))

    def _fill_fit_details(self, rows: tuple[tuple[str, str], ...]) -> None:
        self.fit_details.clear()
        self.fit_details.setColumnCount(len(_DETAIL_HEADERS))
        self.fit_details.setHorizontalHeaderLabels(
            [resolve_translation_key(key) for key in _DETAIL_HEADERS]
        )
        self.fit_details.setRowCount(len(rows))
        for row, (name, value) in enumerate(rows):
            self.fit_details.setItem(row, 0, QTableWidgetItem(name))
            self.fit_details.setItem(row, 1, QTableWidgetItem(value))

    def _emit_operation(self, key: str, status: str, actions: tuple[str, ...] = ()) -> None:
        label = self._operation_labels.get(key)
        if label is None:
            return
        self.operation_changed.emit(OperationPresentation(key, label, status, actions))

    def _selected_candidate(self) -> ProfileRetrievalCandidate | None:
        """The one candidate row that is selected; several rows chosen compare nothing."""
        rows = {index.row() for index in self.candidates_table.selectedIndexes()}
        if len(rows) != 1:
            return None
        row = rows.pop()
        return self._candidates[row] if row < len(self._candidates) else None

    def _target_name_of_search(self) -> str:
        request = self._request
        if request is None:
            return ""
        return self._target_name(request.target_profile_id)

    def _target_unit(self) -> str:
        """The unit the target is drawn in; a fit is only started for a pair in one unit."""
        request = self._request
        item = None if request is None else self._targets.get(request.target_profile_id)
        return "" if item is None else item.metadata.unit.value

    def _reference_name(self, reference_id: EntityId) -> str:
        record = self._references.get(reference_id)
        return str(reference_id) if record is None else record.display_name

    def _target_name(self, target: EntityId) -> str:
        item = self._targets.get(target)
        return str(target) if item is None else item.metadata.display_name

    def _show_unindexed(self) -> None:
        """Name every reference the index pass left out, so an empty result can be read."""

        self.unindexed_label.setText(
            tr(
                "matching_workspace.unindexed_value0_value1",
                value0=len(self._unindexed),
                value1=", ".join(entry.record.display_name for entry in self._unindexed),
            )
        )
        self.unindexed_label.setVisible(bool(self._unindexed))
        self.unindexed_label.setToolTip(
            "\n".join(f"{entry.record.display_name}: {entry.failure}" for entry in self._unindexed)
        )

    def _update_setup(self, *_args) -> None:
        target = self.selected_target_id
        running = bool(self._active_operations)
        self.run_button.setEnabled(target is not None and not running)
        self.no_targets_label.setVisible(not self._targets)
        if target is None:
            self.target_details.setText(tr("matching_workspace.request_target_none"))
        else:
            metadata = self._targets[target].metadata
            self.target_details.setText(
                tr(
                    "matching_workspace.target_details_value0_value1_value2",
                    value0=metadata.unit.value,
                    value1=metadata.coordinate_frame_id,
                    value2=metadata.review_status.value,
                )
            )
            self.request_target.setText(
                tr("matching_workspace.request_target_value0", value0=target)
            )
        self.request_corpus.setText(
            tr("matching_workspace.request_corpus_value0", value0=len(self._in_scope()))
        )
        self.corpus_summary.setText(
            tr("matching_workspace.corpus_total_value0", value0=len(self._references))
        )
        self.request_descriptor.setText(
            tr(
                "matching_workspace.request_descriptor_value0_value1",
                value0=self._index.descriptor_name,
                value1=self._index.descriptor_version,
            )
        )

    def _update_results_actions(self) -> None:
        self.compare_button.setEnabled(
            self._selected_candidate() is not None and not self._active_operations
        )

    def _replace_namespaces(self) -> None:
        selected = self.namespace_combo.currentData()
        namespaces = sorted({record.source_namespace for record in self._references.values()})
        self.namespace_combo.blockSignals(True)
        self.namespace_combo.clear()
        self.namespace_combo.addItem(tr("matching_workspace.all_sources"), None)
        for namespace in namespaces:
            self.namespace_combo.addItem(namespace, namespace)
        self.namespace_combo.setCurrentIndex(max(self.namespace_combo.findData(selected), 0))
        self.namespace_combo.blockSignals(False)

    def _in_scope(self) -> tuple[ReferenceProfileRecord, ...]:
        namespaces = self._selected_namespaces()
        tags = self._required_tags()
        return tuple(
            record
            for record in self._references.values()
            if (not namespaces or record.source_namespace in namespaces)
            and all(tag in record.tags for tag in tags)
        )

    def _selected_namespaces(self) -> tuple[str, ...]:
        value = self.namespace_combo.currentData()
        return () if value is None else (value,)

    def _required_tags(self) -> tuple[str, ...]:
        """Tags typed as a comma-separated list, normalised the way the corpus stores them."""
        return tuple(
            sorted(
                {
                    part.strip().casefold()
                    for part in self.tags_input.text().split(",")
                    if part.strip()
                }
            )
        )

    def _settled[T](self, key: str, callback: Callable[[T], None]) -> Callable[[T], None]:
        def deliver(value: T) -> None:
            self._active_operations.pop(key, None)
            # False once the project is being closed: a late result must not reach the
            # closed session, and the attempt it belongs to is left to the reopen pass.
            if self._accept_job_results:
                callback(value)
            self._operation_labels.pop(key, None)

        return deliver

    def _cancel_operation(self, key: str) -> None:
        self._active_operations.pop(key, None)
        self._background_runner.cancel(key)

    def _build_ui(self) -> None:
        self._pages = QStackedWidget(self)
        self._build_setup_page()
        self._build_results_page()
        self._build_comparison_page()
        self.unindexed_label = QLabel(self)
        self.unindexed_label.setObjectName("matching.unindexed")
        self.unindexed_label.setWordWrap(True)
        self.unindexed_label.setVisible(False)
        layout = QVBoxLayout(self)
        layout.addWidget(self._pages)
        layout.addWidget(self.unindexed_label)
        self.target_combo.currentIndexChanged.connect(self._update_setup)
        self.namespace_combo.currentIndexChanged.connect(self._update_setup)
        self.tags_input.textChanged.connect(self._update_setup)
        self.run_button.clicked.connect(self.start_search)
        self.cancel_button.clicked.connect(self.cancel_search)
        self.back_button.clicked.connect(self.show_setup)
        self.retry_button.clicked.connect(self.start_search)
        self.candidates_table.itemSelectionChanged.connect(self._update_results_actions)
        self.compare_button.clicked.connect(self.compare_selected_candidate)
        self.fit_table.itemSelectionChanged.connect(self._show_selected_alternative)
        self.fit_back_button.clicked.connect(self.show_results)
        self.fit_cancel_button.clicked.connect(self.cancel_fit)
        self.fit_retry_button.clicked.connect(self.retry_fit)

    def _build_setup_page(self) -> None:
        page = QWidget(self)
        target_box = QGroupBox(self)
        target_box.setTitle(tr("matching_workspace.target_profile"))
        self.target_combo = QComboBox(page)
        self.target_combo.setObjectName("matching.target")
        self.target_details = QLabel(page)
        self.target_details.setWordWrap(True)
        self.no_targets_label = QLabel(page)
        self.no_targets_label.setWordWrap(True)
        self.no_targets_label.setObjectName("matching.no_targets")
        self.no_targets_label.setText(tr("matching_workspace.no_accepted_profiles"))
        target_layout = QVBoxLayout(target_box)
        target_layout.addWidget(self.target_combo)
        target_layout.addWidget(self.target_details)
        target_layout.addWidget(self.no_targets_label)

        corpus_box = QGroupBox(self)
        corpus_box.setTitle(tr("matching_workspace.reference_corpus"))
        self.corpus_summary = QLabel(page)
        self.corpus_summary.setWordWrap(True)
        self.corpus_summary.setObjectName("matching.corpus")
        source_label = QLabel(tr("matching_workspace.corpus_source"), page)
        self.namespace_combo = QComboBox(page)
        self.namespace_combo.setObjectName("matching.namespace")
        tags_label = QLabel(tr("matching_workspace.corpus_tags"), page)
        self.tags_input = QLineEdit(page)
        self.tags_input.setObjectName("matching.tags")
        self.tags_input.setPlaceholderText(tr("matching_workspace.required_tags_placeholder"))
        corpus_note = QLabel(page)
        corpus_note.setWordWrap(True)
        corpus_note.setText(tr("matching_workspace.corpus_note"))
        corpus_layout = QVBoxLayout(corpus_box)
        corpus_layout.addWidget(self.corpus_summary)
        corpus_layout.addWidget(source_label)
        corpus_layout.addWidget(self.namespace_combo)
        corpus_layout.addWidget(tags_label)
        corpus_layout.addWidget(self.tags_input)
        corpus_layout.addWidget(corpus_note)

        request_box = QGroupBox(self)
        request_box.setTitle(tr("matching_workspace.search_request"))
        self.request_target = QLabel(page)
        self.request_target.setWordWrap(True)
        self.request_corpus = QLabel(page)
        self.request_descriptor = QLabel(page)
        pipeline = QLabel(page)
        pipeline.setWordWrap(True)
        pipeline.setText(tr("matching_workspace.pipeline"))
        after_start = QLabel(page)
        after_start.setWordWrap(True)
        after_start.setText(tr("matching_workspace.after_start"))
        self.run_button = QPushButton(tr("matching_workspace.find_similar_profiles"), page)
        self.run_button.setObjectName("matching.run")
        request_layout = QVBoxLayout(request_box)
        for widget in (
            self.request_target,
            self.request_corpus,
            self.request_descriptor,
            pipeline,
            after_start,
        ):
            request_layout.addWidget(widget)
        request_layout.addWidget(self.run_button)
        request_layout.addStretch(1)

        left = QVBoxLayout()
        left.addWidget(target_box)
        left.addWidget(corpus_box)
        left.addStretch(1)
        layout = QHBoxLayout(page)
        layout.addLayout(left, 3)
        layout.addWidget(request_box, 2)
        self._pages.addWidget(page)

    def _build_results_page(self) -> None:
        page = QWidget(self)
        self.state_label = QLabel(page)
        self.state_label.setObjectName("matching.state")
        self.detail_label = QLabel(page)
        self.detail_label.setObjectName("matching.detail")
        self.detail_label.setWordWrap(True)
        self.candidates_table = QTableWidget(page)
        self.candidates_table.setObjectName("matching.candidates")
        self.candidates_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.candidates_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.candidates_table.verticalHeader().setVisible(False)
        self.candidates_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.candidates_table.horizontalHeader().setStretchLastSection(True)
        self.notice_label = QLabel(page)
        self.notice_label.setWordWrap(True)
        self.notice_label.setText(tr("matching_workspace.preliminary_notice"))
        self.back_button = QPushButton(tr("matching_workspace.new_search"), page)
        self.back_button.setObjectName("matching.back")
        self.cancel_button = QPushButton(tr("matching_workspace.cancel_search"), page)
        self.cancel_button.setObjectName("matching.cancel")
        self.retry_button = QPushButton(tr("matching_workspace.retry"), page)
        self.retry_button.setObjectName("matching.retry")
        self.compare_button = QPushButton(tr("matching_fit.compare"), page)
        self.compare_button.setObjectName("matching.compare")
        buttons = QHBoxLayout()
        buttons.addWidget(self.back_button)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.retry_button)
        buttons.addWidget(self.compare_button)
        buttons.addStretch(1)
        layout = QVBoxLayout(page)
        layout.addWidget(self.state_label)
        layout.addWidget(self.detail_label)
        layout.addWidget(self.candidates_table, 1)
        layout.addWidget(self.notice_label)
        layout.addLayout(buttons)
        self._pages.addWidget(page)

    def _build_comparison_page(self) -> None:
        page = QWidget(self)
        self.fit_state_label = QLabel(page)
        self.fit_state_label.setObjectName("matching.fit.state")
        self.fit_pair_label = QLabel(page)
        self.fit_pair_label.setObjectName("matching.fit.pair")
        self.fit_detail_label = QLabel(page)
        self.fit_detail_label.setObjectName("matching.fit.detail")
        self.fit_detail_label.setWordWrap(True)
        self.fit_table = QTableWidget(page)
        self.fit_table.setObjectName("matching.fit.alternatives")
        self.fit_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fit_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fit_table.verticalHeader().setVisible(False)
        self.fit_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.fit_table.horizontalHeader().setStretchLastSection(True)
        self.fit_details = QTableWidget(page)
        self.fit_details.setObjectName("matching.fit.details")
        self.fit_details.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fit_details.verticalHeader().setVisible(False)
        self.fit_details.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.fit_details.horizontalHeader().setStretchLastSection(True)
        details_box = QGroupBox(page)
        details_box.setTitle(tr("matching_fit.details_title"))
        details_layout = QVBoxLayout(details_box)
        details_layout.addWidget(self.fit_details)
        self.fit_notice = QLabel(page)
        self.fit_notice.setWordWrap(True)
        self.fit_notice.setText(tr("matching_fit.notice"))
        self.fit_back_button = QPushButton(tr("matching_fit.back"), page)
        self.fit_back_button.setObjectName("matching.fit.back")
        self.fit_cancel_button = QPushButton(tr("matching_fit.cancel"), page)
        self.fit_cancel_button.setObjectName("matching.fit.cancel")
        self.fit_retry_button = QPushButton(tr("matching_fit.retry"), page)
        self.fit_retry_button.setObjectName("matching.fit.retry")
        buttons = QHBoxLayout()
        buttons.addWidget(self.fit_back_button)
        buttons.addWidget(self.fit_cancel_button)
        buttons.addWidget(self.fit_retry_button)
        buttons.addStretch(1)
        content = QHBoxLayout()
        content.addWidget(self.fit_table, 3)
        content.addWidget(details_box, 2)
        layout = QVBoxLayout(page)
        layout.addWidget(self.fit_state_label)
        layout.addWidget(self.fit_pair_label)
        layout.addWidget(self.fit_detail_label)
        layout.addLayout(content)
        layout.addWidget(self.fit_notice)
        layout.addLayout(buttons)
        self._fill_fit_details(())
        self._pages.addWidget(page)
