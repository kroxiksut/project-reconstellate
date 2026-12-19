"""Guard shown when a project with running operations is closed or switched.

The plan comes from the application contract: this module renders it with
localized text and reports the researcher's choice. It never decides what an
operation loses or which stop rule applies.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from reconstellate_services.operation_lifecycle import (
    OperationLoss,
    OperationStopRule,
    ProjectCloseChoice,
    ProjectClosePlan,
)

from reconstellate_desktop.localization import resolve_translation_key, tr

_OPERATION_KIND_KEYS = {
    "source_inspection": "shell.close_guard.operation_kind.source_inspection",
    "page_render": "shell.close_guard.operation_kind.page_render",
    "raster_digitisation": "shell.close_guard.operation_kind.raster_digitisation",
    "profile_retrieval": "shell.close_guard.operation_kind.profile_retrieval",
    "profile_fit": "shell.close_guard.operation_kind.profile_fit",
    "orientation_sweep": "shell.close_guard.operation_kind.orientation_sweep",
}
_OPERATION_KIND_FALLBACK_KEY = "shell.close_guard.operation_kind.other"
_STOP_RULE_KEYS = {
    OperationStopRule.END_WITHOUT_RESULT: "shell.close_guard.rule.end_without_result",
    OperationStopRule.STOP_AT_BOUNDARY: "shell.close_guard.rule.stop_at_boundary",
}
_LOSS_KEYS = {
    OperationLoss.NOTHING: "shell.close_guard.loss.nothing",
    OperationLoss.STAGE_IN_PROGRESS: "shell.close_guard.loss.stage_in_progress",
    OperationLoss.WHOLE_ATTEMPT: "shell.close_guard.loss.whole_attempt",
}
_BUTTONS = (
    (ProjectCloseChoice.RETURN_TO_PROJECT, "return", "shell.close_guard.return"),
    (ProjectCloseChoice.CLOSE_NOW, "close_now", "shell.close_guard.close_now"),
    (
        ProjectCloseChoice.STOP_THEN_CLOSE,
        "stop_then_close",
        "shell.close_guard.stop_then_close",
    ),
)


@dataclass(frozen=True, slots=True)
class ActiveOperationGuardRow:
    operation_id: str
    label: str
    stage: str | None
    rule: str
    loss: OperationLoss


@dataclass(frozen=True, slots=True)
class ProjectCloseGuardPresentation:
    title: str
    summary: str
    operations: tuple[ActiveOperationGuardRow, ...]
    lost_now: tuple[str, ...]
    offers_stop: bool


ProjectCloseGuardDecider = Callable[[ProjectCloseGuardPresentation], ProjectCloseChoice]


def present_project_close(plan: ProjectClosePlan) -> ProjectCloseGuardPresentation:
    rows = []
    for view in plan.operations:
        kind = resolve_translation_key(
            _OPERATION_KIND_KEYS.get(view.operation.kind, _OPERATION_KIND_FALLBACK_KEY)
        )
        label = f"{kind} · {view.operation.owner}"
        rows.append(
            ActiveOperationGuardRow(
                view.operation.operation_id,
                label,
                view.operation.stage,
                resolve_translation_key(_STOP_RULE_KEYS[view.stop_rule]),
                view.loss,
            )
        )
    lost_now = []
    for row in rows:
        if row.loss is not OperationLoss.NOTHING:
            lost_now.append(f"{row.label} · {resolve_translation_key(_LOSS_KEYS[row.loss])}")
    return ProjectCloseGuardPresentation(
        tr("shell.close_guard.title"),
        tr("shell.close_guard.summary_value0", value0=len(rows)),
        tuple(rows),
        tuple(lost_now),
        plan.can_stop_at_boundaries,
    )


class ProjectCloseGuardDialog(QDialog):
    """Modal guard; closing it any other way keeps the project open."""

    def __init__(
        self, presentation: ProjectCloseGuardPresentation, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("close_guard")
        self.setWindowTitle(presentation.title)
        self._choice = ProjectCloseChoice.RETURN_TO_PROJECT
        layout = QVBoxLayout(self)
        summary = QLabel(presentation.summary, self)
        summary.setWordWrap(True)
        layout.addWidget(summary)
        operations = QListWidget(self)
        operations.setObjectName("close_guard.operations")
        for row in presentation.operations:
            reached = "" if row.stage is None else f" · {row.stage}"
            text = f"{row.label}{reached} · {row.rule}"
            operations.addItem(QListWidgetItem(text, operations))
        layout.addWidget(operations)
        if presentation.lost_now:
            layout.addWidget(QLabel(tr("shell.close_guard.close_now_loses"), self))
            for item in presentation.lost_now:
                lost = QLabel(item, self)
                lost.setWordWrap(True)
                layout.addWidget(lost)
        buttons = QHBoxLayout()
        self._buttons: dict[ProjectCloseChoice, QPushButton] = {}
        for choice, name, key in _BUTTONS:
            if choice is ProjectCloseChoice.STOP_THEN_CLOSE and not presentation.offers_stop:
                continue
            button = QPushButton(resolve_translation_key(key), self)
            button.setObjectName(f"close_guard.{name}")
            button.clicked.connect(lambda _checked=False, picked=choice: self._choose(picked))
            self._buttons[choice] = button
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        primary = (
            ProjectCloseChoice.STOP_THEN_CLOSE
            if presentation.offers_stop
            else ProjectCloseChoice.RETURN_TO_PROJECT
        )
        self._buttons[primary].setDefault(True)

    def choice(self) -> ProjectCloseChoice:
        return self._choice

    def _choose(self, choice: ProjectCloseChoice) -> None:
        self._choice = choice
        self.accept()
