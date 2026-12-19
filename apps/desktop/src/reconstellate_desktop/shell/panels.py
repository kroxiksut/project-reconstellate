"""Stable shell panels with presentation-only data."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.pages import RasterPageReference
from reconstellate_core.raster import (
    CalibrationRevision,
    RasterProfileAxisEvidence,
    RasterRegionRevision,
)
from reconstellate_core.sources import ExternalSource
from reconstellate_services.source_workspace import CandidateReviewRecord

from reconstellate_desktop.localization import resolve_translation_key, tr
from reconstellate_desktop.shell.actions import create_default_action_registry
from reconstellate_desktop.shell.selection import SelectionContext, SelectionKind
from reconstellate_desktop.shell.source_presentation import present_source

_AVAILABILITY_KEYS = {
    "available": "shell.panels.availability_available",
    "missing": "shell.panels.availability_missing",
    "changed": "shell.panels.availability_changed",
}
_CANDIDATE_STATUS_KEYS = {
    "awaiting": "shell.panels.candidate_status_awaiting",
    "accepted": "shell.panels.candidate_status_accepted",
    "rejected": "shell.panels.candidate_status_rejected",
    "stale": "shell.panels.candidate_status_stale",
}
_SECTION_SIDE_KEYS = {
    "left": "shell.panels.section_side_left",
    "right": "shell.panels.section_side_right",
}
_SELECTION_KIND_KEYS = {
    SelectionKind.SOURCE: "shell.panels.selection_source",
    SelectionKind.PAGE: "shell.panels.selection_page",
    SelectionKind.REGION: "shell.panels.selection_region",
    SelectionKind.AXIS: "shell.panels.selection_axis",
    SelectionKind.CALIBRATION: "shell.panels.selection_calibration",
    SelectionKind.CANDIDATE: "shell.panels.selection_candidate",
    SelectionKind.PROFILE: "shell.panels.selection_profile",
    SelectionKind.ASSEMBLY: "shell.panels.selection_assembly",
    SelectionKind.HYPOTHESIS: "shell.panels.selection_hypothesis",
    SelectionKind.COLLECTION: "shell.panels.selection_collection",
    SelectionKind.RUN: "shell.panels.selection_run",
}
_PANEL_ACTION_KEYS = {
    "cancel": "shell.panels.action_cancel",
    "open": "shell.panels.action_open",
}


def _catalog_value(keys: dict[str, str], value: str) -> str:
    try:
        key = keys[value]
    except KeyError:
        raise ValueError(f"Unsupported presentation value: {value}") from None
    return resolve_translation_key(key)


def panel_action_text(action_id: str) -> str:
    """Resolve a stable panel action id without presenting the id itself."""

    return _catalog_value(_PANEL_ACTION_KEYS, action_id)


@dataclass(frozen=True, slots=True)
class NavigatorItemPresentation:
    entity_id: EntityId
    kind: SelectionKind
    label: str
    parent_id: EntityId | None = None
    search_terms: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("Navigator item label must not be empty")
        if self.parent_id == self.entity_id:
            raise ValueError("Navigator item cannot be its own parent")


class SourceTreeReadService(Protocol):
    def list_sources(self) -> tuple[ExternalSource, ...]: ...

    def list_pages(self, source_id: EntityId) -> tuple[RasterPageReference, ...]: ...

    def list_active_regions(self, page_id: EntityId) -> tuple[RasterRegionRevision, ...]: ...

    def list_current_axes(self, page_id: EntityId) -> tuple[RasterProfileAxisEvidence, ...]: ...

    def list_current_calibrations(self, page_id: EntityId) -> tuple[CalibrationRevision, ...]: ...

    def list_candidate_reviews(
        self, page_id: EntityId, *, include_rejected: bool = False
    ) -> tuple[CandidateReviewRecord, ...]: ...


def build_source_navigator_items(
    service: SourceTreeReadService,
) -> tuple[NavigatorItemPresentation, ...]:
    """Map authoritative read models to a deterministic source evidence tree."""

    items: list[NavigatorItemPresentation] = []
    for source in service.list_sources():
        path_label = source.path.replace("\\", "/").rsplit("/", 1)[-1]
        availability = _catalog_value(_AVAILABILITY_KEYS, source.availability.value)
        items.append(
            NavigatorItemPresentation(
                source.id,
                SelectionKind.SOURCE,
                tr("shell.panels.source_label", value0=availability, value1=path_label),
                search_terms=(source.path, source.availability.value, source.media_type),
            )
        )
        for page in service.list_pages(source.id):
            renderer = tr("shell.panels.original_raster")
            if page.rasterisation is not None:
                renderer = (
                    f"{page.rasterisation.renderer_id} {page.rasterisation.renderer_version} "
                    f"{page.rasterisation.resolution_x_dpi:g}×"
                    f"{page.rasterisation.resolution_y_dpi:g} dpi"
                )
            items.append(
                NavigatorItemPresentation(
                    page.id,
                    SelectionKind.PAGE,
                    tr(
                        "shell.panels.page_label",
                        value0=page.page_index + 1,
                        value1=page.pixel_width,
                        value2=page.pixel_height,
                    ),
                    source.id,
                    (renderer, str(page.page_index + 1)),
                )
            )
            regions = service.list_active_regions(page.id)
            candidates = service.list_candidate_reviews(page.id, include_rejected=True)
            candidates_by_region: dict[EntityId, list[CandidateReviewRecord]] = {}
            for candidate in candidates:
                candidates_by_region.setdefault(candidate.evidence.profile_region_id, []).append(
                    candidate
                )
            for region in regions:
                role = (
                    tr("shell.panels.profile_roi")
                    if region.role.value == "profile"
                    else tr("shell.panels.scale_roi")
                )
                region_candidates = candidates_by_region.get(region.region_id, [])
                candidate_suffix = ""
                if region_candidates:
                    statuses = ", ".join(
                        sorted(
                            {
                                _catalog_value(
                                    _CANDIDATE_STATUS_KEYS, candidate.status.value
                                )
                                for candidate in region_candidates
                            }
                        )
                    )
                    candidate_suffix = tr(
                        "shell.panels.region_candidate_suffix",
                        value0=len(region_candidates),
                        value1=statuses,
                    )
                items.append(
                    NavigatorItemPresentation(
                        region.region_id,
                        SelectionKind.REGION,
                        tr(
                            "shell.panels.region_label",
                            value0=role,
                            value1=region.label or region.region_id,
                            value2=region.revision,
                            value3=candidate_suffix,
                        ),
                        page.id,
                        (region.role.value, str(region.revision_id)),
                    )
                )
            region_ids = {region.region_id for region in regions}
            for record in candidates:
                score = record.candidate.raw_score
                score_text = (
                    tr("shell.panels.no_score")
                    if score is None
                    else tr("shell.panels.score_value0", value0=f"{score.value:g}")
                )
                parent_id = (
                    record.evidence.profile_region_id
                    if record.evidence.profile_region_id in region_ids
                    else page.id
                )
                items.append(
                    NavigatorItemPresentation(
                        record.candidate.id,
                        SelectionKind.CANDIDATE,
                        tr(
                            "shell.panels.candidate_label",
                            value0=record.candidate.rank,
                            value1=_catalog_value(
                                _CANDIDATE_STATUS_KEYS, record.status.value
                            ),
                            value2=score_text,
                        ),
                        parent_id,
                        (
                            record.status.value,
                            record.run.provenance.implementation_id,
                            record.run.provenance.implementation_version or "unversioned",
                            str(record.run.id),
                            str(record.evidence.id),
                        ),
                    )
                )
            for axis in service.list_current_axes(page.id):
                parent_id = (
                    axis.profile_region_id if axis.profile_region_id in region_ids else page.id
                )
                items.append(
                    NavigatorItemPresentation(
                        axis.axis_id,
                        SelectionKind.AXIS,
                        tr(
                            "shell.panels.profile_axis_label",
                            value0=_catalog_value(
                                _SECTION_SIDE_KEYS, axis.section_side.value
                            ),
                            value1=f"{axis.pixel_length:.6g}",
                        ),
                        parent_id,
                        (str(axis.revision_id), str(axis.revision)),
                    )
                )
            for calibration in service.list_current_calibrations(page.id):
                parent_id = (
                    calibration.scale_region_id
                    if calibration.scale_region_id in region_ids
                    else page.id
                )
                items.append(
                    NavigatorItemPresentation(
                        calibration.calibration_id,
                        SelectionKind.CALIBRATION,
                        tr(
                            "shell.panels.calibration_label",
                            value0=f"{calibration.real_length:g}",
                            value1=calibration.unit.value,
                            value2=f"{calibration.units_per_pixel:.6g}",
                        ),
                        parent_id,
                        (
                            str(calibration.revision_id),
                            str(calibration.revision),
                            calibration.unit.value,
                        ),
                    )
                )
    return tuple(items)


class ProjectNavigator(QWidget):
    entity_selected = Signal(object, object)
    entity_activated = Signal(object, object)
    source_selected = Signal(object)
    source_activated = Signal(object)

    GROUPS = (
        ("sources", "shell.panels.group_sources"),
        ("profiles", "shell.panels.group_profiles"),
        ("assemblies", "shell.panels.group_assemblies"),
        ("hypotheses", "shell.panels.group_hypotheses"),
        ("collections", "shell.panels.group_library_collections"),
        ("runs", "shell.panels.group_runs"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: tuple[NavigatorItemPresentation, ...] = ()
        self._filter = QLineEdit(self)
        self._filter.setObjectName("navigator.filter")
        self._filter.setPlaceholderText(tr("shell.panels.filter_project_entities"))
        self._filter.textChanged.connect(self._render_items)
        self._tree = QTreeWidget(self)
        self._tree.setHeaderHidden(True)
        self._groups: dict[str, QTreeWidgetItem] = {}
        for group_id, label_key in self.GROUPS:
            item = QTreeWidgetItem((resolve_translation_key(label_key),))
            item.setData(0, Qt.ItemDataRole.UserRole, "group")
            self._tree.addTopLevelItem(item)
            self._groups[group_id] = item
        self._tree.currentItemChanged.connect(self._selection_changed)
        self._tree.itemDoubleClicked.connect(self._activated)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._filter)
        layout.addWidget(self._tree)

    def set_sources(self, sources: tuple[ExternalSource, ...]) -> None:
        self.set_items(
            tuple(
                NavigatorItemPresentation(
                    source.id,
                    SelectionKind.SOURCE,
                    tr(
                        "shell.panels.source_label",
                        value0=_catalog_value(
                            _AVAILABILITY_KEYS, source.availability.value
                        ),
                        value1=source.path,
                    ),
                    search_terms=(source.path, source.availability.value, source.media_type),
                )
                for source in sources
            )
        )

    def set_items(self, items: tuple[NavigatorItemPresentation, ...]) -> None:
        identities = tuple((item.kind, item.entity_id) for item in items)
        if len(identities) != len(set(identities)):
            raise ValueError("Navigator entity identities must be unique")
        self._items = items
        self._render_items()

    def _render_items(self, *_args: object) -> None:
        selected = self.current_entity
        group = self._groups["sources"]
        group.takeChildren()
        query = self._filter.text().strip().casefold()
        by_id = {item.entity_id: item for item in self._items}
        included = {
            item.entity_id for item in self._items if not query or query in self._search_text(item)
        }
        for entity_id in tuple(included):
            parent_id = by_id[entity_id].parent_id
            while parent_id is not None and parent_id in by_id:
                included.add(parent_id)
                parent_id = by_id[parent_id].parent_id
        widgets: dict[EntityId, QTreeWidgetItem] = {}
        for presentation in self._items:
            if presentation.entity_id not in included:
                continue
            item = QTreeWidgetItem((presentation.label,))
            item.setData(0, Qt.ItemDataRole.UserRole, presentation.kind.value)
            item.setData(0, Qt.ItemDataRole.UserRole + 1, presentation.entity_id)
            parent = None if presentation.parent_id is None else widgets.get(presentation.parent_id)
            (parent.addChild if parent is not None else group.addChild)(item)
            widgets[presentation.entity_id] = item
        group.setExpanded(True)
        self._tree.expandAll()
        if selected is not None:
            self.select_entity(*selected, publish=False)

    @staticmethod
    def _search_text(item: NavigatorItemPresentation) -> str:
        return " ".join(
            (item.label, str(item.entity_id), item.kind.value, *item.search_terms)
        ).casefold()

    @property
    def filter_text(self) -> str:
        return self._filter.text()

    def set_filter_text(self, value: str) -> None:
        self._filter.setText(value)

    def clear_filters(self) -> None:
        self._filter.clear()

    @property
    def current_source_id(self) -> EntityId | None:
        current = self.current_entity
        return current[1] if current is not None and current[0] is SelectionKind.SOURCE else None

    @property
    def current_entity(self) -> tuple[SelectionKind, EntityId] | None:
        current = self._tree.currentItem()
        if current is None:
            return None
        try:
            kind = SelectionKind(current.data(0, Qt.ItemDataRole.UserRole))
        except (TypeError, ValueError):
            return None
        entity_id = current.data(0, Qt.ItemDataRole.UserRole + 1)
        return (kind, entity_id) if isinstance(entity_id, EntityId) else None

    def has_source(self, source_id: EntityId) -> bool:
        return self.has_entity(SelectionKind.SOURCE, source_id)

    def has_entity(self, kind: SelectionKind, entity_id: EntityId) -> bool:
        return self._find_item(kind, entity_id) is not None

    def clear_project(self) -> None:
        self._items = ()
        for group in self._groups.values():
            group.takeChildren()

    def select_source(self, source_id: EntityId) -> None:
        self.select_entity(SelectionKind.SOURCE, source_id)

    def select_entity(
        self,
        kind: SelectionKind,
        entity_id: EntityId,
        *,
        publish: bool = True,
    ) -> None:
        item = self._find_item(kind, entity_id)
        if item is not None:
            was_blocked = self._tree.blockSignals(not publish)
            try:
                self._tree.setCurrentItem(item)
            finally:
                self._tree.blockSignals(was_blocked)

    def _find_item(self, kind: SelectionKind, entity_id: EntityId) -> QTreeWidgetItem | None:
        group = self._groups["sources"]
        pending = [group.child(index) for index in range(group.childCount())]
        while pending:
            item = pending.pop()
            if item is None:
                continue
            if (
                item.data(0, Qt.ItemDataRole.UserRole) == kind.value
                and item.data(0, Qt.ItemDataRole.UserRole + 1) == entity_id
            ):
                return item
            pending.extend(item.child(index) for index in range(item.childCount()))
        return None

    def _selection_changed(self, current: QTreeWidgetItem | None, _previous: object) -> None:
        if current is None:
            return
        try:
            kind = SelectionKind(current.data(0, Qt.ItemDataRole.UserRole))
        except (TypeError, ValueError):
            return
        entity_id = current.data(0, Qt.ItemDataRole.UserRole + 1)
        self.entity_selected.emit(kind, entity_id)
        if kind is SelectionKind.SOURCE:
            self.source_selected.emit(entity_id)

    def _activated(self, item: QTreeWidgetItem, _column: int) -> None:
        try:
            kind = SelectionKind(item.data(0, Qt.ItemDataRole.UserRole))
        except (TypeError, ValueError):
            return
        entity_id = item.data(0, Qt.ItemDataRole.UserRole + 1)
        self.entity_activated.emit(kind, entity_id)
        if kind is SelectionKind.SOURCE:
            self.source_activated.emit(entity_id)


@dataclass(frozen=True, slots=True)
class InspectorPresentation:
    title: str
    details: str
    validation: str = ""
    provenance: str = ""
    actions: tuple[str, ...] = ()


InspectorPresenter = Callable[[SelectionContext], InspectorPresentation]


class InspectorPresenterRegistry:
    def __init__(self) -> None:
        self._presenters: dict[str, InspectorPresenter] = {}

    def register(self, kind: str, presenter: InspectorPresenter) -> None:
        if kind in self._presenters:
            raise ValueError(f"Duplicate inspector presenter: {kind}")
        self._presenters[kind] = presenter

    def present(self, selection: SelectionContext) -> InspectorPresentation:
        presenter = self._presenters.get(selection.kind.value)
        if presenter is not None:
            return presenter(selection)
        return InspectorPresentation(
            tr("shell.panels.unsupported_selection"),
            tr(
                "shell.panels.no_inspector_is_registered_for_value0_id_value1",
                value0=selection.kind.value,
                value1=selection.primary_id,
            ),
        )


def create_default_inspector_registry() -> InspectorPresenterRegistry:
    registry = InspectorPresenterRegistry()
    for kind in SelectionKind:
        registry.register(
            kind.value,
            lambda selection, label_key=_SELECTION_KIND_KEYS[kind]: InspectorPresentation(
                resolve_translation_key(label_key),
                tr(
                    "shell.panels.id_value0_origin_value1",
                    value0=selection.primary_id,
                    value1=selection.origin,
                ),
            ),
        )
    return registry


class InspectorHost(QWidget):
    action_requested = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        registry: InspectorPresenterRegistry | None = None,
        action_text: Callable[[str], str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._registry = registry or create_default_inspector_registry()
        action_registry = create_default_action_registry()
        self._action_text = action_text or (lambda action_id: action_registry.get(action_id).text)
        self._title = QLabel(tr("shell.panels.no_selection"))
        self._details = QLabel(tr("shell.panels.select_an_entity_to_inspect_it"))
        self._details.setWordWrap(True)
        self._validation = QLabel(tr("shell.panels.no_validation_information_is_available"))
        self._validation.setWordWrap(True)
        self._provenance = QLabel(tr("shell.panels.no_provenance_information_is_available"))
        self._provenance.setWordWrap(True)
        self._actions = QWidget(self)
        self._action_layout = QHBoxLayout(self._actions)
        self._action_layout.setContentsMargins(0, 0, 0, 0)
        self._action_buttons: dict[str, QPushButton] = {}
        layout = QVBoxLayout(self)
        layout.addWidget(self._title)
        layout.addWidget(self._details)
        layout.addWidget(QLabel(tr("shell.panels.validation")))
        layout.addWidget(self._validation)
        layout.addWidget(QLabel(tr("shell.panels.provenance")))
        layout.addWidget(self._provenance)
        layout.addWidget(self._actions)
        layout.addStretch(1)

    def show_no_project(self) -> None:
        self._apply(
            InspectorPresentation(
                tr("shell.panels.no_project"),
                tr("shell.panels.open_or_create_a_project_to_inspect_its"),
            )
        )

    def show_selection(self, selection: SelectionContext | None) -> None:
        if selection is None:
            self._apply(
                InspectorPresentation(
                    tr("shell.panels.no_selection"),
                    tr("shell.panels.select_an_entity_to_inspect_it"),
                )
            )
            return
        self._apply(self._registry.present(selection))

    def show_source(self, source: ExternalSource) -> None:
        presentation = present_source(source)
        recovery = (
            tr("shell.panels.recovery_value0", value0=presentation.recovery)
            if presentation.recovery
            else ""
        )
        validation = (
            tr("shell.panels.registered_content_is_available_and_matches_its_fingerprint")
            if presentation.recovery is None
            else presentation.recovery
        )
        self._apply(
            InspectorPresentation(
                tr(
                    "shell.panels.value0_source_value1",
                    value0=presentation.status,
                    value1=presentation.label,
                ),
                tr(
                    "shell.panels.id_value0_value1_value2",
                    value0=source.id,
                    value1=presentation.details,
                    value2=recovery,
                ),
                validation,
                tr("shell.panels.external_evidence_identity_is_anchored_by_the_registered"),
                ("source.check", "source.relink"),
            )
        )

    @property
    def visible_action_ids(self) -> tuple[str, ...]:
        return tuple(self._action_buttons)

    def _apply(self, presentation: InspectorPresentation) -> None:
        self._title.setText(presentation.title)
        self._details.setText(presentation.details)
        self._validation.setText(presentation.validation)
        self._provenance.setText(presentation.provenance)
        self._replace_actions(presentation.actions)

    def _replace_actions(self, action_ids: tuple[str, ...]) -> None:
        while self._action_layout.count():
            item = self._action_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._action_buttons.clear()
        for action_id in action_ids:
            button = QPushButton(self._action_text(action_id), self._actions)
            button.setObjectName(f"inspector.action.{action_id}")
            button.clicked.connect(
                lambda _checked=False, requested=action_id: self.action_requested.emit(requested)
            )
            self._action_layout.addWidget(button)
            self._action_buttons[action_id] = button
        self._action_layout.addStretch(1)


@dataclass(frozen=True, slots=True)
class OperationPresentation:
    id: str
    label: str
    status: str
    actions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ResultPresentation:
    id: str
    label: str
    status: str
    actions: tuple[str, ...] = ()


class OperationsResultsPanel(QTabWidget):
    operation_action_requested = Signal(str, str)
    result_action_requested = Signal(str, str)

    TABS = ("operations", "results", "warnings", "logs", "reproducibility")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lists: dict[str, QListWidget] = {}
        labels = self._tab_labels()
        for name in self.TABS:
            widget = QListWidget()
            widget.addItem(self._placeholder_item(labels[name]))
            self._lists[name] = widget
            self.addTab(widget, labels[name])

    def clear_project(self) -> None:
        """Forget the rows of the project that closed: a project lists its own rows only.

        Rows name operations, results and records of one project. Kept after that project
        closed, they would offer actions nobody handles and mix with the rows of the next
        project, including the recovery rows of the one reopened.
        """
        labels = self._tab_labels()
        for name in self.TABS:
            self._lists[name].clear()
            self._lists[name].addItem(self._placeholder_item(labels[name]))

    @staticmethod
    def _tab_labels() -> dict[str, str]:
        return {
            "operations": tr("shell.panels.operations"),
            "results": tr("shell.panels.results"),
            "warnings": tr("shell.panels.warnings"),
            "logs": tr("shell.panels.logs"),
            "reproducibility": tr("shell.panels.reproducibility"),
        }

    @staticmethod
    def _placeholder_item(label: str) -> QListWidgetItem:
        return QListWidgetItem(tr("shell.panels.no_value0_yet", value0=label.lower()))

    def upsert_operation(self, item: OperationPresentation) -> None:
        self._upsert_action_row(
            "operations",
            item.id,
            f"{item.label} · {item.status}",
            item.actions,
            self.operation_action_requested.emit,
            "operation",
        )

    def upsert_result(self, item: ResultPresentation) -> None:
        self._upsert_action_row(
            "results",
            item.id,
            f"{item.label} · {item.status}",
            item.actions,
            self.result_action_requested.emit,
            "result",
        )

    def request_operation_action(self, operation_id: str, action_id: str) -> None:
        self._request_action(
            "operations", operation_id, action_id, self.operation_action_requested.emit
        )

    def request_result_action(self, result_id: str, action_id: str) -> None:
        self._request_action("results", result_id, action_id, self.result_action_requested.emit)

    def _request_action(
        self,
        tab_name: str,
        item_id: str,
        action_id: str,
        emit: Callable[[str, str], None],
    ) -> None:
        target = self._lists[tab_name]
        for row in range(target.count()):
            item = target.item(row)
            if item.data(Qt.ItemDataRole.UserRole) != item_id:
                continue
            actions = item.data(Qt.ItemDataRole.UserRole + 1)
            if not isinstance(actions, (tuple, list)) or action_id not in actions:
                raise ValueError(f"Operation action is unavailable: {action_id}")
            emit(item_id, action_id)
            return
        raise ValueError(f"{tab_name.removesuffix('s')} is not presented: {item_id}")

    def _upsert_action_row(
        self,
        tab_name: str,
        item_id: str,
        text: str,
        actions: tuple[str, ...],
        emit: Callable[[str, str], None],
        object_prefix: str,
    ) -> None:
        target = self._lists[tab_name]
        item = next(
            (
                target.item(row)
                for row in range(target.count())
                if target.item(row).data(Qt.ItemDataRole.UserRole) == item_id
            ),
            None,
        )
        if item is None:
            if target.count() == 1 and target.item(0).data(Qt.ItemDataRole.UserRole) is None:
                target.clear()
            item = QListWidgetItem()
            target.addItem(item)
        item.setText(text)
        item.setData(Qt.ItemDataRole.UserRole, item_id)
        item.setData(Qt.ItemDataRole.UserRole + 1, actions)
        previous = target.itemWidget(item)
        if previous is not None:
            target.removeItemWidget(item)
            previous.deleteLater()
        row_widget = QWidget(target)
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(4, 2, 4, 2)
        row_layout.addWidget(QLabel(text, row_widget), 1)
        for action_id in actions:
            button = QPushButton(panel_action_text(action_id), row_widget)
            button.setObjectName(f"{object_prefix}.{item_id}.{action_id}")
            button.clicked.connect(
                lambda _checked=False, current=item_id, action=action_id: emit(current, action)
            )
            row_layout.addWidget(button)
        target.setItemWidget(item, row_widget)
        item.setSizeHint(row_widget.sizeHint())

    def add_warning(self, message: str, *, critical: bool = False) -> None:
        self.add_warning_with_details(message, critical=critical)

    def add_warning_with_details(
        self,
        message: str,
        *,
        critical: bool = False,
        technical_details: str | None = None,
        diagnostic_id: str | None = None,
    ) -> None:
        target = self._lists["warnings"]
        if target.count() == 1 and target.item(0).data(Qt.ItemDataRole.UserRole) is None:
            target.clear()
        warning = QListWidgetItem(message)
        warning.setData(Qt.ItemDataRole.UserRole, diagnostic_id)
        warning.setData(Qt.ItemDataRole.UserRole + 1, technical_details)
        target.addItem(warning)
        if technical_details:
            logs = self._lists["logs"]
            if logs.count() == 1 and logs.item(0).data(Qt.ItemDataRole.UserRole) is None:
                logs.clear()
            log = QListWidgetItem(
                tr(
                    "shell.panels.value0_value1",
                    value0=diagnostic_id or tr("shell.panels.operation_details"),
                    value1=technical_details.splitlines()[0],
                )
            )
            log.setData(Qt.ItemDataRole.UserRole, diagnostic_id)
            log.setData(Qt.ItemDataRole.UserRole + 1, technical_details)
            log.setToolTip(technical_details)
            logs.addItem(log)
        if critical:
            self.setCurrentWidget(target)

    def latest_technical_details(self) -> str | None:
        logs = self._lists["logs"]
        if logs.count() == 0:
            return None
        value = logs.item(logs.count() - 1).data(Qt.ItemDataRole.UserRole + 1)
        return value if isinstance(value, str) else None
