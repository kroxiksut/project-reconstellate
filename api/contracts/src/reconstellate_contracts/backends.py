"""Stable contracts for replaceable computational backend adapters."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Protocol

from reconstellate_core.digitisation import CandidateScore
from reconstellate_core.frames import CoordinateTransform2D
from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import MeshFormat, MeshGeometry, MeshObject
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.raster import PixelPoint, ProfileSectionSide
from reconstellate_core.sources import SourceFingerprint
from reconstellate_core.units import LengthUnit

RASTER_BACKEND_CONTRACT_VERSION = 2
REGISTRATION_BACKEND_CONTRACT_VERSION = 1


@dataclass(frozen=True, slots=True)
class BackendIdentity:
    id: str
    version: str

    def __post_init__(self) -> None:
        if not self.id or self.id.isspace():
            raise ValueError("Backend id must not be empty")
        if not self.version or self.version.isspace():
            raise ValueError("Backend version must not be empty")


@dataclass(frozen=True, slots=True)
class RasterImageInput:
    """Transient decoded page raster; never a persisted project entity."""

    pixel_width: int
    pixel_height: int
    media_type: str
    image_bytes: bytes

    def __post_init__(self) -> None:
        if self.pixel_width <= 0 or self.pixel_height <= 0:
            raise ValueError("Raster input dimensions must be positive")
        if not self.media_type.startswith("image/") or not self.image_bytes:
            raise ValueError("Raster input requires non-empty image bytes")


@dataclass(frozen=True, slots=True)
class RasterRequest:
    evidence_id: EntityId
    page_id: EntityId
    profile_region_revision_id: EntityId
    axis_revision_id: EntityId
    raster_frame_id: EntityId
    profile_frame_id: EntityId
    coordinate_transform: CoordinateTransform2D
    profile_unit: LengthUnit
    raster: RasterImageInput
    region_top_left: PixelPoint
    region_bottom_right: PixelPoint
    axis_start: PixelPoint
    axis_end: PixelPoint
    section_side: ProfileSectionSide
    parameters: tuple[Parameter, ...] = ()
    contract_version: int = RASTER_BACKEND_CONTRACT_VERSION

    def __post_init__(self) -> None:
        if self.contract_version != RASTER_BACKEND_CONTRACT_VERSION:
            raise ValueError(f"Unsupported raster backend contract: {self.contract_version}")
        if self.raster_frame_id == self.profile_frame_id:
            raise ValueError("Raster request requires distinct raster and profile frames")
        if (
            self.coordinate_transform.source_frame_id != self.raster_frame_id
            or self.coordinate_transform.target_frame_id != self.profile_frame_id
        ):
            raise ValueError("Raster request transform does not connect its declared frames")
        if self.profile_unit is LengthUnit.UNITLESS:
            raise ValueError("Raster request profile unit must be physical or pixel")
        if not (
            0.0 <= self.region_top_left.x < self.region_bottom_right.x <= self.raster.pixel_width
            and 0.0
            <= self.region_top_left.y
            < self.region_bottom_right.y
            <= self.raster.pixel_height
        ):
            raise ValueError("Raster request ROI must remain within its page raster")
        for point in (self.axis_start, self.axis_end):
            if not (
                self.region_top_left.x <= point.x <= self.region_bottom_right.x
                and self.region_top_left.y <= point.y <= self.region_bottom_right.y
            ):
                raise ValueError("Raster request axis must remain within its profile ROI")
        if self.axis_start == self.axis_end:
            raise ValueError("Raster request axis must have non-zero length")
        if not isinstance(self.section_side, ProfileSectionSide):
            raise ValueError("Raster request requires an explicit profile section side")
        names = tuple(parameter.name for parameter in self.parameters)
        if len(names) != len(set(names)):
            raise ValueError("Raster request parameter names must be unique")
        if names != tuple(sorted(names)):
            raise ValueError("Raster request parameters must use canonical name order")


@dataclass(frozen=True, slots=True)
class RasterCandidateProposal:
    profile: Profile2D
    rank: int
    provenance: Provenance
    raw_score: CandidateScore | None = None

    def __post_init__(self) -> None:
        if self.rank < 1:
            raise ValueError("Raster candidate proposal rank must be positive")
        if self.provenance.implementation_version is None:
            raise ValueError("Raster candidate proposal requires an implementation version")


@dataclass(frozen=True, slots=True)
class RasterResult:
    evidence_id: EntityId
    run_provenance: Provenance
    candidates: tuple[RasterCandidateProposal, ...]
    contract_version: int = RASTER_BACKEND_CONTRACT_VERSION

    def __post_init__(self) -> None:
        if self.contract_version != RASTER_BACKEND_CONTRACT_VERSION:
            raise ValueError(f"Unsupported raster backend contract: {self.contract_version}")
        if self.run_provenance.implementation_version is None:
            raise ValueError("Raster result requires an implementation version")
        if self.evidence_id not in self.run_provenance.parent_ids:
            raise ValueError("Raster result provenance must include its evidence")
        ranks = tuple(candidate.rank for candidate in self.candidates)
        if ranks != tuple(range(1, len(self.candidates) + 1)):
            raise ValueError("Raster result ranks must be contiguous and ordered")
        if any(
            self.evidence_id not in candidate.provenance.parent_ids
            for candidate in self.candidates
        ):
            raise ValueError("Raster candidate proposal provenance must include its evidence")


class RasterBackend(Protocol):
    identity: BackendIdentity

    def digitise(self, request: RasterRequest) -> RasterResult: ...


@dataclass(frozen=True, slots=True)
class MeshLoadRequest:
    source_id: EntityId
    source_path: str
    source_fingerprint: SourceFingerprint
    mesh_format: MeshFormat
    declared_unit: LengthUnit | None
    parameters: tuple[Parameter, ...] = ()

    def __post_init__(self) -> None:
        if not self.source_path.strip() or self.source_path != self.source_path.strip():
            raise ValueError("Mesh load source path must be non-empty and trimmed")
        if self.declared_unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError("Mesh load declared unit must be physical or unresolved")
        names = tuple(parameter.name for parameter in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Mesh load parameters must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class MeshLoadResult:
    mesh_object: MeshObject
    geometry: MeshGeometry
    provenance: Provenance

    def __post_init__(self) -> None:
        if self.mesh_object.source_id not in self.provenance.parent_ids:
            raise ValueError("Mesh load provenance must include its source")


class MeshIOBackend(Protocol):
    identity: BackendIdentity

    def load(self, request: MeshLoadRequest) -> MeshLoadResult: ...


@dataclass(frozen=True, slots=True)
class SectionExtractionRequest:
    source_object_id: EntityId
    plane_origin: Point3D
    plane_normal: Point3D
    parameters: tuple[Parameter, ...] = ()


@dataclass(frozen=True, slots=True)
class SectionExtractionResult:
    profile: Profile2D
    provenance: Provenance


class SectionExtractionBackend(Protocol):
    identity: BackendIdentity

    def extract(self, request: SectionExtractionRequest) -> SectionExtractionResult: ...


@dataclass(frozen=True, slots=True)
class SurfaceSegmentationRequest:
    mesh_reference_id: EntityId
    parameters: tuple[Parameter, ...] = ()


@dataclass(frozen=True, slots=True)
class SurfaceSegmentationResult:
    surface_region_ids: tuple[EntityId, ...]
    provenance: Provenance


class SurfaceSegmentationBackend(Protocol):
    identity: BackendIdentity

    def segment(self, request: SurfaceSegmentationRequest) -> SurfaceSegmentationResult: ...


@dataclass(frozen=True, slots=True)
class RegistrationRequest:
    moving_object_id: EntityId
    fixed_object_id: EntityId
    moving_frame_id: EntityId
    fixed_frame_id: EntityId
    initial_transform: Transform3D | None = None
    parameters: tuple[Parameter, ...] = ()
    contract_version: int = REGISTRATION_BACKEND_CONTRACT_VERSION

    def __post_init__(self) -> None:
        if self.contract_version != REGISTRATION_BACKEND_CONTRACT_VERSION:
            raise ValueError(
                f"Unsupported registration backend contract: {self.contract_version}"
            )
        if self.moving_object_id == self.fixed_object_id:
            raise ValueError("Registration requires distinct moving and fixed objects")
        if self.moving_frame_id == self.fixed_frame_id:
            raise ValueError("Registration requires distinct moving and fixed frames")
        if self.initial_transform is not None and (
            self.initial_transform.source_frame_id != self.moving_frame_id
            or self.initial_transform.target_frame_id != self.fixed_frame_id
        ):
            raise ValueError("Registration initial transform must connect declared frames")
        names = tuple(parameter.name for parameter in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Registration parameters must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class RegistrationCandidate:
    transform: Transform3D
    residual: float
    confidence: float
    provenance: Provenance

    def __post_init__(self) -> None:
        if not isfinite(self.residual) or self.residual < 0.0:
            raise ValueError("Registration residual must be finite and non-negative")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Registration confidence must be between 0 and 1")


class RegistrationBackend(Protocol):
    identity: BackendIdentity

    def register(self, request: RegistrationRequest) -> tuple[RegistrationCandidate, ...]: ...


@dataclass(frozen=True, slots=True)
class FragmentMatchingRequest:
    first_fragment_id: EntityId
    second_fragment_id: EntityId
    parameters: tuple[Parameter, ...] = ()


@dataclass(frozen=True, slots=True)
class FragmentJoinCandidate:
    first_region_id: EntityId
    second_region_id: EntityId
    transform: Transform3D
    score: float
    provenance: Provenance

    def __post_init__(self) -> None:
        if not isfinite(self.score) or not 0.0 <= self.score <= 1.0:
            raise ValueError("Fragment join score must be finite and between 0 and 1")


class FragmentMatchingBackend(Protocol):
    identity: BackendIdentity

    def match(self, request: FragmentMatchingRequest) -> tuple[FragmentJoinCandidate, ...]: ...


@dataclass(frozen=True, slots=True)
class ProfileMatchingRequest:
    query_profile_ids: tuple[EntityId, ...]
    candidate_reference_ids: tuple[EntityId, ...]
    parameters: tuple[Parameter, ...] = ()


@dataclass(frozen=True, slots=True)
class ProfileMatchCandidate:
    reference_profile_id: EntityId
    score: float
    residual: float
    provenance: Provenance


class ProfileMatchingBackend(Protocol):
    identity: BackendIdentity

    def match(self, request: ProfileMatchingRequest) -> tuple[ProfileMatchCandidate, ...]: ...


@dataclass(frozen=True, slots=True)
class ReconstructionRequest:
    profile_ids: tuple[EntityId, ...]
    fragment_ids: tuple[EntityId, ...] = ()
    parameters: tuple[Parameter, ...] = ()


@dataclass(frozen=True, slots=True)
class ReconstructionResult:
    generated_geometry_reference_id: EntityId
    provenance: Provenance


class ReconstructionBackend(Protocol):
    identity: BackendIdentity

    def reconstruct(self, request: ReconstructionRequest) -> tuple[ReconstructionResult, ...]: ...


@dataclass(frozen=True, slots=True)
class EvaluationRequest:
    prediction_id: EntityId
    ground_truth_id: EntityId
    metric_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EvaluationMetricResult:
    metric_id: str
    metric_version: str
    value: float
    unit: str


class EvaluationBackend(Protocol):
    identity: BackendIdentity

    def evaluate(self, request: EvaluationRequest) -> tuple[EvaluationMetricResult, ...]: ...


@dataclass(frozen=True, slots=True)
class IllustrationRequest:
    source_entity_ids: tuple[EntityId, ...]
    style_id: str
    parameters: tuple[Parameter, ...] = ()


@dataclass(frozen=True, slots=True)
class IllustrationResult:
    generated_asset_reference_id: EntityId
    provenance: Provenance


class IllustrationBackend(Protocol):
    identity: BackendIdentity

    def render(self, request: IllustrationRequest) -> IllustrationResult: ...
