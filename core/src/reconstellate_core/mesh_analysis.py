"""Versioned generic mesh feature, orientation and circle-fit contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry3d import Point3D
from reconstellate_core.geometry3d_ops import is_unit
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.sources import SourceFingerprint
from reconstellate_core.units import LengthUnit

MESH_ANALYSIS_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class ConnectedMeshComponent:
    triangle_indices: tuple[int, ...]

    def __post_init__(self) -> None:
        _validate_indices(self.triangle_indices, "Component triangles")


@dataclass(frozen=True, slots=True)
class BoundaryPath3D:
    vertex_indices: tuple[int, ...]
    closed: bool

    def __post_init__(self) -> None:
        if len(self.vertex_indices) < (3 if self.closed else 2):
            raise ValueError("Boundary path has insufficient vertices")
        if len(self.vertex_indices) != len(set(self.vertex_indices)):
            raise ValueError("Boundary path vertices must not repeat")


@dataclass(frozen=True, slots=True)
class IndexedDirection3D:
    index: int
    direction: Point3D

    def __post_init__(self) -> None:
        if self.index < 0 or not is_unit(self.direction):
            raise ValueError("Indexed direction requires non-negative index and unit vector")


@dataclass(frozen=True, slots=True)
class PrincipalFrame3D:
    origin: Point3D
    first_axis: Point3D
    second_axis: Point3D
    third_axis: Point3D
    variances: tuple[float, float, float]

    def __post_init__(self) -> None:
        axes = (self.first_axis, self.second_axis, self.third_axis)
        if not all(is_unit(axis) for axis in axes):
            raise ValueError("Principal-frame axes must be unit vectors")
        if any(not isfinite(value) or value < 0.0 for value in self.variances):
            raise ValueError("Principal variances must be finite and non-negative")
        if self.variances != tuple(sorted(self.variances, reverse=True)):
            raise ValueError("Principal variances must be descending")


@dataclass(frozen=True, slots=True)
class LocalCurvatureSample:
    vertex_index: int
    normal_deviation_radians: float

    def __post_init__(self) -> None:
        if self.vertex_index < 0 or not isfinite(self.normal_deviation_radians):
            raise ValueError("Curvature sample must be finite and indexed")
        if self.normal_deviation_radians < 0.0:
            raise ValueError("Curvature deviation cannot be negative")


@dataclass(frozen=True, slots=True)
class PlanarRegionCandidate:
    triangle_indices: tuple[int, ...]
    origin: Point3D
    normal: Point3D
    root_mean_square_residual: float
    support: float

    def __post_init__(self) -> None:
        _validate_indices(self.triangle_indices, "Planar-region triangles")
        _validate_quality(self.root_mean_square_residual, self.support, "Planar region")
        if not is_unit(self.normal):
            raise ValueError("Planar-region normal must be a unit vector")


@dataclass(frozen=True, slots=True)
class CircularPatchCandidate:
    boundary_path_index: int
    center: Point3D
    normal: Point3D
    radius: float
    root_mean_square_residual: float
    support: float

    def __post_init__(self) -> None:
        if self.boundary_path_index < 0 or not is_unit(self.normal):
            raise ValueError("Circular patch requires boundary index and unit normal")
        if not isfinite(self.radius) or self.radius <= 0.0:
            raise ValueError("Circular-patch radius must be finite and positive")
        _validate_quality(self.root_mean_square_residual, self.support, "Circular patch")


@dataclass(frozen=True, slots=True)
class MeshFeatureSet:
    mesh_object_id: EntityId
    components: tuple[ConnectedMeshComponent, ...]
    boundaries: tuple[BoundaryPath3D, ...]
    triangle_normals: tuple[IndexedDirection3D, ...]
    vertex_normals: tuple[IndexedDirection3D, ...]
    principal_frame: PrincipalFrame3D
    local_curvature: tuple[LocalCurvatureSample, ...]
    planar_regions: tuple[PlanarRegionCandidate, ...]
    circular_patches: tuple[CircularPatchCandidate, ...]
    provenance: Provenance

    def __post_init__(self) -> None:
        if not self.components or not self.triangle_normals or not self.vertex_normals:
            raise ValueError("Mesh feature set requires topology and normals")
        if self.mesh_object_id not in self.provenance.parent_ids:
            raise ValueError("Mesh feature provenance must include mesh object")


@dataclass(frozen=True, slots=True)
class ThreePointCircleSeed:
    id: EntityId
    mesh_object_id: EntityId
    points: tuple[Point3D, Point3D, Point3D]
    evidence_ids: tuple[EntityId, EntityId, EntityId]
    center: Point3D
    normal: Point3D
    radius: float
    arc_span_radians: float
    conditioning: float
    provenance: Provenance

    def __post_init__(self) -> None:
        if len(set(self.points)) != 3 or len(set(self.evidence_ids)) != 3:
            raise ValueError("Circle seed requires three distinct points and evidence ids")
        if not is_unit(self.normal):
            raise ValueError("Circle seed normal must be a unit vector")
        if not isfinite(self.radius) or self.radius <= 0.0:
            raise ValueError("Circle seed radius must be finite and positive")
        if not 0.0 < self.arc_span_radians <= 6.283185307179586:
            raise ValueError("Circle seed arc span must be within (0, 2π]")
        if not isfinite(self.conditioning) or not 0.0 < self.conditioning <= 1.0:
            raise ValueError("Circle seed conditioning must be within (0, 1]")
        required = {self.mesh_object_id, *self.evidence_ids}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Circle seed provenance must include object and point evidence")


@dataclass(frozen=True, slots=True)
class CircleRefinementResult:
    id: EntityId
    seed_id: EntityId
    center: Point3D
    normal: Point3D
    radius: float
    root_mean_square_residual: float
    support: float
    provenance: Provenance

    def __post_init__(self) -> None:
        if not is_unit(self.normal):
            raise ValueError("Refined circle normal must be a unit vector")
        if not isfinite(self.radius) or self.radius <= 0.0:
            raise ValueError("Refined circle radius must be finite and positive")
        _validate_quality(self.root_mean_square_residual, self.support, "Refined circle")
        if self.seed_id not in self.provenance.parent_ids:
            raise ValueError("Circle refinement provenance must include seed")


@dataclass(frozen=True, slots=True)
class OrientationAnalysisRequest:
    id: EntityId
    mesh_object_id: EntityId
    source_fingerprint: SourceFingerprint
    coordinate_frame_id: EntityId
    length_unit: LengthUnit
    backend_id: str
    backend_version: str
    parameters: tuple[Parameter, ...]
    created_at: datetime
    schema_version: int = MESH_ANALYSIS_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MESH_ANALYSIS_SCHEMA_VERSION:
            raise ValueError("Unsupported orientation-analysis request schema")
        if self.length_unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError("Orientation analysis requires physical mesh units")
        if not self.backend_id.strip() or not self.backend_version.strip():
            raise ValueError("Orientation analysis requires backend identity")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Orientation parameters must be unique and deterministic")
        _validate_time(self.created_at, "Orientation request")


class OrientationCandidateKind(StrEnum):
    SUPPORT_PLANE = "support_plane"
    BOUNDARY_PLANE = "boundary_plane"
    AXIS = "axis"
    NORMAL = "normal"


class OrientationCandidateStatus(StrEnum):
    VALID = "valid"
    AMBIGUOUS = "ambiguous"
    LOW_SUPPORT = "low_support"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class OrientationCandidate:
    id: EntityId
    rank: int
    kind: OrientationCandidateKind
    anchor: Point3D
    direction: Point3D
    residual: float
    support: float
    status: OrientationCandidateStatus
    uncertainty: Uncertainty
    rejection_reason: str | None
    provenance: Provenance

    def __post_init__(self) -> None:
        if self.rank < 1 or not is_unit(self.direction):
            raise ValueError("Orientation candidate requires positive rank and unit direction")
        _validate_quality(self.residual, self.support, "Orientation candidate")
        if (self.status is OrientationCandidateStatus.REJECTED) != (
            self.rejection_reason is not None
        ):
            raise ValueError("Only rejected orientation candidates require rejection reason")


@dataclass(frozen=True, slots=True)
class OrientationAnalysisResult:
    id: EntityId
    request_id: EntityId
    backend_id: str
    backend_version: str
    candidates: tuple[OrientationCandidate, ...]
    created_at: datetime
    schema_version: int = MESH_ANALYSIS_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MESH_ANALYSIS_SCHEMA_VERSION:
            raise ValueError("Unsupported orientation-analysis result schema")
        if not self.backend_id.strip() or not self.backend_version.strip():
            raise ValueError("Orientation result requires backend identity")
        ranks = tuple(item.rank for item in self.candidates)
        if ranks != tuple(range(1, len(self.candidates) + 1)):
            raise ValueError("Orientation candidate ranks must be contiguous")
        _validate_time(self.created_at, "Orientation result")


class OrientationUseMode(StrEnum):
    ACCEPTED_HYPOTHESIS = "accepted_hypothesis"
    RESEARCH_SWEEP = "research_sweep"
    IMPORT_POSE = "import_pose"


@dataclass(frozen=True, slots=True)
class OrientationUseAuthorization:
    mesh_object_id: EntityId
    mode: OrientationUseMode
    orientation_candidate_id: EntityId | None
    parameter_snapshot_id: EntityId | None

    def __post_init__(self) -> None:
        if self.mode is OrientationUseMode.ACCEPTED_HYPOTHESIS:
            if self.orientation_candidate_id is None or self.parameter_snapshot_id is not None:
                raise ValueError("Accepted orientation requires candidate only")
        elif self.mode is OrientationUseMode.RESEARCH_SWEEP:
            if self.parameter_snapshot_id is None or self.orientation_candidate_id is not None:
                raise ValueError("Research sweep requires parameter snapshot only")
        elif self.orientation_candidate_id is not None or self.parameter_snapshot_id is not None:
            raise ValueError("Import pose cannot claim orientation evidence")


def _validate_indices(indices: tuple[int, ...], label: str) -> None:
    if not indices or indices != tuple(sorted(set(indices))) or indices[0] < 0:
        raise ValueError(f"{label} must be non-empty, unique and deterministic")


def _validate_quality(residual: float, support: float, label: str) -> None:
    if not isfinite(residual) or residual < 0.0:
        raise ValueError(f"{label} residual must be finite and non-negative")
    if not isfinite(support) or not 0.0 <= support <= 1.0:
        raise ValueError(f"{label} support must be within [0, 1]")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
