"""Authoritative synthetic-fracture fixtures that retain their intact source."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.benchmarking import NeighbourPair
from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.ground_truth import GroundTruthAssembly
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance
from reconstellate_core.units import LengthUnit

SYNTHETIC_FRACTURE_SCHEMA_VERSION = 1


class FracturePartitionMode(StrEnum):
    ANGULAR_SECTORS = "angular_sectors"
    HEIGHT_BANDS = "height_bands"


@dataclass(frozen=True, slots=True)
class SyntheticIntactSurface:
    id: EntityId
    coordinate_frame_id: EntityId
    length_unit: LengthUnit
    outer_points: tuple[Point3D, ...]
    inner_points: tuple[Point3D, ...]
    sample_keys: tuple[tuple[int, int], ...]
    angular_support_closed: bool
    provenance: Provenance
    created_at: datetime
    schema_version: int = SYNTHETIC_FRACTURE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "SyntheticIntactSurface")
        count = len(self.outer_points)
        if count < 2 or count != len(self.inner_points) or count != len(self.sample_keys):
            raise ValueError("Intact surface requires paired points and sample keys")
        if self.sample_keys != tuple(sorted(set(self.sample_keys))):
            raise ValueError("Intact surface sample keys must be unique and deterministic")
        if not set(self.provenance.parent_ids):
            raise ValueError("Intact surface provenance requires its source definition")
        _validate_time(self.created_at, "Synthetic intact surface")


@dataclass(frozen=True, slots=True)
class SyntheticFractureDefinition:
    id: EntityId
    intact_surface_id: EntityId
    partition_mode: FracturePartitionMode
    fragment_count: int
    pose_seed: int
    maximum_translation: float
    maximum_rotation_radians: float
    provenance: Provenance
    created_at: datetime
    schema_version: int = SYNTHETIC_FRACTURE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "SyntheticFractureDefinition")
        if self.fragment_count < 2:
            raise ValueError("Synthetic fracture requires at least two fragments")
        for value in (self.maximum_translation, self.maximum_rotation_radians):
            if not isfinite(value) or value < 0.0:
                raise ValueError("Synthetic fracture pose limits must be non-negative")
        if self.intact_surface_id not in self.provenance.parent_ids:
            raise ValueError("Fracture definition provenance must include intact source")
        _validate_time(self.created_at, "Synthetic fracture definition")


@dataclass(frozen=True, slots=True)
class SyntheticFragment:
    id: EntityId
    local_frame_id: EntityId
    source_sample_indices: tuple[int, ...]
    local_outer_points: tuple[Point3D, ...]
    local_inner_points: tuple[Point3D, ...]
    authoritative_transform: Transform3D

    def __post_init__(self) -> None:
        if not self.source_sample_indices:
            raise ValueError("Synthetic fragment cannot be empty")
        if self.source_sample_indices != tuple(sorted(set(self.source_sample_indices))):
            raise ValueError("Fragment source indices must be unique and deterministic")
        if len(self.source_sample_indices) != len(self.local_outer_points) or len(
            self.source_sample_indices
        ) != len(self.local_inner_points):
            raise ValueError("Fragment local points must preserve paired source samples")
        if self.authoritative_transform.source_frame_id != self.local_frame_id:
            raise ValueError("Fragment transform must originate in its local frame")


@dataclass(frozen=True, slots=True)
class SyntheticFractureFixture:
    definition: SyntheticFractureDefinition
    intact_surface: SyntheticIntactSurface
    fragments: tuple[SyntheticFragment, ...]
    neighbours: tuple[NeighbourPair, ...]
    ground_truth: GroundTruthAssembly
    schema_version: int = SYNTHETIC_FRACTURE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "SyntheticFractureFixture")
        if self.definition.intact_surface_id != self.intact_surface.id:
            raise ValueError("Fracture fixture definition references another intact surface")
        if len(self.fragments) != self.definition.fragment_count:
            raise ValueError("Fracture fixture count does not match its definition")
        fragment_ids = tuple(item.id for item in self.fragments)
        if fragment_ids != tuple(sorted(set(fragment_ids), key=str)):
            raise ValueError("Synthetic fragments must be unique and deterministic")
        indices = tuple(
            index for fragment in self.fragments for index in fragment.source_sample_indices
        )
        if tuple(sorted(indices)) != tuple(range(len(self.intact_surface.sample_keys))):
            raise ValueError("Synthetic fragments must partition every intact sample exactly once")
        if any(
            item.authoritative_transform.target_frame_id != self.intact_surface.coordinate_frame_id
            for item in self.fragments
        ):
            raise ValueError("Every authoritative transform must target the intact frame")
        ground_truth_by_id = {
            item.fragment_id: item.transform for item in self.ground_truth.fragments
        }
        if ground_truth_by_id != {item.id: item.authoritative_transform for item in self.fragments}:
            raise ValueError("Ground truth must preserve every authoritative fragment transform")
        if self.ground_truth.target_frame_id != self.intact_surface.coordinate_frame_id:
            raise ValueError("Ground truth must use the intact coordinate frame")
        if self.ground_truth.length_unit is not self.intact_surface.length_unit:
            raise ValueError("Ground truth and intact surface units must agree")
        neighbour_keys = tuple(
            (item.first_fragment_id, item.second_fragment_id) for item in self.neighbours
        )
        if neighbour_keys != tuple(
            sorted(set(neighbour_keys), key=lambda item: (str(item[0]), str(item[1])))
        ):
            raise ValueError("Synthetic neighbours must be unique and deterministic")
        if any(value not in set(fragment_ids) for pair in neighbour_keys for value in pair):
            raise ValueError("Synthetic neighbour graph references an unavailable fragment")


def _validate_schema(version: int, label: str) -> None:
    if version != SYNTHETIC_FRACTURE_SCHEMA_VERSION:
        raise ValueError(f"Unsupported {label} schema version: {version}")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
