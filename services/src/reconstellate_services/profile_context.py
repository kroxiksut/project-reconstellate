"""Offline vocabulary and archaeological-context application services."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime

from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    ChronologicalInterval,
    ConceptRef,
    ContextRecordCharacter,
    ContextStatus,
    PlaceRef,
    VocabularyQuery,
    VocabularySnapshot,
)
from reconstellate_core.archaeology_serialization import concept_ref_to_dict
from reconstellate_core.identifiers import EntityId

from reconstellate_services.repositories import ProfileLibraryRepository


class VocabularyService:
    """Create immutable snapshots and query them without network access."""

    def __init__(
        self,
        repository: ProfileLibraryRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_snapshot(
        self,
        vocabulary_source: str,
        vocabulary_version: str,
        concepts: tuple[ConceptRef, ...],
    ) -> VocabularySnapshot:
        ordered = tuple(sorted(concepts, key=lambda concept: str(concept.id)))
        canonical = json.dumps(
            [concept_ref_to_dict(concept) for concept in ordered],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        snapshot = VocabularySnapshot(
            id=self._id_factory(),
            vocabulary_source=vocabulary_source.strip(),
            vocabulary_version=vocabulary_version.strip(),
            concepts=ordered,
            content_hash=hashlib.sha256(canonical).hexdigest(),
            created_at=self._clock(),
        )
        self._repository.save_vocabulary_snapshot(snapshot)
        return snapshot

    def query(self, query: VocabularyQuery) -> tuple[ConceptRef, ...]:
        snapshot = self._repository.get_vocabulary_snapshot(query.snapshot_id)
        if snapshot is None:
            raise ValueError("Vocabulary snapshot does not exist")
        needle = None if query.text is None else query.text.casefold()
        result = []
        for concept in snapshot.concepts:
            if concept.deprecated:
                continue
            if (
                query.allowed_concept_types
                and concept.concept_type not in query.allowed_concept_types
            ):
                continue
            if query.locale is not None and concept.language.casefold() != query.locale.casefold():
                continue
            if needle is not None:
                labels = (concept.preferred_label, *concept.synonyms)
                if not any(needle in label.casefold() for label in labels):
                    continue
            result.append(concept)
        return tuple(
            sorted(
                result,
                key=lambda concept: (concept.preferred_label.casefold(), str(concept.id)),
            )[: query.limit]
        )


class ProfileContextService:
    """Manage parallel, sourced context hypotheses for accepted profiles."""

    def __init__(
        self,
        repository: ProfileLibraryRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create(
        self,
        profile_id: EntityId,
        *,
        culture_concept_ids: tuple[EntityId, ...] = (),
        chronology: ChronologicalInterval | None = None,
        place: PlaceRef | None = None,
        character: ContextRecordCharacter = ContextRecordCharacter.RESEARCH_HYPOTHESIS,
        source: str,
        author_or_method: str,
        status: ContextStatus = ContextStatus.CANDIDATE,
        confidence: float | None = None,
        uncertainty_note: str | None = None,
        is_default_search_context: bool = False,
    ) -> ArchaeologicalContextHypothesis:
        hypothesis = ArchaeologicalContextHypothesis(
            id=self._id_factory(),
            revision_id=self._id_factory(),
            revision=1,
            profile_id=profile_id,
            culture_concept_ids=tuple(sorted(set(culture_concept_ids), key=str)),
            chronology=chronology,
            place=place,
            character=character,
            source=source.strip(),
            author_or_method=author_or_method.strip(),
            status=status,
            confidence=confidence,
            uncertainty_note=(None if uncertainty_note is None else uncertainty_note.strip()),
            created_at=self._clock(),
            is_default_search_context=is_default_search_context,
        )
        self._repository.append_context_hypothesis(hypothesis, None)
        return hypothesis

    def revise(
        self,
        hypothesis_id: EntityId,
        *,
        culture_concept_ids: tuple[EntityId, ...],
        chronology: ChronologicalInterval | None,
        place: PlaceRef | None,
        character: ContextRecordCharacter,
        source: str,
        author_or_method: str,
        status: ContextStatus,
        confidence: float | None,
        uncertainty_note: str | None,
        is_default_search_context: bool,
    ) -> ArchaeologicalContextHypothesis:
        current = self._repository.get_context_hypothesis(hypothesis_id)
        if current is None:
            raise ValueError("Context hypothesis does not exist")
        revised = replace(
            current,
            revision_id=self._id_factory(),
            revision=current.revision + 1,
            supersedes_revision_id=current.revision_id,
            culture_concept_ids=tuple(sorted(set(culture_concept_ids), key=str)),
            chronology=chronology,
            place=place,
            character=character,
            source=source.strip(),
            author_or_method=author_or_method.strip(),
            status=status,
            confidence=confidence,
            uncertainty_note=(None if uncertainty_note is None else uncertainty_note.strip()),
            created_at=self._clock(),
            is_default_search_context=is_default_search_context,
        )
        self._repository.append_context_hypothesis(revised, current.revision_id)
        return revised

    def list(self, profile_id: EntityId) -> tuple[ArchaeologicalContextHypothesis, ...]:
        return self._repository.list_context_hypotheses(profile_id)
