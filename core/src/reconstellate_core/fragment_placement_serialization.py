"""Canonical JSON mappings for fragment-placement v1 contracts."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.fragment_placement import (
    FRAGMENT_PLACEMENT_SCHEMA_VERSION,
    CommonReferenceFrame,
    ConstraintStrength,
    FragmentPlacement,
    PlacementConstraint,
    PlacementConstraintKind,
    PlacementInterval,
    PlacementMethod,
    PlacementOriginPolicy,
    PlacementPolicySnapshot,
    PlacementResidual,
    PlacementStatus,
)
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Uncertainty
from reconstellate_core.serialization import (
    UnsupportedSchemaVersionError,
    provenance_from_dict,
    provenance_to_dict,
    transform3d_from_dict,
    transform3d_to_dict,
    uncertainty_from_dict,
    uncertainty_to_dict,
)
from reconstellate_core.units import LengthUnit


def common_reference_frame_to_dict(value: CommonReferenceFrame) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "revision_id": str(value.revision_id),
        "coordinate_frame_id": str(value.coordinate_frame_id),
        "origin": _point_to_dict(value.origin),
        "vertical_axis": _point_to_dict(value.vertical_axis),
        "radial_axis": _point_to_dict(value.radial_axis),
        "length_unit": value.length_unit.value,
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def common_reference_frame_from_dict(payload: Mapping[str, Any]) -> CommonReferenceFrame:
    version = _version(payload)
    return CommonReferenceFrame(
        EntityId(_text(payload, "id")),
        EntityId(_text(payload, "revision_id")),
        EntityId(_text(payload, "coordinate_frame_id")),
        _point(_mapping(payload, "origin")),
        _point(_mapping(payload, "vertical_axis")),
        _point(_mapping(payload, "radial_axis")),
        LengthUnit(_text(payload, "length_unit")),
        provenance_from_dict(_mapping(payload, "provenance")),
        datetime.fromisoformat(_text(payload, "created_at")),
        version,
    )


def placement_policy_to_dict(value: PlacementPolicySnapshot) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "constraints": [_constraint_to_dict(item) for item in value.constraints],
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def placement_policy_from_dict(payload: Mapping[str, Any]) -> PlacementPolicySnapshot:
    version = _version(payload)
    raw = payload.get("constraints")
    if not isinstance(raw, list):
        raise ValueError("Placement policy constraints must be a list")
    return PlacementPolicySnapshot(
        EntityId(_text(payload, "id")),
        tuple(_constraint(_as_mapping(item)) for item in raw),
        provenance_from_dict(_mapping(payload, "provenance")),
        datetime.fromisoformat(_text(payload, "created_at")),
        version,
    )


def fragment_placement_to_dict(value: FragmentPlacement) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": _id(value.supersedes_revision_id),
        "subject_entity_id": str(value.subject_entity_id),
        "subject_revision_id": str(value.subject_revision_id),
        "orientation_revision_id": str(value.orientation_revision_id),
        "common_frame_id": str(value.common_frame_id),
        "common_frame_revision_id": str(value.common_frame_revision_id),
        "common_coordinate_frame_id": str(value.common_coordinate_frame_id),
        "transform": transform3d_to_dict(value.transform),
        "method": value.method.value,
        "origin_policy": value.origin_policy.value,
        "policy_snapshot_id": str(value.policy_snapshot_id),
        "height_interval": _interval_to_dict(value.height_interval),
        "radius_interval": _interval_to_dict(value.radius_interval),
        "profile_match_hypothesis_id": _id(value.profile_match_hypothesis_id),
        "profile_revision_id": _id(value.profile_revision_id),
        "residuals": [
            {
                "name": item.name,
                "value": item.value,
                "tolerance": item.tolerance,
                "satisfied": item.satisfied,
            }
            for item in value.residuals
        ],
        "confidence": value.confidence,
        "uncertainty": uncertainty_to_dict(value.uncertainty),
        "status": value.status.value,
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def fragment_placement_from_dict(payload: Mapping[str, Any]) -> FragmentPlacement:
    version = _version(payload)
    raw_residuals = payload.get("residuals")
    if not isinstance(raw_residuals, list):
        raise ValueError("Placement residuals must be a list")
    uncertainty = uncertainty_from_dict(_mapping(payload, "uncertainty"))
    if not isinstance(uncertainty, Uncertainty):
        raise ValueError("Fragment placement requires scalar uncertainty")
    return FragmentPlacement(
        EntityId(_text(payload, "id")),
        EntityId(_text(payload, "revision_id")),
        _integer(payload, "revision"),
        _optional_id(payload, "supersedes_revision_id"),
        EntityId(_text(payload, "subject_entity_id")),
        EntityId(_text(payload, "subject_revision_id")),
        EntityId(_text(payload, "orientation_revision_id")),
        EntityId(_text(payload, "common_frame_id")),
        EntityId(_text(payload, "common_frame_revision_id")),
        EntityId(_text(payload, "common_coordinate_frame_id")),
        transform3d_from_dict(_mapping(payload, "transform")),
        PlacementMethod(_text(payload, "method")),
        PlacementOriginPolicy(_text(payload, "origin_policy")),
        EntityId(_text(payload, "policy_snapshot_id")),
        _interval(payload.get("height_interval")),
        _interval(payload.get("radius_interval")),
        _optional_id(payload, "profile_match_hypothesis_id"),
        _optional_id(payload, "profile_revision_id"),
        tuple(_residual(_as_mapping(item)) for item in raw_residuals),
        _number(payload, "confidence"),
        uncertainty,
        PlacementStatus(_text(payload, "status")),
        provenance_from_dict(_mapping(payload, "provenance")),
        datetime.fromisoformat(_text(payload, "created_at")),
        version,
    )


def _constraint_to_dict(value: PlacementConstraint) -> dict[str, Any]:
    return {
        "id": str(value.id),
        "kind": value.kind.value,
        "strength": value.strength.value,
        "weight": value.weight,
        "minimum": value.minimum,
        "maximum": value.maximum,
        "role": value.role,
        "evidence_ids": [str(item) for item in value.evidence_ids],
    }


def _constraint(payload: Mapping[str, Any]) -> PlacementConstraint:
    raw_evidence = payload.get("evidence_ids")
    if not isinstance(raw_evidence, list) or not all(
        isinstance(item, str) for item in raw_evidence
    ):
        raise ValueError("Placement constraint evidence ids must be strings")
    role = payload.get("role")
    if role is not None and not isinstance(role, str):
        raise ValueError("Placement constraint role must be a string or null")
    return PlacementConstraint(
        EntityId(_text(payload, "id")),
        PlacementConstraintKind(_text(payload, "kind")),
        ConstraintStrength(_text(payload, "strength")),
        _number(payload, "weight"),
        _optional_number(payload, "minimum"),
        _optional_number(payload, "maximum"),
        role,
        tuple(EntityId(item) for item in raw_evidence),
    )


def _residual(payload: Mapping[str, Any]) -> PlacementResidual:
    satisfied = payload.get("satisfied")
    if not isinstance(satisfied, bool):
        raise ValueError("Placement residual satisfied flag must be boolean")
    return PlacementResidual(
        _text(payload, "name"),
        _number(payload, "value"),
        _number(payload, "tolerance"),
        satisfied,
    )


def _interval_to_dict(value: PlacementInterval | None) -> dict[str, Any] | None:
    if value is None:
        return None
    return {"minimum": value.minimum, "maximum": value.maximum, "unit": value.unit.value}


def _interval(value: object) -> PlacementInterval | None:
    if value is None:
        return None
    payload = _as_mapping(value)
    return PlacementInterval(
        _number(payload, "minimum"),
        _number(payload, "maximum"),
        LengthUnit(_text(payload, "unit")),
    )


def _point_to_dict(value: Point3D) -> dict[str, float]:
    return {"x": value.x, "y": value.y, "z": value.z}


def _point(payload: Mapping[str, Any]) -> Point3D:
    return Point3D(_number(payload, "x"), _number(payload, "y"), _number(payload, "z"))


def _version(payload: Mapping[str, Any]) -> int:
    value = _integer(payload, "schema_version")
    if value != FRAGMENT_PLACEMENT_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(f"Unsupported fragment-placement version: {value}")
    return value


def _id(value: EntityId | None) -> str | None:
    return None if value is None else str(value)


def _optional_id(payload: Mapping[str, Any], name: str) -> EntityId | None:
    value = payload.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string or null")
    return EntityId(value)


def _mapping(payload: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    return _as_mapping(payload.get(name))


def _as_mapping(value: object) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("Expected JSON object")
    return value


def _text(payload: Mapping[str, Any], name: str) -> str:
    value = payload.get(name)
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    return value


def _integer(payload: Mapping[str, Any], name: str) -> int:
    value = payload.get(name)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{name} must be an integer")
    return value


def _number(payload: Mapping[str, Any], name: str) -> float:
    value = payload.get(name)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be numeric")
    return float(value)


def _optional_number(payload: Mapping[str, Any], name: str) -> float | None:
    return None if payload.get(name) is None else _number(payload, name)
