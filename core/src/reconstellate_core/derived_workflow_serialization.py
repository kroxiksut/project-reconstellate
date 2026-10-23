"""Canonical JSON mappings for reconstruction and illustration v1 metadata."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.geometry2d import Point2D
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import MeshBounds
from reconstellate_core.provenance import Parameter, Uncertainty
from reconstellate_core.reconstruction import (
    GeneratedGeometryReference,
    ReconstructionHypothesis,
    ReconstructionHypothesisStatus,
    ReconstructionInputSnapshot,
    ReconstructionMetric,
)
from reconstellate_core.serialization import (
    axis2d_from_dict,
    axis2d_to_dict,
    profile_contour2d_from_dict,
    profile_contour2d_to_dict,
    provenance_from_dict,
    provenance_to_dict,
    uncertainty_from_dict,
    uncertainty_to_dict,
)
from reconstellate_core.technical_illustration import (
    ContourPrimitive,
    DimensionPrimitive,
    DrawingScale,
    HatchingPrimitive,
    IllustrationSheet,
    LabelPrimitive,
    LineSegment2D,
    SectionPrimitive,
    TechnicalIllustrationScene,
)
from reconstellate_core.units import LengthUnit


def reconstruction_input_to_dict(value: ReconstructionInputSnapshot) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "accepted_profile_id": str(value.accepted_profile_id),
        "profile_revision_id": str(value.profile_revision_id),
        "profile_geometry_id": str(value.profile_geometry_id),
        "acceptance_revision_id": str(value.acceptance_revision_id),
        "contour": profile_contour2d_to_dict(value.contour),
        "axis_id": str(value.axis_id),
        "axis_revision_id": str(value.axis_revision_id),
        "axis": axis2d_to_dict(value.axis),
        "coordinate_frame_id": str(value.coordinate_frame_id),
        "length_unit": value.length_unit.value,
        "method_id": value.method_id,
        "method_version": value.method_version,
        "radial_samples": value.radial_samples,
        "parameters": [_parameter(item) for item in value.parameters],
        "search_context_id": _optional_id(value.search_context_id),
        "analogue_reference_ids": [str(item) for item in value.analogue_reference_ids],
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def reconstruction_input_from_dict(payload: Mapping[str, Any]) -> ReconstructionInputSnapshot:
    return ReconstructionInputSnapshot(
        EntityId(_text(payload, "id")),
        EntityId(_text(payload, "accepted_profile_id")),
        EntityId(_text(payload, "profile_revision_id")),
        EntityId(_text(payload, "profile_geometry_id")),
        EntityId(_text(payload, "acceptance_revision_id")),
        profile_contour2d_from_dict(_mapping(payload, "contour")),
        EntityId(_text(payload, "axis_id")),
        EntityId(_text(payload, "axis_revision_id")),
        axis2d_from_dict(_mapping(payload, "axis")),
        EntityId(_text(payload, "coordinate_frame_id")),
        LengthUnit(_text(payload, "length_unit")),
        _text(payload, "method_id"),
        _text(payload, "method_version"),
        _integer(payload, "radial_samples"),
        tuple(_parameters(payload)),
        _optional_entity(payload, "search_context_id"),
        tuple(EntityId(item) for item in _strings(payload, "analogue_reference_ids")),
        provenance_from_dict(_mapping(payload, "provenance")),
        datetime.fromisoformat(_text(payload, "created_at")),
        _integer(payload, "schema_version"),
    )


def generated_geometry_to_dict(value: GeneratedGeometryReference) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "input_snapshot_id": str(value.input_snapshot_id),
        "coordinate_frame_id": str(value.coordinate_frame_id),
        "length_unit": value.length_unit.value,
        "storage_key": value.storage_key,
        "content_sha256": value.content_sha256,
        "vertex_count": value.vertex_count,
        "triangle_count": value.triangle_count,
        "bounds": {
            "minimum": _point3(value.bounds.minimum),
            "maximum": _point3(value.bounds.maximum),
        },
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def generated_geometry_from_dict(payload: Mapping[str, Any]) -> GeneratedGeometryReference:
    bounds = _mapping(payload, "bounds")
    return GeneratedGeometryReference(
        EntityId(_text(payload, "id")),
        EntityId(_text(payload, "input_snapshot_id")),
        EntityId(_text(payload, "coordinate_frame_id")),
        LengthUnit(_text(payload, "length_unit")),
        _text(payload, "storage_key"),
        _text(payload, "content_sha256"),
        _integer(payload, "vertex_count"),
        _integer(payload, "triangle_count"),
        MeshBounds(
            _point3_from(_mapping(bounds, "minimum")), _point3_from(_mapping(bounds, "maximum"))
        ),
        provenance_from_dict(_mapping(payload, "provenance")),
        datetime.fromisoformat(_text(payload, "created_at")),
        _integer(payload, "schema_version"),
    )


def reconstruction_hypothesis_to_dict(value: ReconstructionHypothesis) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "input_snapshot_id": str(value.input_snapshot_id),
        "method_id": value.method_id,
        "method_version": value.method_version,
        "generated_geometry_id": str(value.generated_geometry_id),
        "placement_ids": [str(item) for item in value.placement_ids],
        "metrics": [
            {"name": item.name, "value": item.value, "unit": item.unit} for item in value.metrics
        ],
        "uncertainty": uncertainty_to_dict(value.uncertainty),
        "status": value.status.value,
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def reconstruction_hypothesis_from_dict(payload: Mapping[str, Any]) -> ReconstructionHypothesis:
    uncertainty = uncertainty_from_dict(_mapping(payload, "uncertainty"))
    if not isinstance(uncertainty, Uncertainty):
        raise ValueError("Reconstruction hypothesis requires scalar uncertainty")
    metrics = _list(payload, "metrics")
    return ReconstructionHypothesis(
        EntityId(_text(payload, "id")),
        EntityId(_text(payload, "input_snapshot_id")),
        _text(payload, "method_id"),
        _text(payload, "method_version"),
        EntityId(_text(payload, "generated_geometry_id")),
        tuple(EntityId(item) for item in _strings(payload, "placement_ids")),
        tuple(
            ReconstructionMetric(
                _text(_as_mapping(item), "name"),
                _number(_as_mapping(item), "value"),
                _text(_as_mapping(item), "unit"),
            )
            for item in metrics
        ),
        uncertainty,
        ReconstructionHypothesisStatus(_text(payload, "status")),
        provenance_from_dict(_mapping(payload, "provenance")),
        datetime.fromisoformat(_text(payload, "created_at")),
        _integer(payload, "schema_version"),
    )


def illustration_scene_to_dict(value: TechnicalIllustrationScene) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "source_entity_id": str(value.source_entity_id),
        "source_revision_id": str(value.source_revision_id),
        "coordinate_frame_id": str(value.coordinate_frame_id),
        "style_id": str(value.style_id),
        "scale": {"paper_units": value.scale.paper_units, "model_units": value.scale.model_units},
        "sheet": {
            "name": value.sheet.name,
            "width": value.sheet.width,
            "height": value.sheet.height,
            "margin": value.sheet.margin,
            "unit": value.sheet.unit.value,
        },
        "primitives": [_primitive(item) for item in value.primitives],
        "export_parameters": [_parameter(item) for item in value.export_parameters],
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def illustration_scene_from_dict(payload: Mapping[str, Any]) -> TechnicalIllustrationScene:
    scale, sheet = _mapping(payload, "scale"), _mapping(payload, "sheet")
    return TechnicalIllustrationScene(
        EntityId(_text(payload, "id")),
        EntityId(_text(payload, "source_entity_id")),
        EntityId(_text(payload, "source_revision_id")),
        EntityId(_text(payload, "coordinate_frame_id")),
        EntityId(_text(payload, "style_id")),
        DrawingScale(_number(scale, "paper_units"), _number(scale, "model_units")),
        IllustrationSheet(
            _text(sheet, "name"),
            _number(sheet, "width"),
            _number(sheet, "height"),
            _number(sheet, "margin"),
            LengthUnit(_text(sheet, "unit")),
        ),
        tuple(_primitive_from(_as_mapping(item)) for item in _list(payload, "primitives")),
        tuple(_parameters(payload, "export_parameters")),
        provenance_from_dict(_mapping(payload, "provenance")),
        datetime.fromisoformat(_text(payload, "created_at")),
        _integer(payload, "schema_version"),
    )


def _primitive(value: Any) -> dict[str, Any]:
    base = {"id": str(value.id), "ordinal": value.ordinal}
    if isinstance(value, SectionPrimitive):
        return {
            **base,
            "kind": "section",
            "boundary": [_point2(p) for p in value.boundary],
            "fill": value.fill,
        }
    if isinstance(value, ContourPrimitive):
        return {
            **base,
            "kind": "contour",
            "points": [_point2(p) for p in value.points],
            "closed": value.closed,
            "stroke_width": value.stroke_width,
        }
    if isinstance(value, HatchingPrimitive):
        return {
            **base,
            "kind": "hatching",
            "segments": [[_point2(s.start), _point2(s.end)] for s in value.segments],
            "stroke_width": value.stroke_width,
        }
    if isinstance(value, DimensionPrimitive):
        return {
            **base,
            "kind": "dimension",
            "line": [_point2(value.line.start), _point2(value.line.end)],
            "label": value.label,
            "stroke_width": value.stroke_width,
        }
    if isinstance(value, LabelPrimitive):
        return {
            **base,
            "kind": "label",
            "position": _point2(value.position),
            "text": value.text,
            "font_family": value.font_family,
            "font_size": value.font_size,
        }
    raise TypeError("Unsupported illustration primitive")


def _primitive_from(p: Mapping[str, Any]) -> Any:
    common = (EntityId(_text(p, "id")), _integer(p, "ordinal"))
    kind = _text(p, "kind")
    if kind == "section":
        return SectionPrimitive(
            *common,
            tuple(_point2_from(_as_mapping(x)) for x in _list(p, "boundary")),
            _text(p, "fill"),
        )
    if kind == "contour":
        return ContourPrimitive(
            *common,
            tuple(_point2_from(_as_mapping(x)) for x in _list(p, "points")),
            bool(p["closed"]),
            _number(p, "stroke_width"),
        )
    if kind == "hatching":
        return HatchingPrimitive(
            *common,
            tuple(
                LineSegment2D(_point2_from(_as_mapping(x[0])), _point2_from(_as_mapping(x[1])))
                for x in _list(p, "segments")
            ),
            _number(p, "stroke_width"),
        )
    if kind == "dimension":
        line = _list(p, "line")
        return DimensionPrimitive(
            *common,
            LineSegment2D(_point2_from(_as_mapping(line[0])), _point2_from(_as_mapping(line[1]))),
            _text(p, "label"),
            _number(p, "stroke_width"),
        )
    if kind == "label":
        return LabelPrimitive(
            *common,
            _point2_from(_mapping(p, "position")),
            _text(p, "text"),
            _text(p, "font_family"),
            _number(p, "font_size"),
        )
    raise ValueError("Unknown illustration primitive kind")


def _parameter(v: Parameter) -> dict[str, Any]:
    return {"name": v.name, "value": v.value}


def _parameters(p: Mapping[str, Any], name: str = "parameters") -> list[Parameter]:
    return [
        Parameter(_text(_as_mapping(x), "name"), _as_mapping(x).get("value"))
        for x in _list(p, name)
    ]


def _point2(v: Point2D) -> dict[str, float]:
    return {"x": v.x, "y": v.y}


def _point2_from(p: Mapping[str, Any]) -> Point2D:
    return Point2D(_number(p, "x"), _number(p, "y"))


def _point3(v: Point3D) -> dict[str, float]:
    return {"x": v.x, "y": v.y, "z": v.z}


def _point3_from(p: Mapping[str, Any]) -> Point3D:
    return Point3D(_number(p, "x"), _number(p, "y"), _number(p, "z"))


def _optional_id(v: EntityId | None) -> str | None:
    return None if v is None else str(v)


def _optional_entity(p: Mapping[str, Any], n: str) -> EntityId | None:
    return None if p.get(n) is None else EntityId(_text(p, n))


def _mapping(p: Mapping[str, Any], n: str) -> Mapping[str, Any]:
    return _as_mapping(p.get(n))


def _as_mapping(v: object) -> Mapping[str, Any]:
    if not isinstance(v, Mapping):
        raise ValueError("Expected JSON object")
    return v


def _list(p: Mapping[str, Any], n: str) -> list[Any]:
    v = p.get(n)
    if not isinstance(v, list):
        raise ValueError(f"{n} must be a list")
    return v


def _strings(p: Mapping[str, Any], n: str) -> list[str]:
    v = _list(p, n)
    if not all(isinstance(x, str) for x in v):
        raise ValueError(f"{n} must contain strings")
    return v


def _text(p: Mapping[str, Any], n: str) -> str:
    v = p.get(n)
    if not isinstance(v, str):
        raise ValueError(f"{n} must be a string")
    return v


def _integer(p: Mapping[str, Any], n: str) -> int:
    v = p.get(n)
    if not isinstance(v, int) or isinstance(v, bool):
        raise ValueError(f"{n} must be an integer")
    return v


def _number(p: Mapping[str, Any], n: str) -> float:
    v = p.get(n)
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        raise ValueError(f"{n} must be numeric")
    return float(v)
