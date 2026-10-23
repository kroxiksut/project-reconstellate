"""Canonical mappings for persisted combined-fit operation entities."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.combined_profile_workflow import (
    CombinedFitAttempt,
    CombinedFitAttemptStatus,
    CombinedFitRequestSnapshot,
    CombinedFitStage,
    CombinedFitStageProgress,
    FrozenPartTransform,
    PlacementAxisPolicy,
    PlacementConstraintSnapshot,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting_serialization import (
    rigid_transform2d_from_dict,
    rigid_transform2d_to_dict,
)
from reconstellate_core.provenance import Parameter


def placement_constraint_to_dict(value: PlacementConstraintSnapshot) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "axis_policy": value.axis_policy.value,
        "axis_tolerance": value.axis_tolerance,
        "role_order_required": value.role_order_required,
        "minimum_gap": value.minimum_gap,
        "material_loop_overlap_tolerance": value.material_loop_overlap_tolerance,
        "created_at": value.created_at.isoformat(),
    }


def placement_constraint_from_dict(
    payload: Mapping[str, Any],
) -> PlacementConstraintSnapshot:
    return PlacementConstraintSnapshot(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        axis_policy=PlacementAxisPolicy(_required(payload, "axis_policy", str)),
        axis_tolerance=float(payload["axis_tolerance"]),
        role_order_required=_required(payload, "role_order_required", bool),
        minimum_gap=float(payload["minimum_gap"]),
        material_loop_overlap_tolerance=float(payload["material_loop_overlap_tolerance"]),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def _required(payload: Mapping[str, Any], name: str, expected: type) -> Any:
    value = payload.get(name)
    if not isinstance(value, expected):
        raise ValueError(f"{name} must be {expected.__name__}")
    return value


def _optional_id(payload: Mapping[str, Any], name: str) -> EntityId | None:
    value = payload.get(name)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{name} must be a string or null")
    return None if value is None else EntityId(value)


def combined_fit_request_to_dict(value: CombinedFitRequestSnapshot) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "placement_alternative_id": str(value.placement_alternative_id),
        "placement_constraint_snapshot_id": str(value.placement_constraint_snapshot_id),
        "reference_profile_revision_id": str(value.reference_profile_revision_id),
        "part_transforms": [
            {
                "profile_revision_id": str(item.profile_revision_id),
                "transform": rigid_transform2d_to_dict(item.transform),
            }
            for item in value.part_transforms
        ],
        "gap_ids": [str(item) for item in value.gap_ids],
        "gaps_excluded": value.gaps_excluded,
        "surface_policy": value.surface_policy,
        "backend_id": value.backend_id,
        "backend_version": value.backend_version,
        "parameters": [{"name": item.name, "value": item.value} for item in value.parameters],
        "idempotency_key": value.idempotency_key,
        "actor_id": value.actor_id,
        "created_at": value.created_at.isoformat(),
    }


def combined_fit_request_from_dict(
    payload: Mapping[str, Any],
) -> CombinedFitRequestSnapshot:
    transforms = _required(payload, "part_transforms", list)
    gaps = _required(payload, "gap_ids", list)
    parameters = _required(payload, "parameters", list)
    if any(not isinstance(item, Mapping) for item in (*transforms, *parameters)):
        raise ValueError("Combined fit transforms/parameters must contain objects")
    if any(not isinstance(item, str) for item in gaps):
        raise ValueError("Combined fit gap ids must be strings")
    return CombinedFitRequestSnapshot(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        placement_alternative_id=EntityId(_required(payload, "placement_alternative_id", str)),
        placement_constraint_snapshot_id=EntityId(
            _required(payload, "placement_constraint_snapshot_id", str)
        ),
        reference_profile_revision_id=EntityId(
            _required(payload, "reference_profile_revision_id", str)
        ),
        part_transforms=tuple(
            FrozenPartTransform(
                EntityId(_required(item, "profile_revision_id", str)),
                rigid_transform2d_from_dict(_required(item, "transform", dict)),
            )
            for item in transforms
        ),
        gap_ids=tuple(EntityId(item) for item in gaps),
        gaps_excluded=_required(payload, "gaps_excluded", bool),
        surface_policy=_required(payload, "surface_policy", str),
        backend_id=_required(payload, "backend_id", str),
        backend_version=_required(payload, "backend_version", str),
        parameters=tuple(
            Parameter(_required(item, "name", str), item.get("value")) for item in parameters
        ),
        idempotency_key=_required(payload, "idempotency_key", str),
        actor_id=_required(payload, "actor_id", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def combined_fit_attempt_to_dict(value: CombinedFitAttempt) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "request_snapshot_id": str(value.request_snapshot_id),
        "status": value.status.value,
        "progress": [
            {
                "stage": item.stage.value,
                "fraction": item.fraction,
                "message": item.message,
                "updated_at": item.updated_at.isoformat(),
            }
            for item in value.progress
        ],
        "correlation_id": value.correlation_id,
        "started_at": value.started_at.isoformat(),
        "updated_at": value.updated_at.isoformat(),
        "result_id": None if value.result_id is None else str(value.result_id),
        "error_code": value.error_code,
        "diagnostics": value.diagnostics,
    }


def combined_fit_attempt_from_dict(payload: Mapping[str, Any]) -> CombinedFitAttempt:
    progress = _required(payload, "progress", list)
    if any(not isinstance(item, Mapping) for item in progress):
        raise ValueError("Combined fit progress must contain objects")
    error_code = payload.get("error_code")
    diagnostics = payload.get("diagnostics")
    if error_code is not None and not isinstance(error_code, str):
        raise ValueError("Combined fit error code must be a string or null")
    if diagnostics is not None and not isinstance(diagnostics, str):
        raise ValueError("Combined fit diagnostics must be a string or null")
    return CombinedFitAttempt(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=_optional_id(payload, "supersedes_revision_id"),
        request_snapshot_id=EntityId(_required(payload, "request_snapshot_id", str)),
        status=CombinedFitAttemptStatus(_required(payload, "status", str)),
        progress=tuple(
            CombinedFitStageProgress(
                CombinedFitStage(_required(item, "stage", str)),
                float(item["fraction"]),
                _required(item, "message", str),
                datetime.fromisoformat(_required(item, "updated_at", str)),
            )
            for item in progress
        ),
        correlation_id=_required(payload, "correlation_id", str),
        started_at=datetime.fromisoformat(_required(payload, "started_at", str)),
        updated_at=datetime.fromisoformat(_required(payload, "updated_at", str)),
        result_id=_optional_id(payload, "result_id"),
        error_code=error_code,
        diagnostics=diagnostics,
    )
