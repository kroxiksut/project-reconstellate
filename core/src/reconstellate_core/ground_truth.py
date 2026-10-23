"""Versioned, backend-neutral ground-truth assembly contracts."""

from __future__ import annotations

from dataclasses import dataclass

from reconstellate_core.geometry3d import Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.units import LengthUnit

GROUND_TRUTH_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class GroundTruthFragment:
    """A fragment and its rigid pose in the assembly coordinate frame."""

    fragment_id: EntityId
    mesh_reference: str
    transform: Transform3D

    def __post_init__(self) -> None:
        if not self.mesh_reference or self.mesh_reference.isspace():
            raise ValueError("Ground-truth mesh reference must not be empty")


@dataclass(frozen=True, slots=True)
class GroundTruthAssembly:
    """A portable assembly independent of Blender, Open3D, or file layout."""

    id: EntityId
    target_frame_id: EntityId
    length_unit: LengthUnit
    coordinate_convention: str
    fragments: tuple[GroundTruthFragment, ...]
    source_format: str | None = None
    schema_version: int = GROUND_TRUTH_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != GROUND_TRUTH_SCHEMA_VERSION:
            raise ValueError(f"Unsupported ground-truth schema version: {self.schema_version}")
        if not self.coordinate_convention or self.coordinate_convention.isspace():
            raise ValueError("Coordinate convention must not be empty")
        fragment_ids = [fragment.fragment_id for fragment in self.fragments]
        if len(fragment_ids) != len(set(fragment_ids)):
            raise ValueError("Ground-truth fragment identifiers must be unique")
        for fragment in self.fragments:
            if fragment.transform.target_frame_id != self.target_frame_id:
                raise ValueError("Every fragment transform must target the assembly frame")
