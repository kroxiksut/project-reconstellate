"""Form that gathers the source description of a linked reference profile.

The dialog collects text and hands it back as one typed value. Whether a profile may
join the corpus, and what the record becomes, is decided by the application service.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from reconstellate_core.library_sources import ReferenceProfileSourceKind

from reconstellate_desktop.localization import resolve_translation_key, tr

_SOURCE_KIND_KEYS = {
    ReferenceProfileSourceKind.PUBLICATION: "reference_corpus_dialog.kind.publication",
    ReferenceProfileSourceKind.REFERENCE_OBJECT: "reference_corpus_dialog.kind.reference_object",
    ReferenceProfileSourceKind.REFERENCE_CORPUS: "reference_corpus_dialog.kind.reference_corpus",
}


@dataclass(frozen=True, slots=True)
class ReferenceOrigin:
    """What the researcher states about the source of one linked profile."""

    display_name: str
    source_kind: ReferenceProfileSourceKind
    source_namespace: str
    source_record_id: str
    source_citation: str
    licence_statement: str
    tags: tuple[str, ...] = ()
    source_uri: str | None = None


class AddToReferenceCorpusDialog(QDialog):
    def __init__(self, profile_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("reference.dialog")
        self.setWindowTitle(tr("reference_corpus_dialog.title"))
        intro = QLabel(tr("reference_corpus_dialog.intro_value0", value0=profile_name), self)
        intro.setWordWrap(True)

        self.display_name_input = QLineEdit(profile_name, self)
        self.display_name_input.setObjectName("reference.display_name")
        self.source_kind_combo = QComboBox(self)
        self.source_kind_combo.setObjectName("reference.source_kind")
        self.source_kind_combo.addItem(tr("reference_corpus_dialog.choose_source_kind"), None)
        # Qt hands a StrEnum back from item data as a plain string, so the kind is read by
        # position and never from the data.
        for kind, key in _SOURCE_KIND_KEYS.items():
            self.source_kind_combo.addItem(resolve_translation_key(key), None)
        self.namespace_input = QLineEdit(self)
        self.namespace_input.setObjectName("reference.namespace")
        self.record_id_input = QLineEdit(self)
        self.record_id_input.setObjectName("reference.record_id")
        self.citation_input = QLineEdit(self)
        self.citation_input.setObjectName("reference.citation")
        self.licence_input = QLineEdit(self)
        self.licence_input.setObjectName("reference.licence")
        self.uri_input = QLineEdit(self)
        self.uri_input.setObjectName("reference.uri")
        self.tags_input = QLineEdit(self)
        self.tags_input.setObjectName("reference.tags")

        form = QFormLayout()
        form.addRow(tr("reference_corpus_dialog.display_name"), self.display_name_input)
        form.addRow(tr("reference_corpus_dialog.source_kind"), self.source_kind_combo)
        form.addRow(tr("reference_corpus_dialog.source_namespace"), self.namespace_input)
        form.addRow(tr("reference_corpus_dialog.source_record_id"), self.record_id_input)
        form.addRow(tr("reference_corpus_dialog.source_citation"), self.citation_input)
        form.addRow(tr("reference_corpus_dialog.licence_statement"), self.licence_input)
        form.addRow(tr("reference_corpus_dialog.source_uri_optional"), self.uri_input)
        form.addRow(tr("reference_corpus_dialog.tags_optional"), self.tags_input)

        hint = QLabel(tr("reference_corpus_dialog.origin_hint"), self)
        hint.setWordWrap(True)
        self.add_button = QPushButton(tr("reference_corpus_dialog.add"), self)
        self.add_button.setObjectName("reference.add")
        self.add_button.setDefault(True)
        cancel_button = QPushButton(tr("reference_corpus_dialog.cancel"), self)
        cancel_button.setObjectName("reference.cancel")
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel_button)
        buttons.addWidget(self.add_button)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addLayout(buttons)

        for control in self._required_inputs():
            control.textChanged.connect(self._refresh_actions)
        self.source_kind_combo.currentIndexChanged.connect(self._refresh_actions)
        cancel_button.clicked.connect(self.reject)
        self.add_button.clicked.connect(self.accept)
        self._refresh_actions()

    def origin(self) -> ReferenceOrigin | None:
        """The stated source, or None while a required field is empty."""
        kind = self.selected_source_kind()
        if kind is None:
            return None
        texts = [control.text().strip() for control in self._required_inputs()]
        if not all(texts):
            return None
        display_name, namespace, record_id, citation, licence = texts
        return ReferenceOrigin(
            display_name=display_name,
            source_kind=kind,
            source_namespace=namespace,
            source_record_id=record_id,
            source_citation=citation,
            licence_statement=licence,
            tags=tuple(
                sorted(
                    {
                        part.strip().casefold()
                        for part in self.tags_input.text().split(",")
                        if part.strip()
                    }
                )
            ),
            source_uri=self.uri_input.text().strip() or None,
        )

    def selected_source_kind(self) -> ReferenceProfileSourceKind | None:
        """The chosen kind; the first entry is the prompt and not a choice."""
        index = self.source_kind_combo.currentIndex() - 1
        if not 0 <= index < len(_SOURCE_KIND_KEYS):
            return None
        return tuple(_SOURCE_KIND_KEYS)[index]

    def _required_inputs(self) -> tuple[QLineEdit, ...]:
        return (
            self.display_name_input,
            self.namespace_input,
            self.record_id_input,
            self.citation_input,
            self.licence_input,
        )

    def _refresh_actions(self, *_args) -> None:
        self.add_button.setEnabled(self.origin() is not None)
