"""Versioned two-dimensional geometry contracts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite

from reconstellate_core.identifiers import EntityId
from reconstellate_core.units import LengthUnit

PROFILE2D_SCHEMA_VERSION = 1
AXIS2D_SCHEMA_VERSION = 1
PROFILE_CONTOUR2D_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class Point2D:
    x: float
    y: float

    def __post_init__(self) -> None:
        if not isfinite(self.x) or not isfinite(self.y):
            raise ValueError("Point2D coordinates must be finite")


@dataclass(frozen=True, slots=True)
class Axis2D:
    """A directed non-zero line segment in a two-dimensional coordinate system."""

    start: Point2D
    end: Point2D
    schema_version: int = AXIS2D_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != AXIS2D_SCHEMA_VERSION:
            raise ValueError(f"Unsupported Axis2D schema version: {self.schema_version}")
        if self.start == self.end:
            raise ValueError("Axis2D must have non-zero length")


@dataclass(frozen=True, slots=True)
class Curve2D:
    points: tuple[Point2D, ...]
    closed: bool = False

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise ValueError("Curve2D requires at least two points")


@dataclass(frozen=True, slots=True)
class CurveChain2D:
    """An explicitly open sequence of non-degenerate 2D segments."""

    points: tuple[Point2D, ...]

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise ValueError("CurveChain2D requires at least two points")
        if self.points[0] == self.points[-1]:
            raise ValueError("CurveChain2D must not close its first and last points")
        if any(start == end for start, end in zip(self.points, self.points[1:])):
            raise ValueError("CurveChain2D must not contain zero-length segments")


@dataclass(frozen=True, slots=True)
class CurveLoop2D:
    """A closed material contour without a duplicated terminal point."""

    points: tuple[Point2D, ...]

    def __post_init__(self) -> None:
        if len(self.points) < 3:
            raise ValueError("CurveLoop2D requires at least three points")
        if self.points[0] == self.points[-1]:
            raise ValueError("CurveLoop2D must not duplicate its closing point")
        closed_points = (*self.points[1:], self.points[0])
        if any(start == end for start, end in zip(self.points, closed_points, strict=True)):
            raise ValueError("CurveLoop2D must not contain zero-length segments")


class CurveTopology(StrEnum):
    OPEN_CHAIN = "open_chain"
    CLOSED_LOOP = "closed_loop"


class ProfileExtent(StrEnum):
    COMPLETE_MATERIAL_SECTION = "complete_material_section"
    PARTIAL = "partial"
    UNSPECIFIED_LEGACY = "unspecified_legacy"


@dataclass(frozen=True, slots=True)
class ProfileContour2D:
    """Versioned topology and extent metadata for a profile contour."""

    geometry: CurveChain2D | CurveLoop2D
    extent: ProfileExtent
    schema_version: int = PROFILE_CONTOUR2D_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_CONTOUR2D_SCHEMA_VERSION:
            raise ValueError(f"Unsupported ProfileContour2D schema version: {self.schema_version}")
        if self.extent is ProfileExtent.COMPLETE_MATERIAL_SECTION and not isinstance(
            self.geometry, CurveLoop2D
        ):
            raise ValueError("A complete material section requires a closed loop")

    @property
    def topology(self) -> CurveTopology:
        if isinstance(self.geometry, CurveChain2D):
            return CurveTopology.OPEN_CHAIN
        return CurveTopology.CLOSED_LOOP

    @classmethod
    def from_legacy_curve(cls, curve: Curve2D) -> ProfileContour2D:
        """Map v1 closure only to topology; never infer material completeness."""

        if curve.closed:
            points = curve.points[:-1] if curve.points[0] == curve.points[-1] else curve.points
            return cls(
                geometry=CurveLoop2D(points),
                extent=ProfileExtent.UNSPECIFIED_LEGACY,
            )
        return cls(
            geometry=CurveChain2D(curve.points),
            extent=ProfileExtent.UNSPECIFIED_LEGACY,
        )


@dataclass(frozen=True, slots=True)
class Profile2D:
    """Authoritative geometry payload shared by all profile entity variants."""

    id: EntityId
    geometry: Curve2D
    unit: LengthUnit
    coordinate_frame_id: EntityId
    schema_version: int = PROFILE2D_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE2D_SCHEMA_VERSION:
            raise ValueError(f"Unsupported Profile2D schema version: {self.schema_version}")
