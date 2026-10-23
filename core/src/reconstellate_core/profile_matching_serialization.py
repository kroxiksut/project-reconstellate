"""Canonical mappings for profile retrieval requests, attempts and candidates."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.archaeology_context import (
    ChronologicalInterval,
    GeographicRadiusFilter,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import ReferenceProfileSourceKind
from reconstellate_core.profile_descriptors import ContextConstraintMode
from reconstellate_core.profile_matching import (
    ComponentWeight,
    ProfileRetrievalAttempt,
    ProfileRetrievalCandidate,
    ProfileRetrievalRequest,
    ReferenceCorpusScope,
    ReferenceSearchContext,
    RetrievalAttemptStatus,
    RetrievalScoreComponent,
)
from reconstellate_core.provenance import Parameter, Uncertainty
from reconstellate_core.serialization import provenance_from_dict, provenance_to_dict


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


def _chronology_to_dict(value: ChronologicalInterval | None) -> dict[str, Any] | None:
    if value is None:
        return None
    return {
        "start_year": value.start_year,
        "end_year": value.end_year,
        "named_period_concept_id": (
            None if value.named_period_concept_id is None else str(value.named_period_concept_id)
        ),
    }


def _chronology_from_dict(value: object) -> ChronologicalInterval | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("chronological_interval must be an object or null")
    period = _optional_string(value, "named_period_concept_id")
    return ChronologicalInterval(
        int(_required(value, "start_year", int)),
        int(_required(value, "end_year", int)),
        None if period is None else EntityId(period),
    )


def _radius_to_dict(value: GeographicRadiusFilter | None) -> dict[str, Any] | None:
    if value is None:
        return None
    return {
        "latitude": value.latitude,
        "longitude": value.longitude,
        "radius_km": value.radius_km,
        "crs": value.crs,
    }


def _radius_from_dict(value: object) -> GeographicRadiusFilter | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("geographic_radius must be an object or null")
    return GeographicRadiusFilter(
        float(_required(value, "latitude", float)),
        float(_required(value, "longitude", float)),
        float(_required(value, "radius_km", float)),
        _required(value, "crs", str),
    )


def reference_search_context_to_dict(value: ReferenceSearchContext) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "selected_context_revision_ids": [
            str(item) for item in value.selected_context_revision_ids
        ],
        "culture_concept_ids": [str(item) for item in value.culture_concept_ids],
        "chronological_interval": _chronology_to_dict(value.chronological_interval),
        "geographic_radius": _radius_to_dict(value.geographic_radius),
        "mode": value.mode.value,
        "weights": [{"name": weight.name, "value": weight.value} for weight in value.weights],
        "created_at": value.created_at.isoformat(),
    }


def reference_search_context_from_dict(payload: Mapping[str, Any]) -> ReferenceSearchContext:
    revision_ids = _required(payload, "selected_context_revision_ids", list)
    culture_ids = _required(payload, "culture_concept_ids", list)
    weights = _required(payload, "weights", list)
    if any(not isinstance(value, str) for value in (*revision_ids, *culture_ids)):
        raise ValueError("Search context ids must be strings")
    if any(not isinstance(value, Mapping) for value in weights):
        raise ValueError("Search weights must contain objects")
    return ReferenceSearchContext(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        selected_context_revision_ids=tuple(EntityId(value) for value in revision_ids),
        culture_concept_ids=tuple(EntityId(value) for value in culture_ids),
        chronological_interval=_chronology_from_dict(payload.get("chronological_interval")),
        geographic_radius=_radius_from_dict(payload.get("geographic_radius")),
        mode=ContextConstraintMode(_required(payload, "mode", str)),
        weights=tuple(
            ComponentWeight(
                _required(value, "name", str),
                float(_required(value, "value", float)),
            )
            for value in weights
        ),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def _scope_to_dict(value: ReferenceCorpusScope) -> dict[str, Any]:
    return {
        "source_kinds": [item.value for item in value.source_kinds],
        "source_namespaces": list(value.source_namespaces),
        "required_tags": list(value.required_tags),
        "subject_ids": [str(item) for item in value.subject_ids],
    }


def _scope_from_dict(payload: Mapping[str, Any]) -> ReferenceCorpusScope:
    source_kinds = _required(payload, "source_kinds", list)
    source_namespaces = _required(payload, "source_namespaces", list)
    required_tags = _required(payload, "required_tags", list)
    subject_ids = _required(payload, "subject_ids", list)
    if any(
        not isinstance(value, str)
        for value in (*source_kinds, *source_namespaces, *required_tags, *subject_ids)
    ):
        raise ValueError("Corpus scope collections must contain strings")
    return ReferenceCorpusScope(
        source_kinds=tuple(ReferenceProfileSourceKind(value) for value in source_kinds),
        source_namespaces=tuple(source_namespaces),
        required_tags=tuple(required_tags),
        subject_ids=tuple(EntityId(value) for value in subject_ids),
    )


def profile_retrieval_request_to_dict(value: ProfileRetrievalRequest) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "target_profile_id": str(value.target_profile_id),
        "target_profile_revision_id": str(value.target_profile_revision_id),
        "target_descriptor_id": str(value.target_descriptor_id),
        "descriptor_name": value.descriptor_name,
        "descriptor_version": value.descriptor_version,
        "corpus_scope": _scope_to_dict(value.corpus_scope),
        "search_context": reference_search_context_to_dict(value.search_context),
        "backend_id": value.backend_id,
        "backend_version": value.backend_version,
        "parameters": [
            {"name": parameter.name, "value": parameter.value} for parameter in value.parameters
        ],
        "idempotency_key": value.idempotency_key,
        "actor_id": value.actor_id,
        "created_at": value.created_at.isoformat(),
    }


def profile_retrieval_request_from_dict(
    payload: Mapping[str, Any],
) -> ProfileRetrievalRequest:
    parameters = _required(payload, "parameters", list)
    if any(not isinstance(value, Mapping) for value in parameters):
        raise ValueError("parameters must contain objects")
    return ProfileRetrievalRequest(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        target_profile_id=EntityId(_required(payload, "target_profile_id", str)),
        target_profile_revision_id=EntityId(_required(payload, "target_profile_revision_id", str)),
        target_descriptor_id=EntityId(_required(payload, "target_descriptor_id", str)),
        descriptor_name=_required(payload, "descriptor_name", str),
        descriptor_version=_required(payload, "descriptor_version", str),
        corpus_scope=_scope_from_dict(_required(payload, "corpus_scope", dict)),
        search_context=reference_search_context_from_dict(
            _required(payload, "search_context", dict)
        ),
        backend_id=_required(payload, "backend_id", str),
        backend_version=_required(payload, "backend_version", str),
        parameters=tuple(
            Parameter(_required(value, "name", str), value.get("value")) for value in parameters
        ),
        idempotency_key=_required(payload, "idempotency_key", str),
        actor_id=_required(payload, "actor_id", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def profile_retrieval_attempt_to_dict(value: ProfileRetrievalAttempt) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "request_id": str(value.request_id),
        "status": value.status.value,
        "candidate_ids": [str(item) for item in value.candidate_ids],
        "started_at": value.started_at.isoformat(),
        "updated_at": value.updated_at.isoformat(),
        "correlation_id": value.correlation_id,
        "error_code": value.error_code,
        "diagnostics": value.diagnostics,
    }


def profile_retrieval_attempt_from_dict(
    payload: Mapping[str, Any],
) -> ProfileRetrievalAttempt:
    candidate_ids = _required(payload, "candidate_ids", list)
    if any(not isinstance(value, str) for value in candidate_ids):
        raise ValueError("candidate_ids must contain strings")
    predecessor = _optional_string(payload, "supersedes_revision_id")
    return ProfileRetrievalAttempt(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=None if predecessor is None else EntityId(predecessor),
        request_id=EntityId(_required(payload, "request_id", str)),
        status=RetrievalAttemptStatus(_required(payload, "status", str)),
        candidate_ids=tuple(EntityId(value) for value in candidate_ids),
        started_at=datetime.fromisoformat(_required(payload, "started_at", str)),
        updated_at=datetime.fromisoformat(_required(payload, "updated_at", str)),
        correlation_id=_required(payload, "correlation_id", str),
        error_code=_optional_string(payload, "error_code"),
        diagnostics=_optional_string(payload, "diagnostics"),
    )


def profile_retrieval_candidate_to_dict(
    value: ProfileRetrievalCandidate,
) -> dict[str, Any]:
    uncertainty = value.uncertainty
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "attempt_id": str(value.attempt_id),
        "rank": value.rank,
        "reference_profile_id": str(value.reference_profile_id),
        "reference_revision_id": str(value.reference_revision_id),
        "target_descriptor_id": str(value.target_descriptor_id),
        "reference_descriptor_id": str(value.reference_descriptor_id),
        "components": [
            {
                "name": component.name,
                "score": component.score,
                "weight": component.weight,
                "explanation": component.explanation,
            }
            for component in value.components
        ],
        "overall_score": value.overall_score,
        "provenance": provenance_to_dict(value.provenance),
        "uncertainty": None
        if uncertainty is None
        else {
            "confidence": uncertainty.confidence,
            "standard_deviation": uncertainty.standard_deviation,
            "note": uncertainty.note,
        },
    }


def profile_retrieval_candidate_from_dict(
    payload: Mapping[str, Any],
) -> ProfileRetrievalCandidate:
    components = _required(payload, "components", list)
    if any(not isinstance(value, Mapping) for value in components):
        raise ValueError("components must contain objects")
    uncertainty_payload = payload.get("uncertainty")
    if uncertainty_payload is not None and not isinstance(uncertainty_payload, Mapping):
        raise ValueError("uncertainty must be an object or null")
    uncertainty = None
    if uncertainty_payload is not None:
        uncertainty = Uncertainty(
            confidence=uncertainty_payload.get("confidence"),
            standard_deviation=uncertainty_payload.get("standard_deviation"),
            note=_optional_string(uncertainty_payload, "note"),
        )
    return ProfileRetrievalCandidate(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        attempt_id=EntityId(_required(payload, "attempt_id", str)),
        rank=int(_required(payload, "rank", int)),
        reference_profile_id=EntityId(_required(payload, "reference_profile_id", str)),
        reference_revision_id=EntityId(_required(payload, "reference_revision_id", str)),
        target_descriptor_id=EntityId(_required(payload, "target_descriptor_id", str)),
        reference_descriptor_id=EntityId(_required(payload, "reference_descriptor_id", str)),
        components=tuple(
            RetrievalScoreComponent(
                name=_required(value, "name", str),
                score=value.get("score"),
                weight=float(_required(value, "weight", float)),
                explanation=_required(value, "explanation", str),
            )
            for value in components
        ),
        overall_score=float(_required(payload, "overall_score", float)),
        provenance=provenance_from_dict(_required(payload, "provenance", dict)),
        uncertainty=uncertainty,
    )
