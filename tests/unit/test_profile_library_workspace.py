from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    VocabularySnapshot,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import (
    LibraryProfileMetadata,
    ProfileCollectionMembershipRevision,
    ProfileCollectionRevision,
)
from reconstellate_core.library_sources import ReferenceProfileRecord, ReferenceProfileSourceKind
from reconstellate_core.profile_lifecycle import ObservedProfileV2
from reconstellate_core.review import ProfileReviewDecision
from reconstellate_core.serialization import (
    observed_profile_v2_from_dict,
    profile_review_decision_from_dict,
)
from reconstellate_core.units import LengthUnit
from reconstellate_desktop.localization import tr
from reconstellate_desktop.profile_library_workspace import ProfileLibraryWorkspace
from reconstellate_desktop.reference_corpus_dialog import (
    AddToReferenceCorpusDialog,
    ReferenceOrigin,
)
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.library_sources import ReferenceProfileImportService

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


class LibraryRepository:
    def __init__(
        self,
        observed: tuple[ObservedProfileV2, ...],
        decisions: tuple[ProfileReviewDecision, ...],
    ) -> None:
        self.observed = {item.id: item for item in observed}
        self.decisions = {item.id: item for item in decisions}
        self.metadata: dict[EntityId, list[LibraryProfileMetadata]] = {}
        self.collections: dict[EntityId, list[ProfileCollectionRevision]] = {}
        self.memberships: dict[EntityId, list[ProfileCollectionMembershipRevision]] = {}
        self.snapshots: dict[EntityId, VocabularySnapshot] = {}
        self.contexts: dict[EntityId, list[ArchaeologicalContextHypothesis]] = {}
        self.references: dict[EntityId, ReferenceProfileRecord] = {}

    def append_profile_metadata(
        self,
        metadata: LibraryProfileMetadata,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        current = self.get_profile_metadata(metadata.profile_id)
        actual = None if current is None else current.revision_id
        if actual != expected_predecessor_id:
            raise ValueError("profile metadata revision conflict")
        self.metadata.setdefault(metadata.profile_id, []).append(metadata)

    def get_profile_metadata(self, profile_id: EntityId) -> LibraryProfileMetadata | None:
        revisions = self.metadata.get(profile_id, [])
        return None if not revisions else revisions[-1]

    def list_profile_metadata(self) -> tuple[LibraryProfileMetadata, ...]:
        return tuple(revisions[-1] for revisions in self.metadata.values())

    def append_collection_revision(
        self,
        collection: ProfileCollectionRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        current = self.get_collection(collection.collection_id)
        actual = None if current is None else current.revision_id
        if actual != expected_predecessor_id:
            raise ValueError("collection revision conflict")
        self.collections.setdefault(collection.collection_id, []).append(collection)

    def get_collection(self, collection_id: EntityId) -> ProfileCollectionRevision | None:
        revisions = self.collections.get(collection_id, [])
        return None if not revisions else revisions[-1]

    def list_collections(self) -> tuple[ProfileCollectionRevision, ...]:
        return tuple(revisions[-1] for revisions in self.collections.values())

    def append_membership_revision(
        self,
        membership: ProfileCollectionMembershipRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        revisions = self.memberships.setdefault(membership.membership_id, [])
        actual = None if not revisions else revisions[-1].revision_id
        if actual != expected_predecessor_id:
            raise ValueError("membership revision conflict")
        revisions.append(membership)

    def get_membership(
        self, collection_id: EntityId, profile_id: EntityId
    ) -> ProfileCollectionMembershipRevision | None:
        return next(
            (
                revisions[-1]
                for revisions in self.memberships.values()
                if revisions[-1].collection_id == collection_id
                and revisions[-1].profile_id == profile_id
            ),
            None,
        )

    def list_memberships(self) -> tuple[ProfileCollectionMembershipRevision, ...]:
        return tuple(revisions[-1] for revisions in self.memberships.values())

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None:
        return self.observed.get(profile_id)

    def save_reference_profile(self, record: ReferenceProfileRecord) -> None:
        if record.id in self.references:
            raise ValueError("Reference profile already exists")
        for existing in self.references.values():
            if existing.origin_fingerprint == record.origin_fingerprint:
                raise ValueError("Reference profile origin fingerprint already exists")
            if (
                existing.source_namespace == record.source_namespace
                and existing.source_record_id == record.source_record_id
            ):
                raise ValueError("Reference profile source record already exists")
        self.references[record.id] = record

    def get_reference_profile(self, reference_id: EntityId) -> ReferenceProfileRecord | None:
        return self.references.get(reference_id)

    def list_reference_profiles(self) -> tuple[ReferenceProfileRecord, ...]:
        return tuple(self.references.values())

    def get_review_decision(self, decision_id: EntityId) -> ProfileReviewDecision | None:
        return self.decisions.get(decision_id)

    def save_vocabulary_snapshot(self, snapshot: VocabularySnapshot) -> None:
        self.snapshots[snapshot.id] = snapshot

    def get_vocabulary_snapshot(self, snapshot_id: EntityId) -> VocabularySnapshot | None:
        return self.snapshots.get(snapshot_id)

    def list_vocabulary_snapshots(self) -> tuple[VocabularySnapshot, ...]:
        return tuple(self.snapshots.values())

    def append_context_hypothesis(
        self,
        hypothesis: ArchaeologicalContextHypothesis,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        revisions = self.contexts.setdefault(hypothesis.id, [])
        actual = None if not revisions else revisions[-1].revision_id
        if actual != expected_predecessor_id:
            raise ValueError("context revision conflict")
        revisions.append(hypothesis)

    def get_context_hypothesis(
        self, hypothesis_id: EntityId
    ) -> ArchaeologicalContextHypothesis | None:
        revisions = self.contexts.get(hypothesis_id, [])
        return None if not revisions else revisions[-1]

    def list_context_hypotheses(
        self, profile_id: EntityId | None = None
    ) -> tuple[ArchaeologicalContextHypothesis, ...]:
        current = tuple(revisions[-1] for revisions in self.contexts.values())
        if profile_id is None:
            return current
        return tuple(item for item in current if item.profile_id == profile_id)


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    instance = QApplication.instance()
    if not isinstance(instance, QApplication):
        instance = QApplication([])
    return instance


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_catalogue(
    *, second_unit: LengthUnit = LengthUnit.MILLIMETRE
) -> tuple[AcceptedProfileLibraryService, LibraryRepository]:
    observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
    decision = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
    second_observed = replace(
        observed,
        id=EntityId("observed-profile-v2-02"),
        profile=replace(observed.profile, id=EntityId("observed-geometry-v2-02"), unit=second_unit),
    )
    second_decision = replace(
        decision,
        id=EntityId("decision-v2-02"),
        candidate_id=EntityId("candidate-v2-02"),
        resulting_profile_id=second_observed.id,
    )
    repository = LibraryRepository(
        (observed, second_observed),
        (decision, second_decision),
    )
    service = AcceptedProfileLibraryService(repository)
    service.register_accepted(
        observed,
        decision,
        EntityId("source-v2-01"),
        "Bowl profile",
        tags=("bowl", "publication"),
        notes="Main catalogue sheet",
    )
    service.register_accepted(
        second_observed,
        second_decision,
        EntityId("source-v2-02"),
        "Cup profile",
        tags=("cup",),
    )
    return service, repository


def make_service() -> AcceptedProfileLibraryService:
    return make_catalogue()[0]


REFERENCE_ORIGIN = ReferenceOrigin(
    display_name="Bowl type 12",
    source_kind=ReferenceProfileSourceKind.PUBLICATION,
    source_namespace="doi:10.0000/example",
    source_record_id="plate-4-profile-12",
    source_citation="Example 2026, plate 4:12",
    licence_statement="CC BY 4.0",
    tags=("bowl",),
)


def test_library_workspace_filters_edits_collections_and_reveals_evidence() -> None:
    service = make_service()
    widget = ProfileLibraryWorkspace(service)
    evidence_requests: list[tuple[EntityId, EntityId]] = []
    widget.evidence_requested.connect(
        lambda source_id, evidence_id: evidence_requests.append((source_id, evidence_id))
    )
    try:
        assert widget.profile_list.count() == 2
        widget.text_filter.setText("Bowl")
        assert widget.profile_list.count() == 1
        assert widget.selected_profile_id is not None

        widget.save_selected_metadata(
            "Bowl profile revised",
            ("bowl", "checked"),
            "Updated note",
        )
        selected = service.get(widget.selected_profile_id)
        assert selected is not None
        assert selected.metadata.revision == 2
        assert selected.metadata.display_name == "Bowl profile revised"

        collection_id = widget.create_collection("Comparison set", "Local working group")
        widget.revise_collection(collection_id, "Comparison set A", "Revised group")
        collection = next(
            item for item in service.list_collections() if item.collection_id == collection_id
        )
        assert collection.revision == 2
        assert collection.name == "Comparison set A"
        widget.set_selected_membership(collection_id, active=True)
        selected = service.get(widget.selected_profile_id)
        assert selected is not None
        assert selected.collection_ids == (collection_id,)
        assert widget.remove_membership_button.isEnabled()

        widget.reveal_selected_evidence()
        assert evidence_requests == [(selected.metadata.source_id, selected.metadata.evidence_id)]

        widget.collection_filter.setCurrentIndex(widget.collection_filter.findData(collection_id))
        assert widget.profile_list.count() == 1
        widget.set_selected_membership(collection_id, active=False)
        assert widget.profile_list.count() == 0
        assert not widget.empty_label.isHidden()

        reopened = ProfileLibraryWorkspace(service)
        try:
            reopened.text_filter.setText("revised")
            assert reopened.profile_list.count() == 1
            assert "Revision: 2" in reopened.identity_label.text()
            assert reopened.collection_filter.findText("Comparison set A") >= 0
        finally:
            reopened.deleteLater()
    finally:
        widget.deleteLater()


def test_library_workspace_combines_tag_source_and_unit_filters() -> None:
    widget = ProfileLibraryWorkspace(make_service())
    try:
        widget.tags_filter.setText("publication, bowl")
        assert widget.profile_list.count() == 1
        source_id = EntityId("source-v2-01")
        widget.source_filter.setCurrentIndex(widget.source_filter.findData(source_id))
        assert widget.profile_list.count() == 1
        widget.unit_filter.setCurrentIndex(1)
        assert widget.profile_list.count() == 1
        widget.tags_filter.setText("missing")
        assert widget.profile_list.count() == 0
    finally:
        widget.deleteLater()


def test_library_workspace_clear_filters_is_one_non_destructive_view_command() -> None:
    widget = ProfileLibraryWorkspace(make_service())
    try:
        widget.text_filter.setText("Bowl")
        widget.tags_filter.setText("publication")
        widget.source_filter.setCurrentIndex(1)
        assert widget.profile_list.count() <= 1

        widget.clear_filters()

        assert widget.text_filter.text() == ""
        assert widget.tags_filter.text() == ""
        assert widget.source_filter.currentIndex() == 0
        assert widget.unit_filter.currentIndex() == 0
        assert widget.collection_filter.currentIndex() == 0
        assert widget.profile_list.count() == 2
    finally:
        widget.deleteLater()


def test_a_selected_profile_joins_the_reference_corpus_and_the_library_shows_it() -> None:
    service, repository = make_catalogue()
    imports = ReferenceProfileImportService(repository, id_factory=lambda: EntityId("reference-1"))
    widget = ProfileLibraryWorkspace(service, imports)
    changes: list[int] = []
    widget.connect_entities_changed(lambda: changes.append(1))
    try:
        selected = widget.selected_profile_id
        button = widget.add_reference_button
        state = widget.reference_state_label
        assert selected is not None and button.isEnabled() and not button.isHidden()
        assert state.text() == tr("profile_library_workspace.not_in_reference_corpus")

        record = widget.link_selected_to_corpus(REFERENCE_ORIGIN)

        assert imports.get(EntityId("reference-1")) == record
        assert record.reference.observed_profile_id == selected
        assert not button.isEnabled()
        in_corpus = tr(
            "profile_library_workspace.in_reference_corpus_value0_value1_value2",
            value0="Bowl type 12",
            value1="doi:10.0000/example",
            value2="plate-4-profile-12",
        )
        assert state.text() == in_corpus
        assert changes == [1]

        # The other profile can still join.
        widget.profile_list.setCurrentRow(1)
        assert button.isEnabled()
        assert state.text() == tr("profile_library_workspace.not_in_reference_corpus")

        reopened = ProfileLibraryWorkspace(service, imports)
        try:
            assert reopened.add_reference_button.isEnabled() is False
            assert reopened.reference_state_label.text() == in_corpus
        finally:
            reopened.deleteLater()
    finally:
        widget.deleteLater()


def test_the_same_profile_is_not_linked_twice_and_the_reason_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, repository = make_catalogue()
    imports = ReferenceProfileImportService(repository)
    widget = ProfileLibraryWorkspace(service, imports)
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: warnings.append(_args[2]))
    monkeypatch.setattr(
        AddToReferenceCorpusDialog, "exec", lambda _self: QDialog.DialogCode.Accepted
    )
    monkeypatch.setattr(AddToReferenceCorpusDialog, "origin", lambda _self: REFERENCE_ORIGIN)
    try:
        widget.request_add_to_reference_corpus()
        (first,) = imports.list()

        widget.request_add_to_reference_corpus()

        assert imports.list() == (first,)
        assert warnings == ["Accepted profile is already in the reference corpus"]
    finally:
        widget.deleteLater()


def test_a_cancelled_or_incomplete_form_links_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository = make_catalogue()
    imports = ReferenceProfileImportService(repository)
    widget = ProfileLibraryWorkspace(service, imports)
    changes: list[int] = []
    widget.connect_entities_changed(lambda: changes.append(1))
    stated_origin = AddToReferenceCorpusDialog.origin
    try:
        # A rejected dialog links nothing, even when its form was complete.
        monkeypatch.setattr(
            AddToReferenceCorpusDialog, "exec", lambda _self: QDialog.DialogCode.Rejected
        )
        monkeypatch.setattr(AddToReferenceCorpusDialog, "origin", lambda _self: REFERENCE_ORIGIN)
        widget.request_add_to_reference_corpus()
        assert imports.list() == ()
        assert changes == []

        # A confirmed form that was never filled states no source.
        monkeypatch.setattr(
            AddToReferenceCorpusDialog, "exec", lambda _self: QDialog.DialogCode.Accepted
        )
        monkeypatch.setattr(AddToReferenceCorpusDialog, "origin", stated_origin)
        widget.request_add_to_reference_corpus()

        assert imports.list() == ()
        assert changes == []
    finally:
        widget.deleteLater()


def test_a_profile_in_pixels_cannot_join_the_reference_corpus() -> None:
    service, repository = make_catalogue(second_unit=LengthUnit.PIXEL)
    widget = ProfileLibraryWorkspace(service, ReferenceProfileImportService(repository))
    try:
        widget.profile_list.setCurrentRow(1)

        assert widget.add_reference_button.isEnabled() is False
        assert widget.reference_state_label.text() == tr(
            "profile_library_workspace.reference_needs_physical_unit"
        )
        with pytest.raises(ValueError, match="physical unit"):
            widget.link_selected_to_corpus(REFERENCE_ORIGIN)
    finally:
        widget.deleteLater()


def test_without_the_import_service_the_library_offers_no_reference_command() -> None:
    widget = ProfileLibraryWorkspace(make_service())
    try:
        assert widget.add_reference_button.isHidden()
        assert widget.reference_state_label.isHidden()
        with pytest.raises(RuntimeError, match="unavailable"):
            widget.link_selected_to_corpus(REFERENCE_ORIGIN)
    finally:
        widget.deleteLater()
