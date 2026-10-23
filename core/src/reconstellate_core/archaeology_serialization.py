"""Canonical mappings for offline vocabularies and archaeological context."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    ChronologicalInterval,
    ConceptRef,
    ContextRecordCharacter,
    ContextStatus,
    PlaceRef,
    VocabularySnapshot,
)
from reconstellate_core.identifiers import EntityId


def _required(payload: Mapping[str, Any], name: str, expected: type) -> Any:
    value = payload.get(name)
    if not isinstance(value, expected):
        raise ValueError(f"{name} must be {expected.__name__}")
    return value


def _optional_string(payload: Mapping[str, Any], name: str) -> str | None:
    value = payload.get(name)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{name} must be a string or null")
    return value


def _optional_id(payload: Mapping[str, Any], name: str) -> EntityId | None:
    value = _optional_string(payload, name)
    return None if value is None else EntityId(value)


def concept_ref_to_dict(value: ConceptRef) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "preferred_label": value.preferred_label,
        "synonyms": list(value.synonyms),
        "concept_type": value.concept_type,
        "vocabulary_source": value.vocabulary_source,
        "vocabulary_version": value.vocabulary_version,
        "language": value.language,
        "is_local_only": value.is_local_only,
        "external_uri": value.external_uri,
        "deprecated": value.deprecated,
        "replacement_id": None if value.replacement_id is None else str(value.replacement_id),
    }


def concept_ref_from_dict(payload: Mapping[str, Any]) -> ConceptRef:
    synonyms = _required(payload, "synonyms", list)
    if any(not isinstance(value, str) for value in synonyms):
        raise ValueError("synonyms must contain strings")
    return ConceptRef(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        preferred_label=_required(payload, "preferred_label", str),
        synonyms=tuple(synonyms),
        concept_type=_required(payload, "concept_type", str),
        vocabulary_source=_required(payload, "vocabulary_source", str),
        vocabulary_version=_required(payload, "vocabulary_version", str),
        language=_required(payload, "language", str),
        is_local_only=bool(_required(payload, "is_local_only", bool)),
        external_uri=_optional_string(payload, "external_uri"),
        deprecated=bool(_required(payload, "deprecated", bool)),
        replacement_id=_optional_id(payload, "replacement_id"),
    )


def vocabulary_snapshot_to_dict(value: VocabularySnapshot) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "vocabulary_source": value.vocabulary_source,
        "vocabulary_version": value.vocabulary_version,
        "concepts": [concept_ref_to_dict(concept) for concept in value.concepts],
        "content_hash": value.content_hash,
        "created_at": value.created_at.isoformat(),
    }


def vocabulary_snapshot_from_dict(payload: Mapping[str, Any]) -> VocabularySnapshot:
    concepts = _required(payload, "concepts", list)
    if any(not isinstance(value, Mapping) for value in concepts):
        raise ValueError("concepts must contain objects")
    return VocabularySnapshot(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        vocabulary_source=_required(payload, "vocabulary_source", str),
        vocabulary_version=_required(payload, "vocabulary_version", str),
        concepts=tuple(concept_ref_from_dict(value) for value in concepts),
        content_hash=_required(payload, "content_hash", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def archaeological_context_to_dict(value: ArchaeologicalContextHypothesis) -> dict[str, Any]:
    chronology = value.chronology
    place = value.place
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "profile_id": str(value.profile_id),
        "culture_concept_ids": [str(concept_id) for concept_id in value.culture_concept_ids],
        "chronology": None
        if chronology is None
        else {
            "start_year": chronology.start_year,
            "end_year": chronology.end_year,
            "named_period_concept_id": (
                None
                if chronology.named_period_concept_id is None
                else str(chronology.named_period_concept_id)
            ),
        },
        "place": None
        if place is None
        else {
            "label": place.label,
            "latitude": place.latitude,
            "longitude": place.longitude,
            "crs": place.crs,
            "spatial_uncertainty_km": place.spatial_uncertainty_km,
            "external_uri": place.external_uri,
        },
        "character": value.character.value,
        "source": value.source,
        "author_or_method": value.author_or_method,
        "status": value.status.value,
        "confidence": value.confidence,
        "uncertainty_note": value.uncertainty_note,
        "created_at": value.created_at.isoformat(),
        "is_default_search_context": value.is_default_search_context,
    }


def archaeological_context_from_dict(
    payload: Mapping[str, Any],
) -> ArchaeologicalContextHypothesis:
    culture_ids = _required(payload, "culture_concept_ids", list)
    if any(not isinstance(value, str) for value in culture_ids):
        raise ValueError("culture_concept_ids must contain strings")
    chronology_payload = payload.get("chronology")
    if chronology_payload is not None and not isinstance(chronology_payload, Mapping):
        raise ValueError("chronology must be an object or null")
    place_payload = payload.get("place")
    if place_payload is not None and not isinstance(place_payload, Mapping):
        raise ValueError("place must be an object or null")
    chronology = None
    if chronology_payload is not None:
        chronology = ChronologicalInterval(
            start_year=int(_required(chronology_payload, "start_year", int)),
            end_year=int(_required(chronology_payload, "end_year", int)),
            named_period_concept_id=_optional_id(chronology_payload, "named_period_concept_id"),
        )
    place = None
    if place_payload is not None:
        latitude = place_payload.get("latitude")
        longitude = place_payload.get("longitude")
        uncertainty = place_payload.get("spatial_uncertainty_km")
        if latitude is not None and not isinstance(latitude, (int, float)):
            raise ValueError("latitude must be a number or null")
        if longitude is not None and not isinstance(longitude, (int, float)):
            raise ValueError("longitude must be a number or null")
        if uncertainty is not None and not isinstance(uncertainty, (int, float)):
            raise ValueError("spatial_uncertainty_km must be a number or null")
        place = PlaceRef(
            label=_required(place_payload, "label", str),
            latitude=None if latitude is None else float(latitude),
            longitude=None if longitude is None else float(longitude),
            crs=_optional_string(place_payload, "crs"),
            spatial_uncertainty_km=None if uncertainty is None else float(uncertainty),
            external_uri=_optional_string(place_payload, "external_uri"),
        )
    confidence = payload.get("confidence")
    if confidence is not None and not isinstance(confidence, (int, float)):
        raise ValueError("confidence must be a number or null")
    return ArchaeologicalContextHypothesis(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=_optional_id(payload, "supersedes_revision_id"),
        profile_id=EntityId(_required(payload, "profile_id", str)),
        culture_concept_ids=tuple(EntityId(value) for value in culture_ids),
        chronology=chronology,
        place=place,
        character=ContextRecordCharacter(_required(payload, "character", str)),
        source=_required(payload, "source", str),
        author_or_method=_required(payload, "author_or_method", str),
        status=ContextStatus(_required(payload, "status", str)),
        confidence=None if confidence is None else float(confidence),
        uncertainty_note=_optional_string(payload, "uncertainty_note"),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
        is_default_search_context=bool(_required(payload, "is_default_search_context", bool)),
    )
