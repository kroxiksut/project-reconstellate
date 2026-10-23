"""Qt workspace for the local accepted-profile catalogue and collections."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import ProfileLibraryQuery
from reconstellate_core.units import LengthUnit
from reconstellate_services.accepted_profile_library import (
    AcceptedProfileLibraryService,
    ProfileLibraryItem,
)

from reconstellate_desktop.localization import tr


class ProfileLibraryWorkspace(QWidget):
    """Browse and maintain accepted-profile metadata without accessing SQLite directly."""

    evidence_requested = Signal(object, object)

    def __init__(
        self,
        service: AcceptedProfileLibraryService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._items: dict[EntityId, ProfileLibraryItem] = {}

        self.text_filter = QLineEdit()
        self.text_filter.setPlaceholderText(
            tr("profile_library_workspace.search_name_tags_or_notes")
        )
        self.tags_filter = QLineEdit()
        self.tags_filter.setPlaceholderText(
            tr("profile_library_workspace.required_tags_comma_separated")
        )
        self.source_filter = QComboBox()
        self.unit_filter = QComboBox()
        self.collection_filter = QComboBox()
        self.profile_list = QListWidget()
        self.empty_label = QLabel(
            tr("profile_library_workspace.no_accepted_profiles_match_the_current_filters")
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.identity_label = QLabel(tr("profile_library_workspace.select_an_accepted_profile"))
        self.identity_label.setWordWrap(True)
        self.name_input = QLineEdit()
        self.tags_input = QLineEdit()
        self.notes_input = QLineEdit()
        self.membership_combo = QComboBox()
        self.save_metadata_button = QPushButton(
            tr("profile_library_workspace.save_metadata_revision")
        )
        self.add_membership_button = QPushButton(tr("profile_library_workspace.add_to_collection"))
        self.remove_membership_button = QPushButton(
            tr("profile_library_workspace.remove_from_collection")
        )
        self.create_collection_button = QPushButton(
            tr("profile_library_workspace.create_collection")
        )
        self.edit_collection_button = QPushButton(tr("profile_library_workspace.edit_collection"))
        self.reveal_evidence_button = QPushButton(
            tr("profile_library_workspace.reveal_source_evidence")
        )

        filters = QHBoxLayout()
        filters.addWidget(self.text_filter, 2)
        filters.addWidget(self.tags_filter, 2)
        filters.addWidget(self.source_filter)
        filters.addWidget(self.unit_filter)
        filters.addWidget(self.collection_filter)

        browser = QWidget()
        browser_layout = QVBoxLayout(browser)
        browser_layout.addLayout(filters)
        browser_layout.addWidget(self.profile_list, 1)
        browser_layout.addWidget(self.empty_label)

        inspector = QWidget()
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.addWidget(self.identity_label)
        form = QFormLayout()
        form.addRow(tr("profile_library_workspace.display_name"), self.name_input)
        form.addRow(tr("profile_library_workspace.tags"), self.tags_input)
        form.addRow(tr("profile_library_workspace.notes"), self.notes_input)
        form.addRow(tr("profile_library_workspace.collection"), self.membership_combo)
        inspector_layout.addLayout(form)
        inspector_layout.addWidget(self.save_metadata_button)
        inspector_layout.addWidget(self.add_membership_button)
        inspector_layout.addWidget(self.remove_membership_button)
        inspector_layout.addWidget(self.create_collection_button)
        inspector_layout.addWidget(self.edit_collection_button)
        inspector_layout.addWidget(self.reveal_evidence_button)
        inspector_layout.addStretch(1)

        splitter = QSplitter()
        splitter.addWidget(browser)
        splitter.addWidget(inspector)
        splitter.setStretchFactor(0, 2)
        layout = QVBoxLayout(self)
        layout.addWidget(splitter)

        self.text_filter.textChanged.connect(self.refresh)
        self.tags_filter.textChanged.connect(self.refresh)
        self.source_filter.currentIndexChanged.connect(self.refresh)
        self.unit_filter.currentIndexChanged.connect(self.refresh)
        self.collection_filter.currentIndexChanged.connect(self.refresh)
        self.profile_list.currentItemChanged.connect(self._show_selected)
        self.membership_combo.currentIndexChanged.connect(self._refresh_actions)
        self.save_metadata_button.clicked.connect(self._save_from_form)
        self.add_membership_button.clicked.connect(lambda: self._set_membership(True))
        self.remove_membership_button.clicked.connect(lambda: self._set_membership(False))
        self.create_collection_button.clicked.connect(self._create_collection_dialog)
        self.edit_collection_button.clicked.connect(self._edit_collection_dialog)
        self.reveal_evidence_button.clicked.connect(self.reveal_selected_evidence)
        self.refresh()

    @property
    def selected_profile_id(self) -> EntityId | None:
        item = self.profile_list.currentItem()
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return value if isinstance(value, EntityId) else None

    def reset_view(self) -> None:
        self.profile_list.scrollToTop()

    def clear_filters(self) -> None:
        controls = (
            self.text_filter,
            self.tags_filter,
            self.source_filter,
            self.unit_filter,
            self.collection_filter,
        )
        for control in controls:
            control.blockSignals(True)
        self.text_filter.clear()
        self.tags_filter.clear()
        self.source_filter.setCurrentIndex(0)
        self.unit_filter.setCurrentIndex(0)
        self.collection_filter.setCurrentIndex(0)
        for control in controls:
            control.blockSignals(False)
        self.refresh()

    @property
    def filter_text(self) -> str:
        return self.text_filter.text()

    def set_filter_text(self, value: str) -> None:
        self.text_filter.setText(value)

    def connect_evidence_requested(
        self,
        callback: Callable[[EntityId, EntityId], None],
    ) -> None:
        self.evidence_requested.connect(callback)

    def refresh(self, *_args) -> None:
        selected_id = self.selected_profile_id
        all_items = self._service.query()
        self._refresh_filter_options(all_items)
        query = ProfileLibraryQuery(
            collection_ids=self._selected_ids(self.collection_filter),
            source_ids=self._selected_ids(self.source_filter),
            units=self._selected_units(),
            required_tags=frozenset(self._parse_tags(self.tags_filter.text())),
            text=self.text_filter.text().strip() or None,
        )
        items = self._service.query(query)
        self._items = {item.metadata.profile_id: item for item in items}
        self.profile_list.blockSignals(True)
        self.profile_list.clear()
        selected_row = -1
        for row, item in enumerate(items):
            entry = QListWidgetItem(
                tr(
                    "profile_library_workspace.value0_value1_value2",
                    value0=item.metadata.display_name,
                    value1=item.metadata.unit.value,
                    value2=", ".join(item.metadata.tags) or "no tags",
                )
            )
            entry.setData(Qt.ItemDataRole.UserRole, item.metadata.profile_id)
            entry.setToolTip(
                tr(
                    "profile_library_workspace.profile_value0_evidence_value1_source_value2",
                    value0=item.metadata.profile_id,
                    value1=item.metadata.evidence_id,
                    value2=item.metadata.source_id,
                )
            )
            self.profile_list.addItem(entry)
            if item.metadata.profile_id == selected_id:
                selected_row = row
        self.profile_list.blockSignals(False)
        self.empty_label.setVisible(not items)
        if items:
            self.profile_list.setCurrentRow(selected_row if selected_row >= 0 else 0)
        else:
            self._clear_inspector()

    def save_selected_metadata(
        self,
        display_name: str,
        tags: tuple[str, ...],
        notes: str | None,
    ) -> None:
        profile_id = self._require_selected_profile_id()
        self._service.revise_metadata(
            profile_id,
            display_name=display_name,
            tags=tags,
            notes=notes,
        )
        self.refresh()

    def create_collection(self, name: str, description: str | None = None) -> EntityId:
        collection = self._service.create_collection(name, description)
        self.refresh()
        self._select_combo_id(self.membership_combo, collection.collection_id)
        return collection.collection_id

    def revise_collection(
        self,
        collection_id: EntityId,
        name: str,
        description: str | None,
    ) -> None:
        self._service.revise_collection(
            collection_id,
            name=name,
            description=description,
        )
        self.refresh()
        self._select_combo_id(self.membership_combo, collection_id)

    def set_selected_membership(self, collection_id: EntityId, *, active: bool) -> None:
        profile_id = self._require_selected_profile_id()
        self._service.set_membership(collection_id, profile_id, active=active)
        self.refresh()
        self._select_combo_id(self.membership_combo, collection_id)

    def reveal_selected_evidence(self) -> None:
        profile_id = self._require_selected_profile_id()
        item = self._items[profile_id]
        self.evidence_requested.emit(item.metadata.source_id, item.metadata.evidence_id)

    def _show_selected(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            self._clear_inspector()
            return
        profile_id = current.data(Qt.ItemDataRole.UserRole)
        item = self._items[profile_id]
        metadata = item.metadata
        self.identity_label.setText(
            tr(
                "profile_library_workspace.accepted_profile_value0_revision_value1_status_value2_source",
                value0=metadata.profile_id,
                value1=metadata.revision,
                value2=metadata.review_status.value,
                value3=metadata.source_id,
                value4=metadata.evidence_id,
                value5=metadata.review_decision_id,
                value6=metadata.coordinate_frame_id,
                value7=metadata.unit.value,
                value8=", ".join(map(str, item.collection_ids)) or "none",
            )
        )
        self.name_input.setText(metadata.display_name)
        self.tags_input.setText(", ".join(metadata.tags))
        self.notes_input.setText(metadata.notes or "")
        self._refresh_actions()

    def _refresh_filter_options(self, items: tuple[ProfileLibraryItem, ...]) -> None:
        selected_source = self.source_filter.currentData()
        selected_unit = self.unit_filter.currentData()
        selected_collection = self.collection_filter.currentData()
        self._replace_combo(
            self.source_filter,
            "All sources",
            tuple(sorted({item.metadata.source_id for item in items}, key=str)),
            selected_source,
        )
        self._replace_combo(
            self.unit_filter,
            "All units",
            tuple(sorted({item.metadata.unit for item in items}, key=lambda unit: unit.value)),
            selected_unit,
        )
        collections = self._service.list_collections()
        self._replace_combo(
            self.collection_filter,
            "All collections",
            tuple((item.collection_id, item.name) for item in collections),
            selected_collection,
        )
        self._replace_combo(
            self.membership_combo,
            "Choose collection",
            tuple((item.collection_id, item.name) for item in collections),
            self.membership_combo.currentData(),
        )

    @staticmethod
    def _replace_combo(
        combo: QComboBox,
        empty_label: str,
        values: tuple,
        selected,
    ) -> None:
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(empty_label, None)
        for value in values:
            if isinstance(value, tuple):
                data, label = value
            else:
                data, label = value, str(value.value if isinstance(value, LengthUnit) else value)
            combo.addItem(label, data)
        index = combo.findData(selected)
        combo.setCurrentIndex(max(index, 0))
        combo.blockSignals(False)

    @staticmethod
    def _selected_ids(combo: QComboBox) -> frozenset[EntityId]:
        value = combo.currentData()
        return frozenset() if value is None else frozenset({value})

    def _selected_units(self) -> frozenset[LengthUnit]:
        value = self.unit_filter.currentData()
        return frozenset() if value is None else frozenset({value})

    @staticmethod
    def _parse_tags(value: str) -> tuple[str, ...]:
        return tuple(sorted({part.strip().casefold() for part in value.split(",") if part.strip()}))

    @staticmethod
    def _select_combo_id(combo: QComboBox, entity_id: EntityId) -> None:
        index = combo.findData(entity_id)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _save_from_form(self) -> None:
        try:
            self.save_selected_metadata(
                self.name_input.text(),
                self._parse_tags(self.tags_input.text()),
                self.notes_input.text().strip() or None,
            )
        except ValueError as error:
            QMessageBox.warning(self, tr("profile_library_workspace.profile_library"), str(error))

    def _set_membership(self, active: bool) -> None:
        collection_id = self.membership_combo.currentData()
        if not isinstance(collection_id, EntityId):
            QMessageBox.warning(
                self,
                tr("profile_library_workspace.profile_library"),
                tr("profile_library_workspace.choose_a_profile_collection_first"),
            )
            return
        self.set_selected_membership(collection_id, active=active)

    def _create_collection_dialog(self) -> None:
        name, accepted = QInputDialog.getText(
            self,
            tr("profile_library_workspace.create_profile_collection"),
            tr("profile_library_workspace.name"),
        )
        if not accepted:
            return
        description, accepted = QInputDialog.getText(
            self,
            tr("profile_library_workspace.create_profile_collection"),
            tr("profile_library_workspace.description_optional"),
        )
        if not accepted:
            return
        try:
            self.create_collection(name, description.strip() or None)
        except ValueError as error:
            QMessageBox.warning(self, tr("profile_library_workspace.profile_library"), str(error))

    def _edit_collection_dialog(self) -> None:
        collection_id = self.membership_combo.currentData()
        if not isinstance(collection_id, EntityId):
            QMessageBox.warning(
                self,
                tr("profile_library_workspace.profile_library"),
                tr("profile_library_workspace.choose_a_profile_collection_first"),
            )
            return
        collection = next(
            item for item in self._service.list_collections() if item.collection_id == collection_id
        )
        name, accepted = QInputDialog.getText(
            self,
            tr("profile_library_workspace.edit_profile_collection"),
            tr("profile_library_workspace.name"),
            text=collection.name,
        )
        if not accepted:
            return
        description, accepted = QInputDialog.getText(
            self,
            tr("profile_library_workspace.edit_profile_collection"),
            tr("profile_library_workspace.description_optional"),
            text=collection.description or "",
        )
        if not accepted:
            return
        try:
            self.revise_collection(collection_id, name, description.strip() or None)
        except ValueError as error:
            QMessageBox.warning(self, tr("profile_library_workspace.profile_library"), str(error))

    def _refresh_actions(self, *_args) -> None:
        has_profile = self.selected_profile_id is not None
        collection_id = self.membership_combo.currentData()
        has_collection = isinstance(collection_id, EntityId)
        is_member = False
        if has_profile and has_collection:
            item = self._items[self._require_selected_profile_id()]
            is_member = collection_id in item.collection_ids
        self.save_metadata_button.setEnabled(has_profile)
        self.reveal_evidence_button.setEnabled(has_profile)
        self.add_membership_button.setEnabled(has_profile and has_collection and not is_member)
        self.remove_membership_button.setEnabled(has_profile and has_collection and is_member)
        self.edit_collection_button.setEnabled(has_collection)

    def _clear_inspector(self) -> None:
        self.identity_label.setText(tr("profile_library_workspace.select_an_accepted_profile"))
        self.name_input.clear()
        self.tags_input.clear()
        self.notes_input.clear()
        self._refresh_actions()

    def _require_selected_profile_id(self) -> EntityId:
        profile_id = self.selected_profile_id
        if profile_id is None:
            raise ValueError("Select an accepted profile first")
        return profile_id
