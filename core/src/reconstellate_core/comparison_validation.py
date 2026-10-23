"""Versioned, non-mutating visual-comparison and distance contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry2d import Point2D, Profile2D
from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import RigidTransform2D
from reconstellate_core.provenance import Provenance
from reconstellate_core.units import LengthUnit

COMPARISON_VALIDATION_SCHEMA_VERSION = 1


class ComparisonDimension(StrEnum):
    PROFILE_2D = "profile_2d"
    SAMPLED_SURFACE_3D = "sampled_surface_3d"


@dataclass(frozen=True, slots=True)
class ProfileComparisonRequest:
    id: EntityId
    target_profile_revision_id: EntityId
    reference_profile_revision_id: EntityId
    target_transform: RigidTransform2D
    reference_transform: RigidTransform2D
    length_unit: LengthUnit
    sample_count: int
    provenance: Provenance
    created_at: datetime
    schema_version: int = COMPARISON_VALIDATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfileComparisonRequest")
        if self.sample_count < 2:
            raise ValueError("Profile comparison requires at least two samples")
        required = {
            self.target_profile_revision_id,
            self.reference_profile_revision_id,
        }
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Profile comparison provenance is missing exact inputs")
        _validate_time(self.created_at, "Profile comparison request")


@dataclass(frozen=True, slots=True)
class SurfaceComparisonRequest:
    id: EntityId
    target_surface_revision_id: EntityId
    reference_surface_revision_id: EntityId
    target_transform: Transform3D
    reference_transform: Transform3D
    common_frame_id: EntityId
    length_unit: LengthUnit
    provenance: Provenance
    created_at: datetime
    schema_version: int = COMPARISON_VALIDATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "SurfaceComparisonRequest")
        if (
            self.target_transform.target_frame_id != self.common_frame_id
            or self.reference_transform.target_frame_id != self.common_frame_id
        ):
            raise ValueError("Surface comparison transforms must target the common frame")
        required = {
            self.target_surface_revision_id,
            self.reference_surface_revision_id,
        }
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Surface comparison provenance is missing exact inputs")
        _validate_time(self.created_at, "Surface comparison request")


@dataclass(frozen=True, slots=True)
class ResidualVector2D:
    target_position: float
    reference_position: float
    target_point: Point2D
    reference_point: Point2D
    signed_radial_residual: float
    distance: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.target_position <= 1.0:
            raise ValueError("Target residual position must be normalised")
        if not 0.0 <= self.reference_position <= 1.0:
            raise ValueError("Reference residual position must be normalised")
        if not isfinite(self.signed_radial_residual):
            raise ValueError("Signed radial residual must be finite")
        if not isfinite(self.distance) or self.distance < 0.0:
            raise ValueError("Residual distance must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class DistanceMetricSummary:
    metric_id: str
    metric_version: str
    sample_count: int
    mean: float
    root_mean_square: float
    maximum: float
    unit: LengthUnit
    scope_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        for value, label in (
            (self.metric_id, "Metric id"),
            (self.metric_version, "Metric version"),
        ):
            _validate_text(value, label)
        if self.sample_count < 1:
            raise ValueError("Distance metric requires samples")
        if any(
            not isfinite(value) or value < 0.0
            for value in (self.mean, self.root_mean_square, self.maximum)
        ):
            raise ValueError("Distance metric values must be finite and non-negative")
        if self.maximum < self.mean:
            raise ValueError("Maximum distance cannot be smaller than mean distance")
        if self.scope_ids != tuple(sorted(set(self.scope_ids), key=str)):
            raise ValueError("Distance metric scope must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class ProfileOverlayProjection:
    request: ProfileComparisonRequest
    target: Profile2D
    reference: Profile2D
    transformed_target_points: tuple[Point2D, ...]
    transformed_reference_points: tuple[Point2D, ...]
    residual_vectors: tuple[ResidualVector2D, ...]
    distance: DistanceMetricSummary
    uncertainty_lower: float | None = None
    uncertainty_upper: float | None = None

    def __post_init__(self) -> None:
        if self.target.id != self.request.target_profile_revision_id:
            raise ValueError("Profile overlay target does not match its request")
        if self.reference.id != self.request.reference_profile_revision_id:
            raise ValueError("Profile overlay reference does not match its request")
        if len(self.residual_vectors) != self.distance.sample_count:
            raise ValueError("Profile overlay residual count must match its metric")
        if (self.uncertainty_lower is None) != (self.uncertainty_upper is None):
            raise ValueError("Uncertainty display bounds must be supplied together")
        if self.uncertainty_lower is not None:
            if (
                not isfinite(self.uncertainty_lower)
                or not isfinite(self.uncertainty_upper)  # type: ignore[arg-type]
                or self.uncertainty_lower < 0.0
                or self.uncertainty_upper < self.uncertainty_lower  # type: ignore[operator]
            ):
                raise ValueError("Uncertainty display bounds are invalid")


@dataclass(frozen=True, slots=True)
class SurfaceOverlayProjection:
    request: SurfaceComparisonRequest
    transformed_target_points: tuple[Point3D, ...]
    transformed_reference_points: tuple[Point3D, ...]
    nearest_reference_points: tuple[Point3D, ...]
    distances: tuple[float, ...]
    distance: DistanceMetricSummary
    uncertainty_radius: float | None = None

    def __post_init__(self) -> None:
        count = len(self.transformed_target_points)
        if count < 1 or count != len(self.nearest_reference_points):
            raise ValueError("Surface overlay requires one nearest point per target sample")
        if count != len(self.distances) or count != self.distance.sample_count:
            raise ValueError("Surface overlay distance counts are inconsistent")
        if self.uncertainty_radius is not None and (
            not isfinite(self.uncertainty_radius) or self.uncertainty_radius < 0.0
        ):
            raise ValueError("Surface uncertainty radius must be non-negative")


def _validate_schema(version: int, label: str) -> None:
    if version != COMPARISON_VALIDATION_SCHEMA_VERSION:
        raise ValueError(f"Unsupported {label} schema version: {version}")


def _validate_text(value: str, label: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be non-empty and trimmed")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
