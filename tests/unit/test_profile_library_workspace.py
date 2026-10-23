from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication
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
from reconstellate_core.profile_lifecycle import ObservedProfileV2
from reconstellate_core.review import ProfileReviewDecision
from reconstellate_core.serialization import (
    observed_profile_v2_from_dict,
    profile_review_decision_from_dict,
)
from reconstellate_desktop.profile_library_workspace import ProfileLibraryWorkspace
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService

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


def make_service() -> AcceptedProfileLibraryService:
    observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
    decision = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
    second_observed = replace(
        observed,
        id=EntityId("observed-profile-v2-02"),
        profile=replace(observed.profile, id=EntityId("observed-geometry-v2-02")),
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
    return service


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
