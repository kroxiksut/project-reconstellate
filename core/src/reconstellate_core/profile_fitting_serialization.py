"""Canonical mappings for precise profile-fitting entities."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import (
    FitAttemptStatus,
    FitScoreComponent,
    ProfileFitAlternative,
    ProfileFitAttempt,
    ProfileFitRequest,
    ProfileHeightDirection,
    ProfileInterval,
    ProfileSurfacePolicy,
    ResidualChannel,
    ResidualSample,
    ResidualSummary,
    RigidTransform2D,
    SurfaceFitMetrics,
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


def profile_interval_to_dict(value: ProfileInterval) -> dict[str, float]:
    return {"start": value.start, "end": value.end}


def profile_interval_from_dict(payload: Mapping[str, Any]) -> ProfileInterval:
    return ProfileInterval(float(payload["start"]), float(payload["end"]))


def rigid_transform2d_to_dict(value: RigidTransform2D) -> dict[str, float]:
    return {
        "translation_x": value.translation_x,
        "translation_y": value.translation_y,
        "rotation_radians": value.rotation_radians,
        "scale": value.scale,
    }


def rigid_transform2d_from_dict(payload: Mapping[str, Any]) -> RigidTransform2D:
    return RigidTransform2D(
        float(payload["translation_x"]),
        float(payload["translation_y"]),
        float(payload["rotation_radians"]),
        float(payload["scale"]),
    )


def profile_fit_request_to_dict(value: ProfileFitRequest) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "retrieval_candidate_id": str(value.retrieval_candidate_id),
        "target_profile_id": str(value.target_profile_id),
        "target_profile_revision_id": str(value.target_profile_revision_id),
        "reference_profile_id": str(value.reference_profile_id),
        "reference_profile_revision_id": str(value.reference_profile_revision_id),
        "target_interval": profile_interval_to_dict(value.target_interval),
        "reference_interval": profile_interval_to_dict(value.reference_interval),
        "initial_transform": rigid_transform2d_to_dict(value.initial_transform),
        "surface_policy": value.surface_policy.value,
        "backend_id": value.backend_id,
        "backend_version": value.backend_version,
        "parameters": [
            {"name": parameter.name, "value": parameter.value} for parameter in value.parameters
        ],
        "idempotency_key": value.idempotency_key,
        "actor_id": value.actor_id,
        "created_at": value.created_at.isoformat(),
    }


def profile_fit_request_from_dict(payload: Mapping[str, Any]) -> ProfileFitRequest:
    parameters = _required(payload, "parameters", list)
    if any(not isinstance(value, Mapping) for value in parameters):
        raise ValueError("parameters must contain objects")
    return ProfileFitRequest(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        retrieval_candidate_id=EntityId(_required(payload, "retrieval_candidate_id", str)),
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
        initial_transform=rigid_transform2d_from_dict(
            _required(payload, "initial_transform", dict)
        ),
        surface_policy=ProfileSurfacePolicy(_required(payload, "surface_policy", str)),
        backend_id=_required(payload, "backend_id", str),
        backend_version=_required(payload, "backend_version", str),
        parameters=tuple(
            Parameter(_required(value, "name", str), value.get("value")) for value in parameters
        ),
        idempotency_key=_required(payload, "idempotency_key", str),
        actor_id=_required(payload, "actor_id", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def profile_fit_attempt_to_dict(value: ProfileFitAttempt) -> dict[str, Any]:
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
        "alternative_ids": [str(item) for item in value.alternative_ids],
        "started_at": value.started_at.isoformat(),
        "updated_at": value.updated_at.isoformat(),
        "correlation_id": value.correlation_id,
        "error_code": value.error_code,
        "diagnostics": value.diagnostics,
    }


def profile_fit_attempt_from_dict(payload: Mapping[str, Any]) -> ProfileFitAttempt:
    alternative_ids = _required(payload, "alternative_ids", list)
    if any(not isinstance(value, str) for value in alternative_ids):
        raise ValueError("alternative_ids must contain strings")
    predecessor = _optional_string(payload, "supersedes_revision_id")
    return ProfileFitAttempt(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=None if predecessor is None else EntityId(predecessor),
        request_id=EntityId(_required(payload, "request_id", str)),
        status=FitAttemptStatus(_required(payload, "status", str)),
        alternative_ids=tuple(EntityId(value) for value in alternative_ids),
        started_at=datetime.fromisoformat(_required(payload, "started_at", str)),
        updated_at=datetime.fromisoformat(_required(payload, "updated_at", str)),
        correlation_id=_required(payload, "correlation_id", str),
        error_code=_optional_string(payload, "error_code"),
        diagnostics=_optional_string(payload, "diagnostics"),
    )


def surface_fit_metrics_to_dict(value: SurfaceFitMetrics) -> dict[str, Any]:
    return {
        "channel": value.channel.value,
        "target_interval": profile_interval_to_dict(value.target_interval),
        "reference_interval": profile_interval_to_dict(value.reference_interval),
        "samples": [
            {
                "target_position": sample.target_position,
                "reference_position": sample.reference_position,
                "signed_residual": sample.signed_residual,
            }
            for sample in value.samples
        ],
        "summary": {
            "sample_count": value.summary.sample_count,
            "coverage": value.summary.coverage,
            "mean_absolute": value.summary.mean_absolute,
            "root_mean_square": value.summary.root_mean_square,
            "maximum_absolute": value.summary.maximum_absolute,
        },
    }


def surface_fit_metrics_from_dict(payload: Mapping[str, Any]) -> SurfaceFitMetrics:
    samples = _required(payload, "samples", list)
    summary = _required(payload, "summary", dict)
    if any(not isinstance(value, Mapping) for value in samples):
        raise ValueError("samples must contain objects")
    return SurfaceFitMetrics(
        channel=ResidualChannel(_required(payload, "channel", str)),
        target_interval=profile_interval_from_dict(_required(payload, "target_interval", dict)),
        reference_interval=profile_interval_from_dict(
            _required(payload, "reference_interval", dict)
        ),
        samples=tuple(
            ResidualSample(
                float(value["target_position"]),
                float(value["reference_position"]),
                float(value["signed_residual"]),
            )
            for value in samples
        ),
        summary=ResidualSummary(
            int(_required(summary, "sample_count", int)),
            float(summary["coverage"]),
            float(summary["mean_absolute"]),
            float(summary["root_mean_square"]),
            float(summary["maximum_absolute"]),
        ),
    )


def profile_fit_alternative_to_dict(value: ProfileFitAlternative) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "attempt_id": str(value.attempt_id),
        "rank": value.rank,
        "transform": rigid_transform2d_to_dict(value.transform),
        "metrics": [surface_fit_metrics_to_dict(metric) for metric in value.metrics],
        "combined_score": value.combined_score,
        "uncertainty": {
            "confidence": value.uncertainty.confidence,
            "standard_deviation": value.uncertainty.standard_deviation,
            "note": value.uncertainty.note,
        },
        "within_uncertainty_of_best": value.within_uncertainty_of_best,
        "warnings": list(value.warnings),
        "provenance": provenance_to_dict(value.provenance),
        "height_direction": value.height_direction.value,
        "reference_height_offset": value.reference_height_offset,
        "score_components": [
            {
                "name": component.name,
                "score": component.score,
                "weight": component.weight,
                "explanation": component.explanation,
            }
            for component in value.score_components
        ],
    }


def profile_fit_alternative_from_dict(
    payload: Mapping[str, Any],
) -> ProfileFitAlternative:
    metrics = _required(payload, "metrics", list)
    uncertainty = _required(payload, "uncertainty", dict)
    warnings = _required(payload, "warnings", list)
    score_components = payload.get("score_components", [])
    if any(not isinstance(value, Mapping) for value in metrics):
        raise ValueError("metrics must contain objects")
    if any(not isinstance(value, str) for value in warnings):
        raise ValueError("warnings must contain strings")
    if not isinstance(score_components, list) or any(
        not isinstance(value, Mapping) for value in score_components
    ):
        raise ValueError("score_components must contain objects")
    return ProfileFitAlternative(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        attempt_id=EntityId(_required(payload, "attempt_id", str)),
        rank=int(_required(payload, "rank", int)),
        transform=rigid_transform2d_from_dict(_required(payload, "transform", dict)),
        metrics=tuple(surface_fit_metrics_from_dict(value) for value in metrics),
        combined_score=float(payload["combined_score"]),
        uncertainty=Uncertainty(
            confidence=uncertainty.get("confidence"),
            standard_deviation=uncertainty.get("standard_deviation"),
            note=_optional_string(uncertainty, "note"),
        ),
        within_uncertainty_of_best=_required(payload, "within_uncertainty_of_best", bool),
        warnings=tuple(warnings),
        provenance=provenance_from_dict(_required(payload, "provenance", dict)),
        height_direction=ProfileHeightDirection(
            payload.get("height_direction", ProfileHeightDirection.UNDETERMINED.value)
        ),
        reference_height_offset=float(payload.get("reference_height_offset", 0.0)),
        score_components=tuple(
            FitScoreComponent(
                name=_required(value, "name", str),
                score=value.get("score"),
                weight=float(value["weight"]),
                explanation=_required(value, "explanation", str),
            )
            for value in score_components
        ),
    )
