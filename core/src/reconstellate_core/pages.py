"""Versioned, renderer-independent raster page identity contracts."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter
from reconstellate_core.sources import SourceFingerprint

RASTER_PAGE_REFERENCE_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class AffineTransform2D:
    """Finite, invertible affine transform from raster pixels to page coordinates."""

    xx: float
    xy: float
    yx: float
    yy: float
    tx: float
    ty: float

    def __post_init__(self) -> None:
        values = (self.xx, self.xy, self.yx, self.yy, self.tx, self.ty)
        if not all(isfinite(value) for value in values):
            raise ValueError("Affine transform values must be finite")
        if self.xx * self.yy - self.xy * self.yx == 0.0:
            raise ValueError("Affine transform must be invertible")

    @classmethod
    def identity(cls) -> AffineTransform2D:
        return cls(1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


@dataclass(frozen=True, slots=True)
class RasterisationSnapshot:
    """Authoritative renderer inputs used to create a document page raster."""

    renderer_id: str
    renderer_version: str
    resolution_x_dpi: float
    resolution_y_dpi: float
    raster_to_page: AffineTransform2D
    parameters: tuple[Parameter, ...] = ()

    def __post_init__(self) -> None:
        if not self.renderer_id or self.renderer_id.isspace():
            raise ValueError("Raster renderer id must not be empty")
        if not self.renderer_version or self.renderer_version.isspace():
            raise ValueError("Raster renderer version must not be empty")
        if not all(isfinite(value) and value > 0.0 for value in self.resolution_dpi):
            raise ValueError("Raster resolution must be finite and positive")
        parameter_names = tuple(parameter.name for parameter in self.parameters)
        if parameter_names != tuple(sorted(parameter_names)):
            raise ValueError("Rasterisation parameters must be in canonical name order")

    @property
    def resolution_dpi(self) -> tuple[float, float]:
        return (self.resolution_x_dpi, self.resolution_y_dpi)


@dataclass(frozen=True, slots=True)
class RasterPageReference:
    """Immutable identity for a selected source page or still-image raster."""

    id: EntityId
    source_id: EntityId
    source_fingerprint: SourceFingerprint
    page_index: int
    pixel_width: int
    pixel_height: int
    rasterisation: RasterisationSnapshot | None = None
    schema_version: int = RASTER_PAGE_REFERENCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RASTER_PAGE_REFERENCE_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported RasterPageReference schema version: {self.schema_version}"
            )
        if self.page_index < 0:
            raise ValueError("Raster page index must be non-negative")
        if self.pixel_width <= 0 or self.pixel_height <= 0:
            raise ValueError("Raster page dimensions must be positive")
