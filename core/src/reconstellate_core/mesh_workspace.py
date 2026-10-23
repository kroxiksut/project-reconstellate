"""Versioned mesh references, viewer projections and manual transform contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance
from reconstellate_core.sources import SourceAvailability, SourceFingerprint
from reconstellate_core.units import LengthUnit

MESH_WORKSPACE_SCHEMA_VERSION = 1


class MeshFormat(StrEnum):
    OBJ = "obj"
    PLY = "ply"
    STL = "stl"


class MeshUnitStatus(StrEnum):
    USER_DECLARED = "user_declared"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True, slots=True)
class MeshBounds:
    minimum: Point3D
    maximum: Point3D

    def __post_init__(self) -> None:
        if (
            self.minimum.x > self.maximum.x
            or self.minimum.y > self.maximum.y
            or self.minimum.z > self.maximum.z
        ):
            raise ValueError("Mesh bounds minimum must not exceed maximum")


@dataclass(frozen=True, slots=True)
class MeshGeometry:
    vertices: tuple[Point3D, ...]
    triangles: tuple[tuple[int, int, int], ...]
    bounds: MeshBounds

    def __post_init__(self) -> None:
        if len(self.vertices) < 3 or not self.triangles:
            raise ValueError("Mesh geometry requires at least three vertices and one triangle")
        vertex_count = len(self.vertices)
        if any(
            len(set(triangle)) != 3 or any(index < 0 or index >= vertex_count for index in triangle)
            for triangle in self.triangles
        ):
            raise ValueError("Mesh triangles must reference three distinct existing vertices")
        expected = bounds_for_points(self.vertices)
        if self.bounds != expected:
            raise ValueError("Mesh bounds must exactly describe its vertices")


@dataclass(frozen=True, slots=True)
class MeshObject:
    id: EntityId
    source_id: EntityId
    source_fingerprint: SourceFingerprint
    mesh_format: MeshFormat
    coordinate_frame_id: EntityId
    length_unit: LengthUnit | None
    unit_status: MeshUnitStatus
    vertex_count: int
    triangle_count: int
    bounds: MeshBounds
    provenance: Provenance
    created_at: datetime
    schema_version: int = MESH_WORKSPACE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MESH_WORKSPACE_SCHEMA_VERSION:
            raise ValueError("Unsupported mesh-object schema version")
        if self.vertex_count < 3 or self.triangle_count < 1:
            raise ValueError("Mesh object counts must describe non-empty triangle geometry")
        if self.unit_status is MeshUnitStatus.USER_DECLARED:
            if self.length_unit in (None, LengthUnit.PIXEL, LengthUnit.UNITLESS):
                raise ValueError("User-declared mesh unit must be physical")
        elif self.length_unit is not None:
            raise ValueError("Unresolved mesh units cannot carry a guessed length unit")
        if self.source_id not in self.provenance.parent_ids:
            raise ValueError("Mesh object provenance must include its external source")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("Mesh object timestamp must be timezone-aware")


class OrientationConstraintKind(StrEnum):
    SUPPORT_PLANE = "support_plane"
    BOUNDARY_PLANE = "boundary_plane"
    AXIS = "axis"
    NORMAL = "normal"
    LANDMARK = "landmark"


class ConstraintDisplayStatus(StrEnum):
    PROPOSED = "proposed"
    SATISFIED = "satisfied"
    VIOLATED = "violated"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class OrientationConstraint:
    id: EntityId
    mesh_object_id: EntityId
    kind: OrientationConstraintKind
    anchor: Point3D
    direction: Point3D | None
    tolerance: float
    evidence_id: EntityId
    provenance: Provenance
    schema_version: int = MESH_WORKSPACE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MESH_WORKSPACE_SCHEMA_VERSION:
            raise ValueError("Unsupported orientation-constraint schema version")
        directional = self.kind is not OrientationConstraintKind.LANDMARK
        if directional != (self.direction is not None):
            raise ValueError("Directional constraints require direction; landmarks forbid it")
        if self.direction is not None:
            norm_squared = self.direction.x**2 + self.direction.y**2 + self.direction.z**2
            if abs(norm_squared - 1.0) > 1e-9:
                raise ValueError("Orientation constraint direction must be a unit vector")
        if not isfinite(self.tolerance) or self.tolerance < 0.0:
            raise ValueError("Orientation constraint tolerance must be finite and non-negative")
        required = {self.mesh_object_id, self.evidence_id}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Orientation constraint provenance must include object and evidence")


@dataclass(frozen=True, slots=True)
class OrientationConstraintDisplay:
    constraint: OrientationConstraint
    status: ConstraintDisplayStatus
    label: str

    def __post_init__(self) -> None:
        if not self.label.strip() or self.label != self.label.strip():
            raise ValueError("Constraint display label must be non-empty and trimmed")


@dataclass(frozen=True, slots=True)
class MeshViewerScene:
    mesh_object: MeshObject
    geometry: MeshGeometry | None
    transform: Transform3D
    source_availability: SourceAvailability
    constraints: tuple[OrientationConstraintDisplay, ...]

    def __post_init__(self) -> None:
        if self.transform.source_frame_id != self.mesh_object.coordinate_frame_id:
            raise ValueError("Viewer transform must originate in the mesh coordinate frame")
        ids = tuple(item.constraint.id for item in self.constraints)
        if ids != tuple(sorted(set(ids), key=str)):
            raise ValueError("Viewer constraints must be unique and deterministic")
        if self.source_availability is SourceAvailability.AVAILABLE:
            if self.geometry is None:
                raise ValueError("Available mesh source requires geometry for viewing")
        elif self.geometry is not None:
            raise ValueError("Unavailable or changed mesh source must not expose decoded geometry")


class ManualTransformEditKind(StrEnum):
    GIZMO_DELTA = "gizmo_delta"
    NUMERIC_ABSOLUTE = "numeric_absolute"


@dataclass(frozen=True, slots=True)
class ManualMeshTransformRevision:
    id: EntityId
    mesh_object_id: EntityId
    predecessor_transform_id: EntityId
    transform: Transform3D
    kind: ManualTransformEditKind
    provenance: Provenance
    created_at: datetime
    schema_version: int = MESH_WORKSPACE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MESH_WORKSPACE_SCHEMA_VERSION:
            raise ValueError("Unsupported manual mesh-transform schema version")
        required = {self.mesh_object_id, self.predecessor_transform_id}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Manual transform provenance must include object and predecessor")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("Manual transform timestamp must be timezone-aware")


def bounds_for_points(points: tuple[Point3D, ...]) -> MeshBounds:
    if not points:
        raise ValueError("Cannot calculate bounds for empty points")
    return MeshBounds(
        Point3D(
            min(point.x for point in points),
            min(point.y for point in points),
            min(point.z for point in points),
        ),
        Point3D(
            max(point.x for point in points),
            max(point.y for point in points),
            max(point.z for point in points),
        ),
    )
