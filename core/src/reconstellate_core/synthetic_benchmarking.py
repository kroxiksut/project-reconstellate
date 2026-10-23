"""Authoritative synthetic surface fixtures and profile benchmark measurements."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isclose, isfinite, pi, sqrt

from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import ProfileHeightDirection, ProfileInterval
from reconstellate_core.provenance import Provenance
from reconstellate_core.units import LengthUnit

SYNTHETIC_BENCHMARK_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class UnitVector3D:
    x: float
    y: float
    z: float

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (self.x, self.y, self.z)):
            raise ValueError("Unit vector components must be finite")
        if not isclose(
            sqrt(self.x * self.x + self.y * self.y + self.z * self.z),
            1.0,
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            raise ValueError("Unit vector must be normalised")


@dataclass(frozen=True, slots=True)
class AxisLine3D:
    origin: Point3D
    direction: UnitVector3D


@dataclass(frozen=True, slots=True)
class Plane3D:
    origin: Point3D
    normal: UnitVector3D


@dataclass(frozen=True, slots=True)
class RadialProfileSample:
    height: float
    outer_radius: float
    inner_radius: float

    def __post_init__(self) -> None:
        if not all(
            isfinite(value) for value in (self.height, self.outer_radius, self.inner_radius)
        ):
            raise ValueError("Radial profile samples must be finite")
        if self.inner_radius <= 0.0 or self.outer_radius <= self.inner_radius:
            raise ValueError("Radial profile requires positive inner and larger outer radius")

    @property
    def thickness(self) -> float:
        return self.outer_radius - self.inner_radius


@dataclass(frozen=True, slots=True)
class AngularRange:
    start_radians: float
    end_radians: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.start_radians < self.end_radians <= 2.0 * pi:
            raise ValueError("Angular hole range must satisfy 0 <= start < end <= 2π")


@dataclass(frozen=True, slots=True)
class SyntheticHoleMask:
    missing_height_indices: tuple[int, ...] = ()
    missing_angular_ranges: tuple[AngularRange, ...] = ()

    def __post_init__(self) -> None:
        if self.missing_height_indices != tuple(sorted(set(self.missing_height_indices))):
            raise ValueError("Missing height indices must be unique and deterministic")
        if any(index < 0 for index in self.missing_height_indices):
            raise ValueError("Missing height indices cannot be negative")
        ranges = tuple(
            (item.start_radians, item.end_radians) for item in self.missing_angular_ranges
        )
        if ranges != tuple(sorted(set(ranges))):
            raise ValueError("Angular hole ranges must be unique and deterministic")


class ControlledSurfaceScenario(StrEnum):
    SHORT_ARC = "short_arc"
    WEAK_CURVATURE = "weak_curvature"
    FLAT_BASE = "flat_base"
    RING_BASE = "ring_base"
    THICKENED_RIM = "thickened_rim"
    NON_MONOTONIC_THICKNESS = "non_monotonic_thickness"


@dataclass(frozen=True, slots=True)
class SyntheticSurfaceDefinition:
    id: EntityId
    source_template_id: EntityId
    scenario: ControlledSurfaceScenario
    axis: AxisLine3D
    base_plane: Plane3D
    profile_samples: tuple[RadialProfileSample, ...]
    angular_start_radians: float
    angular_span_radians: float
    angular_sample_count: int
    radial_noise_amplitude: float
    noise_seed: int
    holes: SyntheticHoleMask
    length_unit: LengthUnit
    ambiguity_expected: bool
    provenance: Provenance
    created_at: datetime
    schema_version: int = SYNTHETIC_BENCHMARK_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SYNTHETIC_BENCHMARK_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported SyntheticSurfaceDefinition schema version: {self.schema_version}"
            )
        if len(self.profile_samples) < 3:
            raise ValueError("Synthetic surface requires at least three profile samples")
        heights = tuple(item.height for item in self.profile_samples)
        if heights != tuple(sorted(set(heights))):
            raise ValueError("Synthetic profile heights must be unique and ascending")
        if not 0.0 <= self.angular_start_radians < 2.0 * pi:
            raise ValueError("Angular start must be in [0, 2π)")
        if not 0.0 < self.angular_span_radians <= 2.0 * pi:
            raise ValueError("Angular span must be in (0, 2π]")
        if self.angular_start_radians + self.angular_span_radians > 2.0 * pi:
            raise ValueError("Synthetic angular interval must not wrap in schema v1")
        if self.angular_sample_count < 3:
            raise ValueError("Synthetic surface requires at least three angular samples")
        if not isfinite(self.radial_noise_amplitude) or self.radial_noise_amplitude < 0.0:
            raise ValueError("Radial noise amplitude must be finite and non-negative")
        if any(index >= len(self.profile_samples) for index in self.holes.missing_height_indices):
            raise ValueError("Hole mask references an unavailable height sample")
        alignment = abs(
            self.axis.direction.x * self.base_plane.normal.x
            + self.axis.direction.y * self.base_plane.normal.y
            + self.axis.direction.z * self.base_plane.normal.z
        )
        if not isclose(alignment, 1.0, abs_tol=1e-9):
            raise ValueError("Synthetic base plane must be perpendicular to the axis")
        if self.source_template_id not in self.provenance.parent_ids:
            raise ValueError("Synthetic definition provenance must include its source template")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("Synthetic definition timestamp must be timezone-aware")


@dataclass(frozen=True, slots=True)
class SyntheticSurfaceFixture:
    definition: SyntheticSurfaceDefinition
    outer_points: tuple[Point3D, ...]
    inner_points: tuple[Point3D, ...]
    retained_sample_keys: tuple[tuple[int, int], ...]

    def __post_init__(self) -> None:
        if not self.outer_points or len(self.outer_points) != len(self.inner_points):
            raise ValueError("Synthetic fixture requires paired outer/inner samples")
        if len(self.outer_points) != len(self.retained_sample_keys):
            raise ValueError("Synthetic fixture sample keys must identify every point pair")
        if self.retained_sample_keys != tuple(sorted(set(self.retained_sample_keys))):
            raise ValueError("Synthetic fixture sample keys must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class AxisErrorMetrics:
    angular_error_radians: float
    offset_error: float
    unit: LengthUnit


@dataclass(frozen=True, slots=True)
class BasePlaneErrorMetrics:
    angular_error_radians: float
    offset_error: float
    unit: LengthUnit


@dataclass(frozen=True, slots=True)
class ProfileErrorMetrics:
    section_curve_root_mean_square: float
    outer_root_mean_square: float
    inner_root_mean_square: float
    thickness_root_mean_square: float
    sample_count: int
    unit: LengthUnit


@dataclass(frozen=True, slots=True)
class ProfilePlacementPrediction:
    rank: int
    reference_interval: ProfileInterval
    height_direction: ProfileHeightDirection

    def __post_init__(self) -> None:
        if self.rank < 1:
            raise ValueError("Placement prediction rank must be positive")


@dataclass(frozen=True, slots=True)
class ProfilePlacementMetrics:
    evaluated_top_n: int
    correct_interval_in_top_n: bool
    correct_direction_in_top_n: bool
    joint_recall_at_n: float
    best_interval_iou: float

    def __post_init__(self) -> None:
        if self.evaluated_top_n < 1:
            raise ValueError("Placement metric top-N must be positive")
        if not 0.0 <= self.joint_recall_at_n <= 1.0:
            raise ValueError("Placement recall must be between zero and one")
        if not 0.0 <= self.best_interval_iou <= 1.0:
            raise ValueError("Placement interval IoU must be between zero and one")
