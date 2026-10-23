"""Distinct profile entities built around immutable `Profile2D` geometry."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance
from reconstellate_core.units import LengthUnit

PROFILE_ENTITY_SCHEMA_VERSION = 1


class ProfileSegmentRole(StrEnum):
    OBSERVED = "observed"
    INFERRED = "inferred"


@dataclass(frozen=True, slots=True)
class ObservedProfile:
    id: EntityId
    profile: Profile2D
    source_id: EntityId
    provenance: Provenance
    schema_version: int = PROFILE_ENTITY_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class ApproximatedProfile:
    id: EntityId
    profile: Profile2D
    observed_profile_id: EntityId
    residual_rms: float
    provenance: Provenance
    schema_version: int = PROFILE_ENTITY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not isfinite(self.residual_rms) or self.residual_rms < 0.0:
            raise ValueError("Profile residual RMS must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class ProfileSegment:
    geometry: Curve2D
    role: ProfileSegmentRole


@dataclass(frozen=True, slots=True)
class ProfileHypothesis:
    id: EntityId
    segments: tuple[ProfileSegment, ...]
    unit: LengthUnit
    coordinate_frame_id: EntityId
    provenance: Provenance
    schema_version: int = PROFILE_ENTITY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.segments:
            raise ValueError("ProfileHypothesis requires at least one segment")


@dataclass(frozen=True, slots=True)
class ProfilePlacement2D:
    profile_id: EntityId
    translation: Point2D
    rotation_radians: float

    def __post_init__(self) -> None:
        if not isfinite(self.rotation_radians):
            raise ValueError("Profile placement rotation must be finite")


@dataclass(frozen=True, slots=True)
class CombinedProfileHypothesis:
    id: EntityId
    placements: tuple[ProfilePlacement2D, ...]
    combined_profile: ProfileHypothesis
    provenance: Provenance
    schema_version: int = PROFILE_ENTITY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if len(self.placements) < 2:
            raise ValueError("CombinedProfileHypothesis requires at least two placements")


@dataclass(frozen=True, slots=True)
class ReferenceProfile:
    id: EntityId
    profile: Profile2D
    provenance: Provenance
    publication_source_id: EntityId | None = None
    schema_version: int = PROFILE_ENTITY_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class ProfileSeries:
    id: EntityId
    profile_ids: tuple[EntityId, ...]
    generator_method_id: str
    provenance: Provenance
    schema_version: int = PROFILE_ENTITY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.profile_ids:
            raise ValueError("ProfileSeries requires at least one profile")
        if not self.generator_method_id or self.generator_method_id.isspace():
            raise ValueError("ProfileSeries generator method must not be empty")
