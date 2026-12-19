from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QPushButton
from reconstellate_core.library_sources import ReferenceProfileSourceKind
from reconstellate_desktop.localization import tr
from reconstellate_desktop.reference_corpus_dialog import (
    AddToReferenceCorpusDialog,
    ReferenceOrigin,
)


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    instance = QApplication.instance()
    if not isinstance(instance, QApplication):
        instance = QApplication([])
    return instance


REQUIRED_INPUTS = ("namespace_input", "record_id_input", "citation_input", "licence_input")


def fill(dialog: AddToReferenceCorpusDialog) -> None:
    dialog.source_kind_combo.setCurrentIndex(1)
    dialog.namespace_input.setText("doi:10.0000/example")
    dialog.record_id_input.setText("plate-4")
    dialog.citation_input.setText("Example 2026, plate 4")
    dialog.licence_input.setText("CC BY 4.0")


def test_the_form_is_complete_only_once_the_source_is_stated() -> None:
    dialog = AddToReferenceCorpusDialog("Bowl profile")
    try:
        add = dialog.findChild(QPushButton, "reference.add")
        assert add is not None
        # The reference starts from the profile's own name; the source is never prefilled.
        assert dialog.display_name_input.text() == "Bowl profile"
        assert add.isEnabled() is False
        assert dialog.origin() is None

        dialog.source_kind_combo.setCurrentIndex(1)

        assert add.isEnabled() is False
        for name in REQUIRED_INPUTS:
            getattr(dialog, name).setText("   ")
        assert add.isEnabled() is False

        fill(dialog)

        assert add.isEnabled()
        assert dialog.origin() == ReferenceOrigin(
            display_name="Bowl profile",
            source_kind=ReferenceProfileSourceKind.PUBLICATION,
            source_namespace="doi:10.0000/example",
            source_record_id="plate-4",
            source_citation="Example 2026, plate 4",
            licence_statement="CC BY 4.0",
        )

        dialog.display_name_input.setText("  Bowl type 12  ")
        dialog.tags_input.setText("Bowl, publication, bowl")
        dialog.uri_input.setText(" https://doi.org/10.0000/example ")

        assert dialog.origin() == ReferenceOrigin(
            display_name="Bowl type 12",
            source_kind=ReferenceProfileSourceKind.PUBLICATION,
            source_namespace="doi:10.0000/example",
            source_record_id="plate-4",
            source_citation="Example 2026, plate 4",
            licence_statement="CC BY 4.0",
            tags=("bowl", "publication"),
            source_uri="https://doi.org/10.0000/example",
        )

        # Emptying any required field closes the form again.
        dialog.licence_input.clear()

        assert add.isEnabled() is False
        assert dialog.origin() is None
    finally:
        dialog.deleteLater()


def test_every_source_kind_is_offered_and_named() -> None:
    dialog = AddToReferenceCorpusDialog("Bowl profile")
    try:
        combo = dialog.source_kind_combo

        offered = []
        for index in range(1, combo.count()):
            combo.setCurrentIndex(index)
            offered.append((combo.itemText(index), dialog.selected_source_kind()))
        # Choosing an entry yields exactly the kind it names.
        assert offered == [
            (
                tr("reference_corpus_dialog.kind.publication"),
                ReferenceProfileSourceKind.PUBLICATION,
            ),
            (
                tr("reference_corpus_dialog.kind.reference_object"),
                ReferenceProfileSourceKind.REFERENCE_OBJECT,
            ),
            (
                tr("reference_corpus_dialog.kind.reference_corpus"),
                ReferenceProfileSourceKind.REFERENCE_CORPUS,
            ),
        ]
        combo.setCurrentIndex(0)

        assert combo.itemText(0) == tr("reference_corpus_dialog.choose_source_kind")
        assert dialog.selected_source_kind() is None
    finally:
        dialog.deleteLater()
