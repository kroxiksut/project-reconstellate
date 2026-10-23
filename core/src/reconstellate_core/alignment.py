"""Generic geometry-alignment preview and context contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.geometry3d_ops import dot, is_unit
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance

ALIGNMENT_SCHEMA_VERSION = 1


class AlignmentPrimitiveKind(StrEnum):
    POINT = "point"
    LINE_AXIS = "line_axis"
    PLANE_NORMAL = "plane_normal"
    CIRCLE = "circle"
    SURFACE_REGION = "surface_region"
    PRINCIPAL_FRAME_BOUNDS = "principal_frame_bounds"
    COORDINATE_FRAME = "coordinate_frame"


@dataclass(frozen=True, slots=True)
class AlignmentPrimitive3D:
    id: EntityId
    kind: AlignmentPrimitiveKind
    coordinate_frame_id: EntityId
    anchor: Point3D
    primary_direction: Point3D | None
    secondary_direction: Point3D | None
    radius: float | None
    evidence_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        directional = self.kind is not AlignmentPrimitiveKind.POINT
        if directional != (self.primary_direction is not None):
            raise ValueError("Non-point alignment primitives require primary direction")
        if self.primary_direction is not None and not is_unit(self.primary_direction):
            raise ValueError("Alignment primary direction must be a unit vector")
        frame_kinds = {
            AlignmentPrimitiveKind.PRINCIPAL_FRAME_BOUNDS,
            AlignmentPrimitiveKind.COORDINATE_FRAME,
        }
        if (self.kind in frame_kinds) != (self.secondary_direction is not None):
            raise ValueError("Frame alignment primitives require secondary direction")
        if self.secondary_direction is not None:
            if not is_unit(self.secondary_direction):
                raise ValueError("Alignment secondary direction must be a unit vector")
            assert self.primary_direction is not None
            if abs(dot(self.primary_direction, self.secondary_direction)) > 1e-9:
                raise ValueError("Alignment frame directions must be orthogonal")
        if self.kind is AlignmentPrimitiveKind.CIRCLE:
            if self.radius is None or not isfinite(self.radius) or self.radius <= 0.0:
                raise ValueError("Circle alignment primitive requires positive radius")
        elif self.radius is not None:
            raise ValueError("Only circle alignment primitive may carry radius")
        if self.evidence_ids != tuple(sorted(set(self.evidence_ids), key=str)):
            raise ValueError("Alignment evidence ids must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class AlignmentCommand:
    id: EntityId
    source_object_id: EntityId
    source_revision_id: EntityId
    source: AlignmentPrimitive3D
    target: AlignmentPrimitive3D
    provenance: Provenance
    created_at: datetime
    schema_version: int = ALIGNMENT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != ALIGNMENT_SCHEMA_VERSION:
            raise ValueError("Unsupported alignment-command schema version")
        if self.source.coordinate_frame_id == self.target.coordinate_frame_id:
            raise ValueError("Alignment source and target frames must differ")
        required = {self.source_object_id, self.source_revision_id, self.source.id, self.target.id}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Alignment command provenance is incomplete")
        _validate_time(self.created_at, "Alignment command")


class ConstraintCheckStatus(StrEnum):
    SATISFIED = "satisfied"
    VIOLATED = "violated"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class AlignmentConstraintCheck:
    name: str
    status: ConstraintCheckStatus
    residual: float
    tolerance: float

    def __post_init__(self) -> None:
        if not self.name.strip() or self.name != self.name.strip():
            raise ValueError("Alignment check name must be non-empty and trimmed")
        if any(not isfinite(value) or value < 0.0 for value in (self.residual, self.tolerance)):
            raise ValueError("Alignment check residual/tolerance must be finite and non-negative")


class DiagnosticSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class AlignmentDiagnostic:
    code: str
    severity: DiagnosticSeverity
    message: str

    def __post_init__(self) -> None:
        if not self.code.strip() or not self.message.strip():
            raise ValueError("Alignment diagnostic requires code and message")


@dataclass(frozen=True, slots=True)
class AlignmentPreview:
    id: EntityId
    command_id: EntityId
    transform: Transform3D
    checks: tuple[AlignmentConstraintCheck, ...]
    diagnostics: tuple[AlignmentDiagnostic, ...]
    alternatives: tuple[Transform3D, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = ALIGNMENT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != ALIGNMENT_SCHEMA_VERSION:
            raise ValueError("Unsupported alignment-preview schema version")
        names = tuple(item.name for item in self.checks)
        if names != tuple(sorted(set(names))) or not names:
            raise ValueError("Alignment checks must be non-empty, unique and deterministic")
        codes = tuple(item.code for item in self.diagnostics)
        if codes != tuple(sorted(set(codes))):
            raise ValueError("Alignment diagnostics must be unique and deterministic")
        if self.command_id not in self.provenance.parent_ids:
            raise ValueError("Alignment preview provenance must include command")
        _validate_time(self.created_at, "Alignment preview")


@dataclass(frozen=True, slots=True)
class AppliedAlignment:
    id: EntityId
    preview_id: EntityId
    transform: Transform3D
    provenance: Provenance
    created_at: datetime

    def __post_init__(self) -> None:
        if self.preview_id not in self.provenance.parent_ids:
            raise ValueError("Applied alignment provenance must include preview")
        _validate_time(self.created_at, "Applied alignment")


@dataclass(frozen=True, slots=True)
class CameraAlignmentCommand:
    id: EntityId
    viewport_id: EntityId
    view_direction: Point3D
    up_direction: Point3D

    def __post_init__(self) -> None:
        if not is_unit(self.view_direction) or not is_unit(self.up_direction):
            raise ValueError("Camera alignment directions must be unit vectors")
        if abs(dot(self.view_direction, self.up_direction)) > 1e-9:
            raise ValueError("Camera view and up directions must be orthogonal")


@dataclass(frozen=True, slots=True)
class CameraAlignmentResult:
    command_id: EntityId
    viewport_id: EntityId
    view_direction: Point3D
    up_direction: Point3D


class AlignmentContextKind(StrEnum):
    ORIENTATION_HYPOTHESIS = "orientation_hypothesis"
    ASSEMBLY_DRAFT = "assembly_draft"
    FRAGMENT_PLACEMENT = "fragment_placement"
    REGISTRATION_SEED = "registration_seed"
    SECTION_FRAME = "section_frame"


@dataclass(frozen=True, slots=True)
class AlignmentContextProjection:
    id: EntityId
    preview_id: EntityId
    context_kind: AlignmentContextKind
    context_parent_id: EntityId
    transform: Transform3D
    provenance: Provenance

    def __post_init__(self) -> None:
        required = {self.preview_id, self.context_parent_id}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Alignment context provenance is incomplete")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
