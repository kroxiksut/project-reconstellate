"""Versioned, method-neutral reconstruction hypothesis contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry2d import (
    Axis2D,
    Curve2D,
    CurveLoop2D,
    ProfileContour2D,
    ProfileExtent,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import MeshBounds, MeshGeometry
from reconstellate_core.profile_matching import ReferenceSearchContext
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.units import LengthUnit

RECONSTRUCTION_SCHEMA_VERSION = 1


class ReconstructionMethodKind(StrEnum):
    SURFACE_OF_REVOLUTION = "surface_of_revolution"
    NON_ROTATIONAL = "non_rotational"


@dataclass(frozen=True, slots=True)
class ReconstructionMethodSpec:
    method_id: str
    method_version: str
    kind: ReconstructionMethodKind
    requires_axis: bool
    requires_physical_scale: bool
    supported_topologies: tuple[str, ...]
    capabilities: tuple[str, ...]
    schema_version: int = RECONSTRUCTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RECONSTRUCTION_SCHEMA_VERSION:
            raise ValueError("Unsupported reconstruction-method schema version")
        for label, value in (
            ("method id", self.method_id),
            ("method version", self.method_version),
        ):
            if not value.strip() or value != value.strip():
                raise ValueError(f"Reconstruction {label} must be non-empty and trimmed")
        for label, values in (
            ("topologies", self.supported_topologies),
            ("capabilities", self.capabilities),
        ):
            if values != tuple(sorted(set(values))):
                raise ValueError(f"Reconstruction method {label} must be deterministic")


class ReconstructionConstraintStatus(StrEnum):
    SATISFIED = "satisfied"
    VIOLATED = "violated"


@dataclass(frozen=True, slots=True)
class ReconstructionConstraintCheck:
    code: str
    status: ReconstructionConstraintStatus
    detail: str

    def __post_init__(self) -> None:
        if not self.code.strip() or self.code != self.code.strip():
            raise ValueError("Reconstruction constraint code must be non-empty and trimmed")
        if not self.detail.strip() or self.detail != self.detail.strip():
            raise ValueError("Reconstruction constraint detail must be non-empty and trimmed")


@dataclass(frozen=True, slots=True)
class ReconstructionCapabilityReport:
    method: ReconstructionMethodSpec
    checks: tuple[ReconstructionConstraintCheck, ...]

    def __post_init__(self) -> None:
        codes = tuple(item.code for item in self.checks)
        if not self.checks or codes != tuple(sorted(set(codes))):
            raise ValueError("Reconstruction checks must be non-empty and deterministic")

    @property
    def ready(self) -> bool:
        return all(item.status is ReconstructionConstraintStatus.SATISFIED for item in self.checks)


@dataclass(frozen=True, slots=True)
class ReconstructionSetup:
    accepted_profile_id: EntityId
    profile_revision_id: EntityId
    profile_geometry_id: EntityId
    profile_curve: Curve2D
    acceptance_revision_id: EntityId
    contour: ProfileContour2D
    axis_id: EntityId
    axis_revision_id: EntityId
    axis: Axis2D
    coordinate_frame_id: EntityId
    length_unit: LengthUnit
    method: ReconstructionMethodSpec
    radial_samples: int
    parameters: tuple[Parameter, ...]
    search_context: ReferenceSearchContext | None = None
    analogue_reference_ids: tuple[EntityId, ...] = ()

    def __post_init__(self) -> None:
        if self.radial_samples < 3 or self.radial_samples > 4096:
            raise ValueError("Reconstruction radial samples must be within [3, 4096]")
        if self.analogue_reference_ids != tuple(sorted(set(self.analogue_reference_ids), key=str)):
            raise ValueError("Analogue references must be unique and deterministic")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Reconstruction parameters must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class ReconstructionInputSnapshot:
    id: EntityId
    accepted_profile_id: EntityId
    profile_revision_id: EntityId
    profile_geometry_id: EntityId
    acceptance_revision_id: EntityId
    contour: ProfileContour2D
    axis_id: EntityId
    axis_revision_id: EntityId
    axis: Axis2D
    coordinate_frame_id: EntityId
    length_unit: LengthUnit
    method_id: str
    method_version: str
    radial_samples: int
    parameters: tuple[Parameter, ...]
    search_context_id: EntityId | None
    analogue_reference_ids: tuple[EntityId, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = RECONSTRUCTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RECONSTRUCTION_SCHEMA_VERSION:
            raise ValueError("Unsupported reconstruction-input schema version")
        if self.length_unit in {LengthUnit.PIXEL, LengthUnit.UNITLESS}:
            raise ValueError("Persistent reconstruction input requires physical units")
        if self.radial_samples < 3 or self.radial_samples > 4096:
            raise ValueError("Persistent reconstruction radial samples are invalid")
        if not isinstance(self.contour.geometry, CurveLoop2D) or self.contour.extent is not (
            ProfileExtent.COMPLETE_MATERIAL_SECTION
        ):
            raise ValueError("Persistent reconstruction input requires a complete material loop")
        if self.analogue_reference_ids != tuple(sorted(set(self.analogue_reference_ids), key=str)):
            raise ValueError("Persistent analogue references must be deterministic")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Persistent reconstruction parameters must be deterministic")
        required = {
            self.accepted_profile_id,
            self.profile_revision_id,
            self.profile_geometry_id,
            self.acceptance_revision_id,
            self.axis_revision_id,
            *self.analogue_reference_ids,
        }
        if self.search_context_id is not None:
            required.add(self.search_context_id)
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Reconstruction-input provenance is incomplete")
        _validate_time(self.created_at, "Reconstruction input")


class ReconstructionPreviewStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ReconstructionPreview:
    snapshot_key: str
    backend_id: str
    backend_version: str
    method_id: str
    method_version: str
    status: ReconstructionPreviewStatus
    geometry: MeshGeometry | None
    diagnostics: str | None
    generated_at: datetime

    def __post_init__(self) -> None:
        for label, value in (
            ("snapshot key", self.snapshot_key),
            ("backend id", self.backend_id),
            ("backend version", self.backend_version),
        ):
            if not value.strip():
                raise ValueError(f"Reconstruction preview {label} must not be empty")
        if (self.status is ReconstructionPreviewStatus.SUCCEEDED) != (self.geometry is not None):
            raise ValueError("Successful preview requires geometry; failed preview forbids it")
        if self.status is ReconstructionPreviewStatus.FAILED and not self.diagnostics:
            raise ValueError("Failed preview requires diagnostics")
        _validate_time(self.generated_at, "Reconstruction preview")


@dataclass(frozen=True, slots=True)
class GeneratedGeometryReference:
    id: EntityId
    input_snapshot_id: EntityId
    coordinate_frame_id: EntityId
    length_unit: LengthUnit
    storage_key: str
    content_sha256: str
    vertex_count: int
    triangle_count: int
    bounds: MeshBounds
    provenance: Provenance
    created_at: datetime
    schema_version: int = RECONSTRUCTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RECONSTRUCTION_SCHEMA_VERSION:
            raise ValueError("Unsupported generated-geometry schema version")
        if not self.storage_key.strip() or self.storage_key != self.storage_key.strip():
            raise ValueError("Generated geometry storage key must be non-empty and trimmed")
        if len(self.content_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in self.content_sha256
        ):
            raise ValueError("Generated geometry requires a lowercase SHA-256 digest")
        if self.vertex_count < 3 or self.triangle_count < 1:
            raise ValueError("Generated geometry counts must describe a triangle mesh")
        if self.input_snapshot_id not in self.provenance.parent_ids:
            raise ValueError("Generated geometry provenance must include input snapshot")
        _validate_time(self.created_at, "Generated geometry")


@dataclass(frozen=True, slots=True)
class ReconstructionMetric:
    name: str
    value: float
    unit: str

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.unit.strip() or not isfinite(self.value):
            raise ValueError("Reconstruction metric must be named, finite and have a unit")


class ReconstructionHypothesisStatus(StrEnum):
    CANDIDATE = "candidate"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class ReconstructionHypothesis:
    id: EntityId
    input_snapshot_id: EntityId
    method_id: str
    method_version: str
    generated_geometry_id: EntityId
    placement_ids: tuple[EntityId, ...]
    metrics: tuple[ReconstructionMetric, ...]
    uncertainty: Uncertainty
    status: ReconstructionHypothesisStatus
    provenance: Provenance
    created_at: datetime
    schema_version: int = RECONSTRUCTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RECONSTRUCTION_SCHEMA_VERSION:
            raise ValueError("Unsupported reconstruction-hypothesis schema version")
        if self.placement_ids != tuple(sorted(set(self.placement_ids), key=str)):
            raise ValueError("Reconstruction placements must be unique and deterministic")
        metric_names = tuple(item.name for item in self.metrics)
        if metric_names != tuple(sorted(set(metric_names))):
            raise ValueError("Reconstruction metrics must be unique and deterministic")
        required = {self.input_snapshot_id, self.generated_geometry_id, *self.placement_ids}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Reconstruction-hypothesis provenance is incomplete")
        _validate_time(self.created_at, "Reconstruction hypothesis")


@dataclass(frozen=True, slots=True)
class ConfirmedReconstruction:
    input_snapshot: ReconstructionInputSnapshot
    geometry_reference: GeneratedGeometryReference
    geometry: MeshGeometry
    hypothesis: ReconstructionHypothesis


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
