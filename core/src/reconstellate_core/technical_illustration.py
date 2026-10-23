"""Generic vector contracts for derived technical illustrations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite

from reconstellate_core.geometry2d import Point2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.units import LengthUnit

TECHNICAL_ILLUSTRATION_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class IllustrationStyle:
    id: EntityId
    name: str
    provider_id: str
    provider_version: str
    contour_stroke_width: float
    section_fill: str
    hatch_stroke_width: float
    hatch_spacing: float
    dimension_stroke_width: float
    dimension_offset: float
    font_family: str
    font_size: float
    extension_parameters: tuple[Parameter, ...] = ()
    schema_version: int = TECHNICAL_ILLUSTRATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != TECHNICAL_ILLUSTRATION_SCHEMA_VERSION:
            raise ValueError("Unsupported illustration-style schema version")
        for label, value in (
            ("name", self.name),
            ("provider id", self.provider_id),
            ("provider version", self.provider_version),
            ("section fill", self.section_fill),
            ("font family", self.font_family),
        ):
            if not value.strip() or value != value.strip():
                raise ValueError(f"Illustration style {label} must be non-empty and trimmed")
        numeric = (
            self.contour_stroke_width,
            self.hatch_stroke_width,
            self.hatch_spacing,
            self.dimension_stroke_width,
            self.dimension_offset,
            self.font_size,
        )
        if any(not isfinite(value) or value <= 0.0 for value in numeric):
            raise ValueError("Illustration style dimensions must be finite and positive")
        names = tuple(item.name for item in self.extension_parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Style extension parameters must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class DrawingScale:
    paper_units: float
    model_units: float

    def __post_init__(self) -> None:
        if any(
            not isfinite(value) or value <= 0.0 for value in (self.paper_units, self.model_units)
        ):
            raise ValueError("Drawing scale values must be finite and positive")

    @property
    def label(self) -> str:
        return f"{self.paper_units:g}:{self.model_units:g}"


@dataclass(frozen=True, slots=True)
class IllustrationSheet:
    name: str
    width: float
    height: float
    margin: float
    unit: LengthUnit

    def __post_init__(self) -> None:
        if not self.name.strip() or self.name != self.name.strip():
            raise ValueError("Illustration sheet name must be non-empty and trimmed")
        if self.unit in {LengthUnit.PIXEL, LengthUnit.UNITLESS}:
            raise ValueError("Illustration sheet requires physical units")
        if any(not isfinite(value) or value <= 0.0 for value in (self.width, self.height)):
            raise ValueError("Illustration sheet dimensions must be finite and positive")
        if not isfinite(self.margin) or self.margin < 0.0:
            raise ValueError("Illustration sheet margin must be finite and non-negative")
        if self.margin * 2.0 >= min(self.width, self.height):
            raise ValueError("Illustration sheet margin leaves no drawing area")


@dataclass(frozen=True, slots=True)
class LineSegment2D:
    start: Point2D
    end: Point2D

    def __post_init__(self) -> None:
        if self.start == self.end:
            raise ValueError("Illustration line segment must be non-zero")


@dataclass(frozen=True, slots=True)
class SectionPrimitive:
    id: EntityId
    ordinal: int
    boundary: tuple[Point2D, ...]
    fill: str

    def __post_init__(self) -> None:
        _validate_ordinal(self.ordinal)
        if len(self.boundary) < 3:
            raise ValueError("Section primitive requires a polygon")
        if not self.fill.strip():
            raise ValueError("Section primitive requires a fill")


@dataclass(frozen=True, slots=True)
class ContourPrimitive:
    id: EntityId
    ordinal: int
    points: tuple[Point2D, ...]
    closed: bool
    stroke_width: float

    def __post_init__(self) -> None:
        _validate_ordinal(self.ordinal)
        if len(self.points) < 2:
            raise ValueError("Contour primitive requires at least two points")
        _validate_positive(self.stroke_width, "Contour stroke width")


@dataclass(frozen=True, slots=True)
class HatchingPrimitive:
    id: EntityId
    ordinal: int
    segments: tuple[LineSegment2D, ...]
    stroke_width: float

    def __post_init__(self) -> None:
        _validate_ordinal(self.ordinal)
        if not self.segments:
            raise ValueError("Hatching primitive requires line segments")
        _validate_positive(self.stroke_width, "Hatching stroke width")


@dataclass(frozen=True, slots=True)
class DimensionPrimitive:
    id: EntityId
    ordinal: int
    line: LineSegment2D
    label: str
    stroke_width: float

    def __post_init__(self) -> None:
        _validate_ordinal(self.ordinal)
        if not self.label.strip() or self.label != self.label.strip():
            raise ValueError("Dimension label must be non-empty and trimmed")
        _validate_positive(self.stroke_width, "Dimension stroke width")


@dataclass(frozen=True, slots=True)
class LabelPrimitive:
    id: EntityId
    ordinal: int
    position: Point2D
    text: str
    font_family: str
    font_size: float

    def __post_init__(self) -> None:
        _validate_ordinal(self.ordinal)
        if not self.text.strip() or not self.font_family.strip():
            raise ValueError("Illustration label requires text and font family")
        _validate_positive(self.font_size, "Label font size")


IllustrationPrimitive = (
    SectionPrimitive | ContourPrimitive | HatchingPrimitive | DimensionPrimitive | LabelPrimitive
)


@dataclass(frozen=True, slots=True)
class TechnicalIllustrationScene:
    id: EntityId
    source_entity_id: EntityId
    source_revision_id: EntityId
    coordinate_frame_id: EntityId
    style_id: EntityId
    scale: DrawingScale
    sheet: IllustrationSheet
    primitives: tuple[IllustrationPrimitive, ...]
    export_parameters: tuple[Parameter, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = TECHNICAL_ILLUSTRATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != TECHNICAL_ILLUSTRATION_SCHEMA_VERSION:
            raise ValueError("Unsupported illustration-scene schema version")
        ordinals = tuple(item.ordinal for item in self.primitives)
        if not self.primitives or ordinals != tuple(range(1, len(self.primitives) + 1)):
            raise ValueError("Illustration primitive ordinals must be contiguous")
        ids = tuple(item.id for item in self.primitives)
        if len(ids) != len(set(ids)):
            raise ValueError("Illustration primitive ids must be unique")
        names = tuple(item.name for item in self.export_parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Illustration export parameters must be deterministic")
        required = {self.source_revision_id, self.style_id}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Illustration provenance must include source revision and style")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("Illustration timestamp must be timezone-aware")


def _validate_ordinal(value: int) -> None:
    if value < 1:
        raise ValueError("Illustration primitive ordinal must be positive")


def _validate_positive(value: float, label: str) -> None:
    if not isfinite(value) or value <= 0.0:
        raise ValueError(f"{label} must be finite and positive")
