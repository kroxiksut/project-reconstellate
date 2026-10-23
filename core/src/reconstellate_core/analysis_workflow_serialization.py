"""Canonical tagged JSON mappings for analysis workflow metadata v1.

The allow-list keeps persisted types explicit while a shared tagged encoder avoids
duplicating the same point, transform, provenance and uncertainty mappings across
assembly, section and approximation aggregates. Mesh snapshots are intentionally
absent: source and derived mesh bytes remain external.
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from datetime import datetime
from enum import Enum
from typing import Any, cast

from reconstellate_core.fragment_assembly import (
    AssemblyMember,
    FragmentAssembly,
    FragmentJoin,
    JoinCorrespondence,
)
from reconstellate_core.geometry2d import CurveChain2D, Point2D
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_approximation import (
    ApproximationThicknessSample,
    ApproximationTolerance,
    BoundaryObservation,
    BoundaryResidual,
    ExtrapolatedSegment,
    ProfileApproximationAlternative,
    ProfileApproximationRequest,
    ProfileApproximationResult,
)
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.section_extraction import (
    ProfileSeries,
    ProfileSeriesEntry,
    SectionBoundary,
    SectionCandidate,
    SectionDefinition,
    SectionExtractionResult,
    SectionFamilyDefinition,
    SectionPath,
    SectionPlane3D,
    SectionResourceBudget,
    SectionThicknessSample,
)

ANALYSIS_WORKFLOW_SERIALIZATION_VERSION = 1

_DATACLASSES = {
    item.__name__: item
    for item in (
        EntityId,
        Point2D,
        CurveChain2D,
        Point3D,
        Quaternion,
        Transform3D,
        Parameter,
        Provenance,
        Uncertainty,
        AssemblyMember,
        JoinCorrespondence,
        FragmentJoin,
        FragmentAssembly,
        SectionPlane3D,
        SectionDefinition,
        SectionPath,
        SectionBoundary,
        SectionThicknessSample,
        SectionCandidate,
        SectionExtractionResult,
        SectionResourceBudget,
        SectionFamilyDefinition,
        ProfileSeriesEntry,
        ProfileSeries,
        BoundaryObservation,
        ApproximationTolerance,
        ProfileApproximationRequest,
        BoundaryResidual,
        ApproximationThicknessSample,
        ExtrapolatedSegment,
        ProfileApproximationAlternative,
        ProfileApproximationResult,
    )
}


def analysis_entity_to_dict(value: object) -> dict[str, Any]:
    name = type(value).__name__
    if name not in _DATACLASSES:
        raise TypeError(f"Unsupported analysis entity: {name}")
    return {
        "serialization_version": ANALYSIS_WORKFLOW_SERIALIZATION_VERSION,
        "entity_type": name,
        "payload": _encode(value),
    }


def analysis_entity_from_dict[T](payload: dict[str, Any], expected_type: type[T]) -> T:
    if payload.get("serialization_version") != ANALYSIS_WORKFLOW_SERIALIZATION_VERSION:
        raise ValueError("Unsupported analysis-workflow serialization version")
    if payload.get("entity_type") != expected_type.__name__:
        raise ValueError("Persisted analysis entity has an unexpected type")
    value = _decode(payload.get("payload"))
    if not isinstance(value, expected_type):
        raise ValueError("Decoded analysis entity has an unexpected type")
    return cast(T, value)


def _encode(value: object) -> Any:
    if isinstance(value, Enum):
        return {"$enum": f"{type(value).__module__}:{type(value).__name__}", "value": value.value}
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, datetime):
        return {"$datetime": value.isoformat()}
    if isinstance(value, tuple):
        return {"$tuple": [_encode(item) for item in value]}
    if is_dataclass(value):
        name = type(value).__name__
        if name not in _DATACLASSES:
            raise TypeError(f"Unsupported nested analysis type: {name}")
        return {
            "$dataclass": name,
            "fields": {field.name: _encode(getattr(value, field.name)) for field in fields(value)},
        }
    raise TypeError(f"Unsupported analysis value: {type(value).__name__}")


def _decode(value: object) -> Any:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if not isinstance(value, dict):
        raise ValueError("Tagged analysis value must be a JSON object")
    if "$datetime" in value:
        raw = value["$datetime"]
        if not isinstance(raw, str):
            raise ValueError("Tagged datetime must be a string")
        return datetime.fromisoformat(raw)
    if "$enum" in value:
        tag = value["$enum"]
        raw = value.get("value")
        if not isinstance(tag, str) or not isinstance(raw, str):
            raise ValueError("Tagged enum is invalid")
        enum_type = _enum_type(tag)
        return enum_type(raw)
    if "$tuple" in value:
        raw_tuple = value["$tuple"]
        if not isinstance(raw_tuple, list):
            raise ValueError("Tagged tuple must be a list")
        return tuple(_decode(item) for item in raw_tuple)
    if "$dataclass" in value:
        name = value["$dataclass"]
        raw_fields = value.get("fields")
        if not isinstance(name, str) or not isinstance(raw_fields, dict):
            raise ValueError("Tagged dataclass is invalid")
        class_type = _DATACLASSES.get(name)
        if class_type is None:
            raise ValueError(f"Unknown analysis dataclass: {name}")
        return class_type(**{str(key): _decode(item) for key, item in raw_fields.items()})
    raise ValueError("Unknown tagged analysis value")


def _enum_type(tag: str) -> type[Enum]:
    from reconstellate_core import (
        fragment_assembly,
        profile_approximation,
        section_extraction,
        units,
    )

    allowed_modules = {
        "reconstellate_core.fragment_assembly": fragment_assembly,
        "reconstellate_core.profile_approximation": profile_approximation,
        "reconstellate_core.section_extraction": section_extraction,
        "reconstellate_core.units": units,
    }
    module_name, separator, class_name = tag.partition(":")
    if not separator or module_name not in allowed_modules:
        raise ValueError(f"Unknown analysis enum: {tag}")
    candidate = getattr(allowed_modules[module_name], class_name, None)
    if not isinstance(candidate, type) or not issubclass(candidate, Enum):
        raise ValueError(f"Unknown analysis enum: {tag}")
    return candidate
