"""Versioned three-dimensional geometry and rigid-transform contracts."""

from __future__ import annotations

from dataclasses import dataclass
from math import isclose, isfinite, sqrt

from reconstellate_core.identifiers import EntityId

TRANSFORM3D_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class Point3D:
    x: float
    y: float
    z: float

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (self.x, self.y, self.z)):
            raise ValueError("Point3D coordinates must be finite")


@dataclass(frozen=True, slots=True)
class Quaternion:
    """Unit quaternion in scalar-first `(w, x, y, z)` order."""

    w: float
    x: float
    y: float
    z: float

    def __post_init__(self) -> None:
        values = (self.w, self.x, self.y, self.z)
        if not all(isfinite(value) for value in values):
            raise ValueError("Quaternion components must be finite")
        norm = sqrt(sum(value * value for value in values))
        if not isclose(norm, 1.0, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError("Quaternion must be normalised")

    @classmethod
    def identity(cls) -> Quaternion:
        return cls(1.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True, slots=True)
class Transform3D:
    """Non-destructive rigid transform between two explicit coordinate frames."""

    id: EntityId
    source_frame_id: EntityId
    target_frame_id: EntityId
    translation: Point3D
    rotation: Quaternion
    schema_version: int = TRANSFORM3D_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != TRANSFORM3D_SCHEMA_VERSION:
            raise ValueError(f"Unsupported Transform3D schema version: {self.schema_version}")

    @classmethod
    def identity(cls, frame_id: EntityId) -> Transform3D:
        return cls(
            id=EntityId.new(),
            source_frame_id=frame_id,
            target_frame_id=frame_id,
            translation=Point3D(0.0, 0.0, 0.0),
            rotation=Quaternion.identity(),
        )
