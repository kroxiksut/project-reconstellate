"""Tool-independent ROI and calibration contracts for raster digitisation."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import hypot, isfinite

from reconstellate_core.geometry2d import Axis2D, Point2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance, Uncertainty
from reconstellate_core.units import LengthUnit

RASTER_REGION_REVISION_SCHEMA_VERSION = 1
CALIBRATION_REVISION_SCHEMA_VERSION = 1
RASTER_PROFILE_AXIS_EVIDENCE_SCHEMA_VERSION = 1
PIXEL_COORDINATE_CONVENTION = "continuous_image_plane_v1"


@dataclass(frozen=True, slots=True)
class PixelPoint:
    """Continuous image-plane point: origin top-left, X right, Y down.

    Integer pixel ``(i, j)`` spans the half-open cell ``[i, i + 1) × [j, j + 1)``;
    its centre is ``(i + 0.5, j + 0.5)``. Fractional coordinates are authoritative.
    """

    x: float
    y: float

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (self.x, self.y)):
            raise ValueError("Pixel coordinates must be finite")


class RasterRegionRole(StrEnum):
    """Minimal, domain-neutral semantics for a selected raster region."""

    PROFILE = "profile"
    SCALE = "scale"


class ProfileSectionSide(StrEnum):
    """The material side selected relative to a directed profile axis."""

    LEFT = "left"
    RIGHT = "right"


@dataclass(frozen=True, slots=True)
class RasterRegion:
    id: EntityId
    source_id: EntityId
    page_index: int
    top_left: PixelPoint
    bottom_right: PixelPoint

    def __post_init__(self) -> None:
        if self.page_index < 0:
            raise ValueError("Raster page index must be non-negative")
        if self.top_left.x >= self.bottom_right.x or self.top_left.y >= self.bottom_right.y:
            raise ValueError("Raster region must have positive width and height")


@dataclass(frozen=True, slots=True)
class RasterRegionRevision:
    """Immutable revision of a logical profile or scale region on one raster page."""

    region_id: EntityId
    revision_id: EntityId
    page_id: EntityId
    role: RasterRegionRole
    top_left: PixelPoint
    bottom_right: PixelPoint
    revision: int
    label: str | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = RASTER_REGION_REVISION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RASTER_REGION_REVISION_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported RasterRegionRevision schema version: {self.schema_version}"
            )
        if self.region_id == self.revision_id:
            raise ValueError("Raster region and revision ids must be distinct")
        if self.revision < 1:
            raise ValueError("Raster region revision must be positive")
        if self.revision == 1 and self.supersedes_revision_id is not None:
            raise ValueError("Initial raster region revision must not supersede another revision")
        if self.revision > 1 and self.supersedes_revision_id is None:
            raise ValueError("Later raster region revisions must identify their predecessor")
        if self.supersedes_revision_id == self.revision_id:
            raise ValueError("Raster region revision must not supersede itself")
        if self.top_left.x >= self.bottom_right.x or self.top_left.y >= self.bottom_right.y:
            raise ValueError("Raster region must have positive width and height")
        if self.label is not None:
            if not self.label or self.label != self.label.strip():
                raise ValueError("Raster region label must be non-empty and trimmed")
            if len(self.label) > 160:
                raise ValueError("Raster region label must not exceed 160 characters")


@dataclass(frozen=True, slots=True)
class Calibration:
    id: EntityId
    source_id: EntityId
    scale_region_id: EntityId
    pixel_start: PixelPoint
    pixel_end: PixelPoint
    real_length: float
    unit: LengthUnit
    uncertainty: Uncertainty | None = None

    def __post_init__(self) -> None:
        if not isfinite(self.real_length) or self.real_length <= 0.0:
            raise ValueError("Calibration real length must be finite and positive")
        if self.unit in {LengthUnit.PIXEL, LengthUnit.UNITLESS}:
            raise ValueError("Calibration requires a physical length unit")
        if self.pixel_length <= 0.0:
            raise ValueError("Calibration pixel segment must have non-zero length")

    @property
    def pixel_length(self) -> float:
        return hypot(self.pixel_end.x - self.pixel_start.x, self.pixel_end.y - self.pixel_start.y)

    @property
    def units_per_pixel(self) -> float:
        return self.real_length / self.pixel_length


@dataclass(frozen=True, slots=True)
class CalibrationRevision:
    """Immutable physical calibration derived from one exact scale-region revision."""

    calibration_id: EntityId
    revision_id: EntityId
    page_id: EntityId
    scale_region_id: EntityId
    scale_region_revision_id: EntityId
    pixel_start: PixelPoint
    pixel_end: PixelPoint
    real_length: float
    unit: LengthUnit
    revision: int
    real_length_uncertainty: float | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = CALIBRATION_REVISION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != CALIBRATION_REVISION_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported CalibrationRevision schema version: {self.schema_version}"
            )
        if self.calibration_id == self.revision_id:
            raise ValueError("Calibration and revision ids must be distinct")
        if self.scale_region_id == self.scale_region_revision_id:
            raise ValueError("Scale region and revision ids must be distinct")
        if self.revision < 1:
            raise ValueError("Calibration revision must be positive")
        if self.revision == 1 and self.supersedes_revision_id is not None:
            raise ValueError("Initial calibration revision must not supersede another revision")
        if self.revision > 1 and self.supersedes_revision_id is None:
            raise ValueError("Later calibration revisions must identify their predecessor")
        if self.supersedes_revision_id == self.revision_id:
            raise ValueError("Calibration revision must not supersede itself")
        if not isfinite(self.real_length) or self.real_length <= 0.0:
            raise ValueError("Calibration real length must be finite and positive")
        if self.unit in {LengthUnit.PIXEL, LengthUnit.UNITLESS}:
            raise ValueError("Calibration requires a physical length unit")
        if self.pixel_length <= 0.0:
            raise ValueError("Calibration pixel segment must have non-zero length")
        if self.real_length_uncertainty is not None:
            if not isfinite(self.real_length_uncertainty) or self.real_length_uncertainty < 0.0:
                raise ValueError(
                    "Calibration real-length uncertainty must be finite and non-negative"
                )

    @property
    def pixel_length(self) -> float:
        return hypot(self.pixel_end.x - self.pixel_start.x, self.pixel_end.y - self.pixel_start.y)

    @property
    def units_per_pixel(self) -> float:
        return self.real_length / self.pixel_length


@dataclass(frozen=True, slots=True)
class RasterProfileAxisEvidence:
    """Immutable user-confirmed profile-axis observation in raster pixel coordinates."""

    axis_id: EntityId
    revision_id: EntityId
    page_id: EntityId
    profile_region_id: EntityId
    profile_region_revision_id: EntityId
    pixel_start: PixelPoint
    pixel_end: PixelPoint
    section_side: ProfileSectionSide
    revision: int
    provenance: Provenance
    position_uncertainty_pixels: float | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = RASTER_PROFILE_AXIS_EVIDENCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RASTER_PROFILE_AXIS_EVIDENCE_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported RasterProfileAxisEvidence schema version: {self.schema_version}"
            )
        if self.axis_id == self.revision_id:
            raise ValueError("Raster profile axis and revision ids must be distinct")
        if self.profile_region_id == self.profile_region_revision_id:
            raise ValueError("Profile region and revision ids must be distinct")
        if not isinstance(self.section_side, ProfileSectionSide):
            raise ValueError("Raster profile section_side must be a ProfileSectionSide")
        if self.revision < 1:
            raise ValueError("Raster profile axis revision must be positive")
        if self.revision == 1 and self.supersedes_revision_id is not None:
            raise ValueError(
                "Initial raster profile axis revision must not supersede another revision"
            )
        if self.revision > 1 and self.supersedes_revision_id is None:
            raise ValueError("Later raster profile axis revisions must identify their predecessor")
        if self.supersedes_revision_id == self.revision_id:
            raise ValueError("Raster profile axis revision must not supersede itself")
        if self.pixel_length <= 0.0:
            raise ValueError("Raster profile axis pixel segment must have non-zero length")
        if self.position_uncertainty_pixels is not None:
            if (
                not isfinite(self.position_uncertainty_pixels)
                or self.position_uncertainty_pixels < 0.0
            ):
                raise ValueError(
                    "Raster profile axis position uncertainty must be finite and non-negative"
                )

    @property
    def pixel_length(self) -> float:
        return hypot(self.pixel_end.x - self.pixel_start.x, self.pixel_end.y - self.pixel_start.y)

    @property
    def image_axis(self) -> Axis2D:
        """Directed generic axis derived from the authoritative pixel endpoints."""

        return Axis2D(
            start=Point2D(self.pixel_start.x, self.pixel_start.y),
            end=Point2D(self.pixel_end.x, self.pixel_end.y),
        )
