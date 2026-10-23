"""Uncertainty-bearing contracts for non-destructive profile approximation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry2d import CurveChain2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.units import LengthUnit

PROFILE_APPROXIMATION_SCHEMA_VERSION = 1


class ApproximationMethod(StrEnum):
    MOVING_AVERAGE = "moving_average"
    CATMULL_ROM = "catmull_rom"


class ApproximationVariantKind(StrEnum):
    THICKNESS_GRADIENT_PRESERVING = "thickness_gradient_preserving"
    INDEPENDENTLY_SMOOTHED = "independently_smoothed"


class ProfileBoundaryRole(StrEnum):
    OUTER = "outer"
    INNER = "inner"


@dataclass(frozen=True, slots=True)
class BoundaryObservation:
    role: ProfileBoundaryRole
    curve: CurveChain2D


@dataclass(frozen=True, slots=True)
class ApproximationTolerance:
    maximum_residual: float
    alternative_count: int = 3

    def __post_init__(self) -> None:
        if not isfinite(self.maximum_residual) or self.maximum_residual <= 0.0:
            raise ValueError("Approximation tolerance must be finite and positive")
        if self.alternative_count < 1:
            raise ValueError("Approximation alternative count must be positive")


@dataclass(frozen=True, slots=True)
class ProfileApproximationRequest:
    id: EntityId
    observed_profile_id: EntityId
    observed_revision_id: EntityId
    coordinate_frame_id: EntityId
    unit: LengthUnit
    outer: BoundaryObservation
    inner: BoundaryObservation
    method: ApproximationMethod
    tolerance: ApproximationTolerance
    parameters: tuple[Parameter, ...]
    extrapolation_distance: float
    provenance: Provenance
    created_at: datetime
    schema_version: int = PROFILE_APPROXIMATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_APPROXIMATION_SCHEMA_VERSION:
            raise ValueError("Unsupported profile-approximation schema version")
        if self.observed_profile_id == self.observed_revision_id:
            raise ValueError("Observed profile identity and revision must differ")
        if self.unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError("Profile approximation requires physical units")
        if self.outer.role is not ProfileBoundaryRole.OUTER:
            raise ValueError("Outer observation has the wrong boundary role")
        if self.inner.role is not ProfileBoundaryRole.INNER:
            raise ValueError("Inner observation has the wrong boundary role")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Approximation parameters must be unique and deterministic")
        if not isfinite(self.extrapolation_distance) or self.extrapolation_distance < 0.0:
            raise ValueError("Extrapolation distance must be finite and non-negative")
        if self.observed_revision_id not in self.provenance.parent_ids:
            raise ValueError("Approximation request must cite the observed revision")
        _validate_time(self.created_at, "Approximation request")


@dataclass(frozen=True, slots=True)
class BoundaryResidual:
    role: ProfileBoundaryRole
    sample_count: int
    root_mean_square: float
    mean_absolute: float
    maximum: float

    def __post_init__(self) -> None:
        if self.sample_count < 2:
            raise ValueError("Boundary residual requires at least two samples")
        values = (self.root_mean_square, self.mean_absolute, self.maximum)
        if any(not isfinite(value) or value < 0.0 for value in values):
            raise ValueError("Boundary residual values must be finite and non-negative")
        if self.maximum < self.mean_absolute:
            raise ValueError("Maximum residual cannot be below mean absolute residual")


@dataclass(frozen=True, slots=True)
class ApproximationThicknessSample:
    position: float
    observed: float
    approximated: float
    uncertainty: float
    unit: LengthUnit

    def __post_init__(self) -> None:
        values = (self.position, self.observed, self.approximated, self.uncertainty)
        if any(not isfinite(value) for value in values):
            raise ValueError("Thickness sample values must be finite")
        if not 0.0 <= self.position <= 1.0:
            raise ValueError("Thickness sample position must be normalised")
        if self.observed <= 0.0 or self.approximated <= 0.0 or self.uncertainty < 0.0:
            raise ValueError("Thickness and uncertainty values are invalid")
        if self.unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError("Thickness sample requires physical units")


@dataclass(frozen=True, slots=True)
class ExtrapolatedSegment:
    role: ProfileBoundaryRole
    at_start: bool
    geometry: CurveChain2D
    uncertainty: Uncertainty


@dataclass(frozen=True, slots=True)
class ProfileApproximationAlternative:
    id: EntityId
    request_id: EntityId
    ordinal: int
    variant_kind: ApproximationVariantKind
    outer: CurveChain2D
    inner: CurveChain2D
    residuals: tuple[BoundaryResidual, ...]
    thickness_samples: tuple[ApproximationThicknessSample, ...]
    extrapolated_segments: tuple[ExtrapolatedSegment, ...]
    uncertainty: Uncertainty
    parameters: tuple[Parameter, ...]
    provenance: Provenance

    def __post_init__(self) -> None:
        if self.ordinal < 1:
            raise ValueError("Approximation alternative ordinal must be positive")
        roles = tuple(item.role for item in self.residuals)
        if roles != (ProfileBoundaryRole.OUTER, ProfileBoundaryRole.INNER):
            raise ValueError("Alternative requires deterministic outer and inner residuals")
        positions = tuple(item.position for item in self.thickness_samples)
        if not positions or positions != tuple(sorted(set(positions))):
            raise ValueError("Thickness positions must be non-empty, unique and ordered")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Alternative parameters must be unique and deterministic")
        if self.request_id not in self.provenance.parent_ids:
            raise ValueError("Alternative provenance must include the request")


@dataclass(frozen=True, slots=True)
class ProfileApproximationResult:
    id: EntityId
    request_id: EntityId
    alternatives: tuple[ProfileApproximationAlternative, ...]
    method_id: str
    implementation_id: str
    implementation_version: str
    provenance: Provenance
    created_at: datetime
    schema_version: int = PROFILE_APPROXIMATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_APPROXIMATION_SCHEMA_VERSION:
            raise ValueError("Unsupported profile-approximation result schema version")
        if not self.method_id.strip() or not self.implementation_id.strip():
            raise ValueError("Approximation result requires method and implementation identity")
        if not self.implementation_version.strip():
            raise ValueError("Approximation result requires implementation version")
        ordinals = tuple(item.ordinal for item in self.alternatives)
        if not ordinals or ordinals != tuple(range(1, len(ordinals) + 1)):
            raise ValueError("Approximation alternatives must be non-empty and contiguous")
        if any(item.request_id != self.request_id for item in self.alternatives):
            raise ValueError("Approximation alternatives reference another request")
        if self.request_id not in self.provenance.parent_ids:
            raise ValueError("Approximation result provenance must include the request")
        _validate_time(self.created_at, "Approximation result")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
