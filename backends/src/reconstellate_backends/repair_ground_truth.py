"""Clean-room adapter for the documented RePAIR ground-truth JSON shape."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from math import isfinite, sqrt

from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.ground_truth import GroundTruthAssembly, GroundTruthFragment
from reconstellate_core.identifiers import EntityId
from reconstellate_core.units import LengthUnit

REPAIR_GROUND_TRUTH_SOURCE_FORMAT = "repair-ground-truth-json-v0"


def parse_repair_ground_truth(
    payload: Mapping[str, object],
    *,
    assembly_id: EntityId,
    target_frame_id: EntityId,
    length_unit: LengthUnit,
) -> GroundTruthAssembly:
    """Convert RePAIR's fragment-keyed Blender JSON into the neutral v1 schema.

    RePAIR files do not carry units or coordinate-frame identifiers, so callers
    must provide them from dataset metadata instead of relying on an implicit guess.
    """

    fragments: list[GroundTruthFragment] = []
    for fragment_name in sorted(payload):
        raw_fragment = payload[fragment_name]
        if not isinstance(raw_fragment, Mapping):
            raise ValueError(f"Ground-truth entry {fragment_name!r} must be an object")
        location = _numeric_vector(raw_fragment.get("location"), 3, "location")
        raw_quaternion = _numeric_vector(
            raw_fragment.get("rotation_quaternion"), 4, "rotation_quaternion"
        )
        norm = sqrt(sum(value * value for value in raw_quaternion))
        if norm == 0.0:
            raise ValueError("Ground-truth quaternion must not be zero")
        rotation = Quaternion(*(value / norm for value in raw_quaternion))
        fragment_id = EntityId(f"{assembly_id}:fragment:{fragment_name}")
        source_frame_id = EntityId(f"{fragment_id}:source-frame")
        fragments.append(
            GroundTruthFragment(
                fragment_id=fragment_id,
                mesh_reference=f"{fragment_name}.obj",
                transform=Transform3D(
                    id=EntityId(f"{fragment_id}:ground-truth-transform"),
                    source_frame_id=source_frame_id,
                    target_frame_id=target_frame_id,
                    translation=Point3D(*location),
                    rotation=rotation,
                ),
            )
        )
    return GroundTruthAssembly(
        id=assembly_id,
        target_frame_id=target_frame_id,
        length_unit=length_unit,
        coordinate_convention=(
            "Blender world axes; rigid pose maps a centered source mesh into the assembly "
            "frame; quaternion order is scalar-first (w, x, y, z)"
        ),
        fragments=tuple(fragments),
        source_format=REPAIR_GROUND_TRUTH_SOURCE_FORMAT,
    )


def _numeric_vector(value: object, length: int, field_name: str) -> tuple[float, ...]:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        raise ValueError(f"Ground-truth {field_name} must be an array")
    if len(value) != length:
        raise ValueError(f"Ground-truth {field_name} must contain {length} numbers")
    result: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int | float):
            raise ValueError(f"Ground-truth {field_name} must contain only numbers")
        number = float(item)
        if not isfinite(number):
            raise ValueError(f"Ground-truth {field_name} must contain finite numbers")
        result.append(number)
    return tuple(result)
