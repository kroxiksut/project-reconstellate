"""Versioned contracts for generic three-dimensional section extraction."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry2d import Point2D
from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.geometry3d_ops import is_unit
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import MeshGeometry
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.units import LengthUnit

SECTION_EXTRACTION_SCHEMA_VERSION = 1


class SectionSourceKind(StrEnum):
    MESH_OBJECT = "mesh_object"
    FRAGMENT_ASSEMBLY = "fragment_assembly"


@dataclass(frozen=True, slots=True)
class SectionPlane3D:
    origin: Point3D
    normal: Point3D

    def __post_init__(self) -> None:
        if not is_unit(self.normal):
            raise ValueError("Section plane normal must be a unit vector")


@dataclass(frozen=True, slots=True)
class SectionDefinition:
    id: EntityId
    revision_id: EntityId
    revision: int
    supersedes_revision_id: EntityId | None
    source_kind: SectionSourceKind
    source_entity_id: EntityId
    source_revision_id: EntityId
    source_frame_id: EntityId
    section_frame_id: EntityId
    orientation_revision_id: EntityId
    alignment_projection_id: EntityId
    plane: SectionPlane3D
    axis_origin: Point3D | None
    axis_direction: Point3D | None
    angle_radians: float | None
    length_unit: LengthUnit
    intersection_tolerance: float
    parameters: tuple[Parameter, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = SECTION_EXTRACTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SECTION_EXTRACTION_SCHEMA_VERSION:
            raise ValueError("Unsupported section-definition schema version")
        if self.id == self.revision_id or self.source_entity_id == self.source_revision_id:
            raise ValueError("Section identities and revisions must be distinct")
        if self.revision < 1 or (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Section-definition revision chain is inconsistent")
        if self.source_frame_id == self.section_frame_id:
            raise ValueError("Source and section frames must differ")
        if (self.axis_origin is None) != (self.axis_direction is None):
            raise ValueError("Section axis requires both origin and direction")
        if self.axis_direction is not None and not is_unit(self.axis_direction):
            raise ValueError("Section axis direction must be a unit vector")
        if self.angle_radians is not None and not isfinite(self.angle_radians):
            raise ValueError("Section angle must be finite")
        if self.length_unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError("3D section requires physical units")
        if not isfinite(self.intersection_tolerance) or self.intersection_tolerance <= 0.0:
            raise ValueError("Intersection tolerance must be finite and positive")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Section parameters must be unique and deterministic")
        required = {
            self.source_revision_id,
            self.orientation_revision_id,
            self.alignment_projection_id,
        }
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Section-definition provenance is incomplete")
        _validate_time(self.created_at, "Section definition")


class SectionPathStatus(StrEnum):
    CONTINUOUS = "continuous"
    GAP = "gap"
    FRACTURE_CONTAMINATED = "fracture_contaminated"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class SectionPath:
    points_3d: tuple[Point3D, ...]
    points_2d: tuple[Point2D, ...]
    closed: bool
    length: float
    status: SectionPathStatus
    triangle_indices: tuple[int, ...]

    def __post_init__(self) -> None:
        if len(self.points_3d) < 2 or len(self.points_3d) != len(self.points_2d):
            raise ValueError("Section path requires paired 3D/2D points")
        if not isfinite(self.length) or self.length <= 0.0:
            raise ValueError("Section path length must be finite and positive")
        if self.triangle_indices != tuple(sorted(set(self.triangle_indices))):
            raise ValueError("Section path triangles must be unique and deterministic")


class SectionBoundaryRole(StrEnum):
    EXTERIOR = "exterior"
    INTERIOR = "interior"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class SectionBoundary:
    id: EntityId
    path_index: int
    role: SectionBoundaryRole
    support: float

    def __post_init__(self) -> None:
        if self.path_index < 0 or not isfinite(self.support) or not 0.0 <= self.support <= 1.0:
            raise ValueError("Section boundary requires valid path index and support")


class ThicknessSampleStatus(StrEnum):
    OBSERVED = "observed"
    MISSING = "missing"
    AMBIGUOUS = "ambiguous"
    FRACTURE_CONTAMINATED = "fracture_contaminated"


@dataclass(frozen=True, slots=True)
class SectionThicknessSample:
    coordinate: float
    value: float | None
    unit: LengthUnit
    status: ThicknessSampleStatus

    def __post_init__(self) -> None:
        if not isfinite(self.coordinate) or self.coordinate < 0.0:
            raise ValueError("Thickness coordinate must be finite and non-negative")
        if self.unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError("Thickness sample requires physical units")
        if self.status is ThicknessSampleStatus.OBSERVED:
            if self.value is None or not isfinite(self.value) or self.value <= 0.0:
                raise ValueError("Observed thickness must be finite and positive")
        elif self.value is not None:
            raise ValueError("Unobserved thickness sample cannot carry a value")


class SectionCandidateStatus(StrEnum):
    VALID = "valid"
    DEGENERATE = "degenerate"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class SectionCandidate:
    id: EntityId
    definition_revision_id: EntityId
    paths: tuple[SectionPath, ...]
    boundaries: tuple[SectionBoundary, ...]
    thickness_samples: tuple[SectionThicknessSample, ...]
    total_length: float
    angular_support: float
    continuity: float
    radius_consistency: float | None
    root_mean_square_residual: float
    uncertainty: Uncertainty
    status: SectionCandidateStatus
    reasons: tuple[str, ...]
    provenance: Provenance

    def __post_init__(self) -> None:
        metrics = (
            self.total_length,
            self.angular_support,
            self.continuity,
            self.root_mean_square_residual,
        )
        if any(not isfinite(value) or value < 0.0 for value in metrics):
            raise ValueError("Section candidate metrics must be finite and non-negative")
        if self.angular_support > 1.0 or self.continuity > 1.0:
            raise ValueError("Section support metrics must be within [0, 1]")
        if self.radius_consistency is not None and not 0.0 <= self.radius_consistency <= 1.0:
            raise ValueError("Radius consistency must be within [0, 1]")
        if self.status is SectionCandidateStatus.VALID and not self.paths:
            raise ValueError("Valid section candidate requires paths")
        if self.reasons != tuple(sorted(set(self.reasons))):
            raise ValueError("Section candidate reasons must be unique and deterministic")
        if self.definition_revision_id not in self.provenance.parent_ids:
            raise ValueError("Section candidate provenance must include definition revision")


@dataclass(frozen=True, slots=True)
class SectionExtractionResult:
    id: EntityId
    definition_revision_id: EntityId
    candidate: SectionCandidate
    backend_id: str
    backend_version: str
    provenance: Provenance
    created_at: datetime
    schema_version: int = SECTION_EXTRACTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SECTION_EXTRACTION_SCHEMA_VERSION:
            raise ValueError("Unsupported section-result schema version")
        if self.candidate.definition_revision_id != self.definition_revision_id:
            raise ValueError("Section result candidate references another definition")
        if not self.backend_id.strip() or not self.backend_version.strip():
            raise ValueError("Section result requires backend identity")
        required = {self.definition_revision_id, self.candidate.id}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Section result provenance is incomplete")
        _validate_time(self.created_at, "Section result")


class SectionFamilyKind(StrEnum):
    RADIAL = "radial"
    CONCENTRIC = "concentric"


@dataclass(frozen=True, slots=True)
class SectionResourceBudget:
    maximum_sections: int
    maximum_intersections: int

    def __post_init__(self) -> None:
        if self.maximum_sections < 1 or self.maximum_intersections < 1:
            raise ValueError("Section resource budget must be positive")


@dataclass(frozen=True, slots=True)
class SectionFamilyDefinition:
    id: EntityId
    source_kind: SectionSourceKind
    source_entity_id: EntityId
    source_revision_id: EntityId
    orientation_revision_id: EntityId
    alignment_projection_id: EntityId
    source_frame_id: EntityId
    section_frame_id: EntityId
    kind: SectionFamilyKind
    axis_origin: Point3D
    axis_direction: Point3D
    reference_normal: Point3D
    angle_start_radians: float
    angle_end_radians: float
    angle_step_radians: float | None
    offsets: tuple[float, ...]
    adaptive_sampling: bool
    length_unit: LengthUnit
    intersection_tolerance: float
    resource_budget: SectionResourceBudget
    evidence_id: EntityId
    provenance: Provenance
    created_at: datetime

    def __post_init__(self) -> None:
        if not is_unit(self.axis_direction) or not is_unit(self.reference_normal):
            raise ValueError("Section family directions must be unit vectors")
        if self.kind is SectionFamilyKind.RADIAL:
            if self.angle_step_radians is None and not self.adaptive_sampling:
                raise ValueError("Radial family requires angle step or adaptive sampling")
            if self.offsets:
                raise ValueError("Radial family cannot carry concentric offsets")
        elif not self.offsets or self.angle_step_radians is not None:
            raise ValueError("Concentric family requires offsets and no angle step")
        if self.angle_step_radians is not None and self.angle_step_radians <= 0.0:
            raise ValueError("Section family angle step must be positive")
        if self.angle_end_radians < self.angle_start_radians:
            raise ValueError("Section family angle range is reversed")
        if self.offsets != tuple(sorted(set(self.offsets))):
            raise ValueError("Section family offsets must be unique and deterministic")
        if self.length_unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError("Section family requires physical units")
        if self.intersection_tolerance <= 0.0:
            raise ValueError("Section family tolerance must be positive")
        required = {
            self.source_revision_id,
            self.orientation_revision_id,
            self.alignment_projection_id,
            self.evidence_id,
        }
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Section family provenance is incomplete")
        _validate_time(self.created_at, "Section family")


@dataclass(frozen=True, slots=True)
class SectionMeshInput:
    member_entity_id: EntityId
    member_revision_id: EntityId
    geometry: MeshGeometry
    transform_to_source: Transform3D
    fracture_triangle_indices: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.fracture_triangle_indices != tuple(sorted(set(self.fracture_triangle_indices))):
            raise ValueError("Fracture triangles must be unique and deterministic")
        if any(
            index < 0 or index >= len(self.geometry.triangles)
            for index in self.fracture_triangle_indices
        ):
            raise ValueError("Fracture triangle index is outside geometry")


@dataclass(frozen=True, slots=True)
class SectionExtractionInput:
    source_entity_id: EntityId
    source_revision_id: EntityId
    meshes: tuple[SectionMeshInput, ...]

    def __post_init__(self) -> None:
        if not self.meshes:
            raise ValueError("Section extraction input requires geometry")
        identities = tuple(item.member_entity_id for item in self.meshes)
        if identities != tuple(sorted(set(identities), key=str)):
            raise ValueError("Section input members must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class ProfileSeriesEntry:
    order: int
    definition_revision_id: EntityId
    angle_radians: float | None
    result_id: EntityId
    candidate_id: EntityId
    status: SectionCandidateStatus

    def __post_init__(self) -> None:
        if self.order < 1:
            raise ValueError("Profile-series entry order must be positive")
        if self.angle_radians is not None and not isfinite(self.angle_radians):
            raise ValueError("Profile-series angle must be finite")


@dataclass(frozen=True, slots=True)
class ProfileSeries:
    id: EntityId
    family_id: EntityId
    entries: tuple[ProfileSeriesEntry, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = SECTION_EXTRACTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SECTION_EXTRACTION_SCHEMA_VERSION:
            raise ValueError("Unsupported profile-series schema version")
        orders = tuple(item.order for item in self.entries)
        if not self.entries or orders != tuple(range(1, len(self.entries) + 1)):
            raise ValueError("Profile-series entries must be non-empty and contiguous")
        if self.family_id not in self.provenance.parent_ids:
            raise ValueError("Profile-series provenance must include family")
        _validate_time(self.created_at, "Profile series")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
