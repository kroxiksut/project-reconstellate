"""Canonical mappings for profile pair reviews and match hypotheses."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import FitScoreComponent, ProfileHeightDirection
from reconstellate_core.profile_fitting_serialization import (
    profile_interval_from_dict,
    profile_interval_to_dict,
    rigid_transform2d_from_dict,
    rigid_transform2d_to_dict,
    surface_fit_metrics_from_dict,
    surface_fit_metrics_to_dict,
)
from reconstellate_core.profile_match_review import (
    PairReviewStatus,
    ProfileMatchHypothesis,
    ProfilePairReview,
)
from reconstellate_core.provenance import Uncertainty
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


def _uncertainty_to_dict(value: Uncertainty) -> dict[str, Any]:
    return {
        "confidence": value.confidence,
        "standard_deviation": value.standard_deviation,
        "note": value.note,
    }


def _uncertainty_from_dict(payload: Mapping[str, Any]) -> Uncertainty:
    return Uncertainty(
        confidence=payload.get("confidence"),
        standard_deviation=payload.get("standard_deviation"),
        note=_optional_string(payload, "note"),
    )


def profile_pair_review_to_dict(value: ProfilePairReview) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "fit_alternative_id": str(value.fit_alternative_id),
        "status": value.status.value,
        "actor_id": value.actor_id,
        "created_at": value.created_at.isoformat(),
        "researcher_confidence": value.researcher_confidence,
        "decision_note": value.decision_note,
    }


def profile_pair_review_from_dict(payload: Mapping[str, Any]) -> ProfilePairReview:
    predecessor = _optional_string(payload, "supersedes_revision_id")
    confidence = payload.get("researcher_confidence")
    return ProfilePairReview(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=None if predecessor is None else EntityId(predecessor),
        fit_alternative_id=EntityId(_required(payload, "fit_alternative_id", str)),
        status=PairReviewStatus(_required(payload, "status", str)),
        actor_id=_required(payload, "actor_id", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
        researcher_confidence=None if confidence is None else float(confidence),
        decision_note=_optional_string(payload, "decision_note"),
    )


def profile_match_hypothesis_to_dict(value: ProfileMatchHypothesis) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "fit_alternative_id": str(value.fit_alternative_id),
        "review_revision_id": str(value.review_revision_id),
        "retrieval_candidate_id": str(value.retrieval_candidate_id),
        "search_context_id": str(value.search_context_id),
        "target_profile_id": str(value.target_profile_id),
        "target_profile_revision_id": str(value.target_profile_revision_id),
        "reference_profile_id": str(value.reference_profile_id),
        "reference_profile_revision_id": str(value.reference_profile_revision_id),
        "target_interval": profile_interval_to_dict(value.target_interval),
        "reference_interval": profile_interval_to_dict(value.reference_interval),
        "transform": rigid_transform2d_to_dict(value.transform),
        "height_direction": value.height_direction.value,
        "reference_height_offset": value.reference_height_offset,
        "metrics": [surface_fit_metrics_to_dict(item) for item in value.metrics],
        "score_components": [
            {
                "name": item.name,
                "score": item.score,
                "weight": item.weight,
                "explanation": item.explanation,
            }
            for item in value.score_components
        ],
        "algorithmic_score": value.algorithmic_score,
        "algorithmic_uncertainty": _uncertainty_to_dict(value.algorithmic_uncertainty),
        "researcher_confidence": value.researcher_confidence,
        "decision_note": value.decision_note,
        "provenance": provenance_to_dict(value.provenance),
        "idempotency_key": value.idempotency_key,
        "actor_id": value.actor_id,
        "created_at": value.created_at.isoformat(),
    }


def profile_match_hypothesis_from_dict(
    payload: Mapping[str, Any],
) -> ProfileMatchHypothesis:
    metrics = _required(payload, "metrics", list)
    components = _required(payload, "score_components", list)
    uncertainty = _required(payload, "algorithmic_uncertainty", dict)
    if any(not isinstance(value, Mapping) for value in (*metrics, *components)):
        raise ValueError("Hypothesis metrics and components must contain objects")
    confidence = payload.get("researcher_confidence")
    return ProfileMatchHypothesis(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        fit_alternative_id=EntityId(_required(payload, "fit_alternative_id", str)),
        review_revision_id=EntityId(_required(payload, "review_revision_id", str)),
        retrieval_candidate_id=EntityId(_required(payload, "retrieval_candidate_id", str)),
        search_context_id=EntityId(_required(payload, "search_context_id", str)),
        target_profile_id=EntityId(_required(payload, "target_profile_id", str)),
        target_profile_revision_id=EntityId(_required(payload, "target_profile_revision_id", str)),
        reference_profile_id=EntityId(_required(payload, "reference_profile_id", str)),
        reference_profile_revision_id=EntityId(
            _required(payload, "reference_profile_revision_id", str)
        ),
        target_interval=profile_interval_from_dict(_required(payload, "target_interval", dict)),
        reference_interval=profile_interval_from_dict(
            _required(payload, "reference_interval", dict)
        ),
        transform=rigid_transform2d_from_dict(_required(payload, "transform", dict)),
        height_direction=ProfileHeightDirection(_required(payload, "height_direction", str)),
        reference_height_offset=float(payload["reference_height_offset"]),
        metrics=tuple(surface_fit_metrics_from_dict(value) for value in metrics),
        score_components=tuple(
            FitScoreComponent(
                name=_required(value, "name", str),
                score=value.get("score"),
                weight=float(value["weight"]),
                explanation=_required(value, "explanation", str),
            )
            for value in components
        ),
        algorithmic_score=float(payload["algorithmic_score"]),
        algorithmic_uncertainty=_uncertainty_from_dict(uncertainty),
        researcher_confidence=None if confidence is None else float(confidence),
        decision_note=_optional_string(payload, "decision_note"),
        provenance=provenance_from_dict(_required(payload, "provenance", dict)),
        idempotency_key=_required(payload, "idempotency_key", str),
        actor_id=_required(payload, "actor_id", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )
