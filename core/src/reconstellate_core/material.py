"""Generic material-boundary and derived thickness contracts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry2d import CurveChain2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance
from reconstellate_core.units import LengthUnit

MATERIAL_BOUNDARY_REVISION_SCHEMA_VERSION = 1
THICKNESS_MEASUREMENT_SCHEMA_VERSION = 1
THICKNESS_SERIES_SCHEMA_VERSION = 1


class MaterialBoundaryRole(StrEnum):
    EXTERIOR = "exterior"
    INTERIOR = "interior"


class BoundarySupportStatus(StrEnum):
    OBSERVED = "observed"
    MISSING = "missing"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class BoundarySupportInterval:
    start_coordinate: float
    end_coordinate: float
    unit: LengthUnit
    status: BoundarySupportStatus

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (self.start_coordinate, self.end_coordinate)):
            raise ValueError("Boundary interval coordinates must be finite")
        if self.start_coordinate < 0.0 or self.start_coordinate >= self.end_coordinate:
            raise ValueError(
                "Boundary interval must have positive extent from a non-negative start"
            )
        if self.unit is LengthUnit.UNITLESS:
            raise ValueError("Boundary interval requires a length unit")


@dataclass(frozen=True, slots=True)
class MaterialBoundaryRevision:
    boundary_id: EntityId
    revision_id: EntityId
    profile_id: EntityId
    role: MaterialBoundaryRole
    curve: CurveChain2D | None
    support_intervals: tuple[BoundarySupportInterval, ...]
    revision: int
    provenance: Provenance
    supersedes_revision_id: EntityId | None = None
    schema_version: int = MATERIAL_BOUNDARY_REVISION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MATERIAL_BOUNDARY_REVISION_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported MaterialBoundaryRevision schema version: {self.schema_version}"
            )
        if self.boundary_id == self.revision_id:
            raise ValueError("Material boundary and revision ids must be distinct")
        if self.revision < 1:
            raise ValueError("Material boundary revision must be positive")
        if self.revision == 1 and self.supersedes_revision_id is not None:
            raise ValueError("Initial material boundary revision must not have a predecessor")
        if self.revision > 1 and self.supersedes_revision_id is None:
            raise ValueError("Later material boundary revisions require a predecessor")
        if not self.support_intervals:
            raise ValueError("Material boundary requires support intervals")
        if (
            any(
                interval.status is BoundarySupportStatus.OBSERVED
                for interval in self.support_intervals
            )
            and self.curve is None
        ):
            raise ValueError("Observed material boundary support requires curve geometry")


@dataclass(frozen=True, slots=True)
class ThicknessMeasurement:
    id: EntityId
    profile_id: EntityId
    sampling_coordinate: float
    sampling_unit: LengthUnit
    value: float
    unit: LengthUnit
    exterior_boundary_revision_id: EntityId
    interior_boundary_revision_id: EntityId
    provenance: Provenance
    value_uncertainty: float | None = None
    schema_version: int = THICKNESS_MEASUREMENT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != THICKNESS_MEASUREMENT_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported ThicknessMeasurement schema version: {self.schema_version}"
            )
        if not isfinite(self.sampling_coordinate) or self.sampling_coordinate < 0.0:
            raise ValueError("Thickness sampling coordinate must be finite and non-negative")
        if self.sampling_unit is LengthUnit.UNITLESS or self.unit is LengthUnit.UNITLESS:
            raise ValueError("Thickness measurement requires length units")
        if not isfinite(self.value) or self.value <= 0.0:
            raise ValueError("Thickness value must be finite and positive")
        if self.exterior_boundary_revision_id == self.interior_boundary_revision_id:
            raise ValueError("Thickness measurement requires two distinct boundary revisions")
        if self.value_uncertainty is not None and (
            not isfinite(self.value_uncertainty) or self.value_uncertainty < 0.0
        ):
            raise ValueError("Thickness uncertainty must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class ThicknessSeries:
    id: EntityId
    profile_id: EntityId
    measurements: tuple[ThicknessMeasurement, ...]
    provenance: Provenance
    schema_version: int = THICKNESS_SERIES_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != THICKNESS_SERIES_SCHEMA_VERSION:
            raise ValueError(f"Unsupported ThicknessSeries schema version: {self.schema_version}")
        if len(self.measurements) < 2:
            raise ValueError("Thickness series requires at least two measurements")
        if len({item.id for item in self.measurements}) != len(self.measurements):
            raise ValueError("Thickness series measurement ids must be unique")
        if any(item.profile_id != self.profile_id for item in self.measurements):
            raise ValueError("Thickness series measurements must belong to one profile")
        coordinates = tuple(item.sampling_coordinate for item in self.measurements)
        if coordinates != tuple(sorted(coordinates)) or len(set(coordinates)) != len(coordinates):
            raise ValueError("Thickness series sampling coordinates must be unique and ordered")
        units = {(item.sampling_unit, item.unit) for item in self.measurements}
        if len(units) != 1:
            raise ValueError("Thickness series measurements must use consistent units")
        boundary_pairs = {
            (item.exterior_boundary_revision_id, item.interior_boundary_revision_id)
            for item in self.measurements
        }
        if len(boundary_pairs) != 1:
            raise ValueError("Thickness series has conflicting boundary correspondences")
