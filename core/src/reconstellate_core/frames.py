"""Versioned, UI-independent two-dimensional coordinate-frame contracts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry2d import Point2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance
from reconstellate_core.units import LengthUnit

COORDINATE_FRAME2D_SCHEMA_VERSION = 1
COORDINATE_TRANSFORM2D_SCHEMA_VERSION = 1


class AxisOrientation2D(StrEnum):
    """Declared vertical convention of coordinates expressed in a frame."""

    CARTESIAN_Y_UP = "cartesian_y_up"
    IMAGE_Y_DOWN = "image_y_down"


class CoordinateHandedness2D(StrEnum):
    """Declared handedness of a frame's ordered X/Y basis."""

    RIGHT_HANDED = "right_handed"
    LEFT_HANDED = "left_handed"


@dataclass(frozen=True, slots=True)
class CoordinateFrame2D:
    """Named 2D coordinate space; mappings between frames are separate entities."""

    id: EntityId
    unit: LengthUnit
    axis_orientation: AxisOrientation2D
    handedness: CoordinateHandedness2D
    parent_frame_id: EntityId | None = None
    schema_version: int = COORDINATE_FRAME2D_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != COORDINATE_FRAME2D_SCHEMA_VERSION:
            raise ValueError(f"Unsupported CoordinateFrame2D schema version: {self.schema_version}")
        if self.unit is LengthUnit.UNITLESS:
            raise ValueError("CoordinateFrame2D requires a declared length unit")
        if self.parent_frame_id == self.id:
            raise ValueError("CoordinateFrame2D must not name itself as parent")


@dataclass(frozen=True, slots=True)
class CoordinateTransform2D:
    """Immutable affine mapping from a source frame to a target frame."""

    id: EntityId
    source_frame_id: EntityId
    target_frame_id: EntityId
    xx: float
    xy: float
    yx: float
    yy: float
    tx: float
    ty: float
    provenance: Provenance
    schema_version: int = COORDINATE_TRANSFORM2D_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != COORDINATE_TRANSFORM2D_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported CoordinateTransform2D schema version: {self.schema_version}"
            )
        if self.source_frame_id == self.target_frame_id:
            raise ValueError("CoordinateTransform2D source and target frames must differ")
        if not all(isfinite(value) for value in self.values):
            raise ValueError("CoordinateTransform2D values must be finite")
        if self.determinant == 0.0:
            raise ValueError("CoordinateTransform2D must be invertible")

    @property
    def values(self) -> tuple[float, float, float, float, float, float]:
        return (self.xx, self.xy, self.yx, self.yy, self.tx, self.ty)

    @property
    def determinant(self) -> float:
        return self.xx * self.yy - self.xy * self.yx

    @property
    def origin_in_target(self) -> Point2D:
        return Point2D(self.tx, self.ty)

    @property
    def source_x_basis_in_target(self) -> tuple[float, float]:
        return (self.xx, self.yx)

    @property
    def source_y_basis_in_target(self) -> tuple[float, float]:
        return (self.xy, self.yy)

    @property
    def reverses_orientation(self) -> bool:
        return self.determinant < 0.0

    def apply(self, point: Point2D) -> Point2D:
        return Point2D(
            x=self.xx * point.x + self.xy * point.y + self.tx,
            y=self.yx * point.x + self.yy * point.y + self.ty,
        )

    def apply_inverse(self, point: Point2D) -> Point2D:
        """Map one target-frame point back into the source frame."""

        target_x = point.x - self.tx
        target_y = point.y - self.ty
        determinant = self.determinant
        return Point2D(
            x=(self.yy * target_x - self.xy * target_y) / determinant,
            y=(-self.yx * target_x + self.xx * target_y) / determinant,
        )
