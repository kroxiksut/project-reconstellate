"""Versioned archaeology-domain vocabulary and context contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.identifiers import EntityId

CONCEPT_REF_SCHEMA_VERSION = 1
VOCABULARY_SNAPSHOT_SCHEMA_VERSION = 1
VOCABULARY_QUERY_SCHEMA_VERSION = 1
ARCHAEOLOGICAL_CONTEXT_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class ConceptRef:
    id: EntityId
    preferred_label: str
    synonyms: tuple[str, ...]
    concept_type: str
    vocabulary_source: str
    vocabulary_version: str
    language: str
    is_local_only: bool
    external_uri: str | None = None
    deprecated: bool = False
    replacement_id: EntityId | None = None
    schema_version: int = CONCEPT_REF_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != CONCEPT_REF_SCHEMA_VERSION:
            raise ValueError(f"Unsupported ConceptRef schema version: {self.schema_version}")
        for label, value in (
            ("preferred label", self.preferred_label),
            ("concept type", self.concept_type),
            ("vocabulary source", self.vocabulary_source),
            ("vocabulary version", self.vocabulary_version),
            ("language", self.language),
        ):
            if not value.strip() or value != value.strip():
                raise ValueError(f"Concept {label} must be non-empty and trimmed")
        if tuple(sorted(set(self.synonyms), key=str.casefold)) != self.synonyms:
            raise ValueError("Concept synonyms must be unique and deterministically sorted")
        if any(not value.strip() or value != value.strip() for value in self.synonyms):
            raise ValueError("Concept synonyms must be non-empty and trimmed")
        if self.is_local_only and self.external_uri is not None:
            raise ValueError("A local-only concept must not invent an external URI")
        if self.external_uri is not None and not self.external_uri.strip():
            raise ValueError("Concept external URI must not be empty")
        if self.replacement_id == self.id:
            raise ValueError("A concept must not replace itself")
        if self.replacement_id is not None and not self.deprecated:
            raise ValueError("Only a deprecated concept may identify a replacement")


@dataclass(frozen=True, slots=True)
class VocabularySnapshot:
    id: EntityId
    vocabulary_source: str
    vocabulary_version: str
    concepts: tuple[ConceptRef, ...]
    content_hash: str
    created_at: datetime
    schema_version: int = VOCABULARY_SNAPSHOT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != VOCABULARY_SNAPSHOT_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported VocabularySnapshot schema version: {self.schema_version}"
            )
        if not self.vocabulary_source.strip() or not self.vocabulary_version.strip():
            raise ValueError("Vocabulary source and version must be non-empty")
        if not self.concepts:
            raise ValueError("Vocabulary snapshot requires concepts")
        ids = tuple(concept.id for concept in self.concepts)
        if ids != tuple(sorted(ids, key=str)) or len(ids) != len(set(ids)):
            raise ValueError("Vocabulary concepts must have unique deterministic id order")
        if any(
            concept.vocabulary_source != self.vocabulary_source
            or concept.vocabulary_version != self.vocabulary_version
            for concept in self.concepts
        ):
            raise ValueError("Every concept must belong to the snapshot source and version")
        if len(self.content_hash) != 64 or any(
            character not in "0123456789abcdef" for character in self.content_hash
        ):
            raise ValueError("Vocabulary content hash must be lowercase SHA-256")
        _validate_time(self.created_at, "Vocabulary snapshot")


@dataclass(frozen=True, slots=True)
class VocabularyQuery:
    snapshot_id: EntityId
    text: str | None = None
    allowed_concept_types: frozenset[str] = frozenset()
    locale: str | None = None
    limit: int = 20
    schema_version: int = VOCABULARY_QUERY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != VOCABULARY_QUERY_SCHEMA_VERSION:
            raise ValueError(f"Unsupported VocabularyQuery schema version: {self.schema_version}")
        if self.text is not None and (not self.text.strip() or self.text != self.text.strip()):
            raise ValueError("Vocabulary query text must be non-empty and trimmed")
        if any(not value.strip() or value != value.strip() for value in self.allowed_concept_types):
            raise ValueError("Allowed concept types must be non-empty and trimmed")
        if self.locale is not None and (
            not self.locale.strip() or self.locale != self.locale.strip()
        ):
            raise ValueError("Vocabulary query locale must be non-empty and trimmed")
        if not 1 <= self.limit <= 100:
            raise ValueError("Vocabulary query limit must be between 1 and 100")


class ContextRecordCharacter(StrEnum):
    RESEARCH_HYPOTHESIS = "research_hypothesis"
    IMPORTED_ASSERTION = "imported_assertion"


class ContextStatus(StrEnum):
    CANDIDATE = "candidate"
    PROBABLE = "probable"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class ChronologicalInterval:
    start_year: int
    end_year: int
    named_period_concept_id: EntityId | None = None

    def __post_init__(self) -> None:
        if self.start_year > self.end_year:
            raise ValueError("Chronological interval start must not follow its end")


@dataclass(frozen=True, slots=True)
class PlaceRef:
    label: str
    latitude: float | None = None
    longitude: float | None = None
    crs: str | None = None
    spatial_uncertainty_km: float | None = None
    external_uri: str | None = None

    def __post_init__(self) -> None:
        if not self.label.strip() or self.label != self.label.strip():
            raise ValueError("Place label must be non-empty and trimmed")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Place latitude and longitude must be supplied together")
        if self.latitude is not None:
            assert self.longitude is not None
            if not -90.0 <= self.latitude <= 90.0 or not -180.0 <= self.longitude <= 180.0:
                raise ValueError("Place coordinates are outside latitude/longitude bounds")
            if self.crs is None:
                raise ValueError("Geographic coordinates require an explicit CRS")
        if self.spatial_uncertainty_km is not None and (
            not isfinite(self.spatial_uncertainty_km) or self.spatial_uncertainty_km < 0.0
        ):
            raise ValueError("Place spatial uncertainty must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class ArchaeologicalContextHypothesis:
    id: EntityId
    revision_id: EntityId
    revision: int
    profile_id: EntityId
    culture_concept_ids: tuple[EntityId, ...]
    chronology: ChronologicalInterval | None
    place: PlaceRef | None
    character: ContextRecordCharacter
    source: str
    author_or_method: str
    status: ContextStatus
    confidence: float | None
    uncertainty_note: str | None
    created_at: datetime
    is_default_search_context: bool = False
    supersedes_revision_id: EntityId | None = None
    schema_version: int = ARCHAEOLOGICAL_CONTEXT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != ARCHAEOLOGICAL_CONTEXT_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported ArchaeologicalContextHypothesis schema version: {self.schema_version}"
            )
        if self.revision < 1:
            raise ValueError("Context hypothesis revision must be positive")
        if (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Context hypothesis predecessor is inconsistent with its revision")
        if not self.culture_concept_ids and self.chronology is None and self.place is None:
            raise ValueError("Context hypothesis requires culture, chronology or place evidence")
        if len(set(self.culture_concept_ids)) != len(self.culture_concept_ids):
            raise ValueError("Culture concept ids must be unique")
        if self.culture_concept_ids != tuple(sorted(self.culture_concept_ids, key=str)):
            raise ValueError("Culture concept ids must use deterministic order")
        for label, value in (("source", self.source), ("author or method", self.author_or_method)):
            if not value.strip() or value != value.strip():
                raise ValueError(f"Context {label} must be non-empty and trimmed")
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Context confidence must be between 0 and 1")
        if self.uncertainty_note is not None and not self.uncertainty_note.strip():
            raise ValueError("Context uncertainty note must not be empty")
        if self.status is ContextStatus.REJECTED and self.is_default_search_context:
            raise ValueError("A rejected context hypothesis cannot be the search default")
        _validate_time(self.created_at, "Context hypothesis")


@dataclass(frozen=True, slots=True)
class GeographicRadiusFilter:
    latitude: float
    longitude: float
    radius_km: float
    crs: str = "EPSG:4326"

    def __post_init__(self) -> None:
        if not -90.0 <= self.latitude <= 90.0 or not -180.0 <= self.longitude <= 180.0:
            raise ValueError("Geographic filter coordinates are outside bounds")
        if not isfinite(self.radius_km) or self.radius_km < 0.0:
            raise ValueError("Geographic filter radius must be finite and non-negative")
        if not self.crs.strip():
            raise ValueError("Geographic filter requires a CRS")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
