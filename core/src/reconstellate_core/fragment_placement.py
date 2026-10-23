"""Versioned global placement contracts for non-contacting fragments."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.geometry3d_ops import dot, is_unit
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance, Uncertainty
from reconstellate_core.units import LengthUnit

FRAGMENT_PLACEMENT_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class CommonReferenceFrame:
    id: EntityId
    revision_id: EntityId
    coordinate_frame_id: EntityId
    origin: Point3D
    vertical_axis: Point3D
    radial_axis: Point3D
    length_unit: LengthUnit
    provenance: Provenance
    created_at: datetime
    schema_version: int = FRAGMENT_PLACEMENT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != FRAGMENT_PLACEMENT_SCHEMA_VERSION:
            raise ValueError("Unsupported common-frame schema version")
        if self.id == self.revision_id:
            raise ValueError("Common-frame identity and revision must differ")
        if not is_unit(self.vertical_axis) or not is_unit(self.radial_axis):
            raise ValueError("Common-frame axes must be unit vectors")
        if abs(dot(self.vertical_axis, self.radial_axis)) > 1e-9:
            raise ValueError("Common-frame vertical and radial axes must be orthogonal")
        if self.length_unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError("Common reference frame requires physical units")
        if self.coordinate_frame_id not in self.provenance.parent_ids:
            raise ValueError("Common-frame provenance must include coordinate-frame evidence")
        _validate_time(self.created_at, "Common frame")


@dataclass(frozen=True, slots=True)
class PlacementInterval:
    minimum: float
    maximum: float
    unit: LengthUnit

    def __post_init__(self) -> None:
        if not isfinite(self.minimum) or not isfinite(self.maximum) or self.minimum > self.maximum:
            raise ValueError("Placement interval bounds must be finite and ordered")
        if self.unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError("Placement interval requires physical units")


class PlacementConstraintKind(StrEnum):
    COMMON_AXIS = "common_axis"
    HEIGHT_INTERVAL = "height_interval"
    RADIUS_INTERVAL = "radius_interval"
    NON_OVERLAP = "non_overlap"
    THICKNESS_CONTINUITY = "thickness_continuity"
    ROLE_COMPATIBILITY = "role_compatibility"
    CORRESPONDENCE = "correspondence"


class ConstraintStrength(StrEnum):
    SOFT = "soft"
    HARD = "hard"


@dataclass(frozen=True, slots=True)
class PlacementConstraint:
    id: EntityId
    kind: PlacementConstraintKind
    strength: ConstraintStrength
    weight: float
    minimum: float | None
    maximum: float | None
    role: str | None
    evidence_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        if not isfinite(self.weight) or self.weight < 0.0:
            raise ValueError("Placement constraint weight must be finite and non-negative")
        if (self.minimum is None) != (self.maximum is None):
            raise ValueError("Placement constraint bounds must be both present or absent")
        if self.minimum is not None and (
            not isfinite(self.minimum)
            or not isfinite(self.maximum)  # type: ignore[arg-type]
            or self.minimum > self.maximum  # type: ignore[operator]
        ):
            raise ValueError("Placement constraint bounds must be finite and ordered")
        if self.role is not None and (not self.role.strip() or self.role != self.role.strip()):
            raise ValueError("Placement role must be non-empty and trimmed")
        if self.evidence_ids != tuple(sorted(set(self.evidence_ids), key=str)):
            raise ValueError("Placement constraint evidence must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class PlacementPolicySnapshot:
    id: EntityId
    constraints: tuple[PlacementConstraint, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = FRAGMENT_PLACEMENT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != FRAGMENT_PLACEMENT_SCHEMA_VERSION:
            raise ValueError("Unsupported placement-policy schema version")
        ids = tuple(item.id for item in self.constraints)
        if not self.constraints or ids != tuple(sorted(set(ids), key=str)):
            raise ValueError("Placement policy constraints must be non-empty and deterministic")
        required = set(ids)
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Placement policy provenance must include constraints")
        _validate_time(self.created_at, "Placement policy")


class PlacementMethod(StrEnum):
    MANUAL = "manual"
    CORRESPONDENCE = "correspondence"
    CONSTRAINT_BACKEND = "constraint_backend"
    PROFILE_MATCH = "profile_match"


class PlacementStatus(StrEnum):
    CANDIDATE = "candidate"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class PlacementOriginPolicy(StrEnum):
    KEEP_ORIENTATION_ORIGIN = "keep_orientation_origin"
    ALIGN_SELECTED_ANCHOR = "align_selected_anchor"
    PROFILE_DERIVED = "profile_derived"


@dataclass(frozen=True, slots=True)
class PlacementResidual:
    name: str
    value: float
    tolerance: float
    satisfied: bool

    def __post_init__(self) -> None:
        if not self.name.strip() or self.name != self.name.strip():
            raise ValueError("Placement residual name must be non-empty and trimmed")
        if any(not isfinite(value) or value < 0.0 for value in (self.value, self.tolerance)):
            raise ValueError("Placement residual values must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class FragmentPlacement:
    id: EntityId
    revision_id: EntityId
    revision: int
    supersedes_revision_id: EntityId | None
    subject_entity_id: EntityId
    subject_revision_id: EntityId
    orientation_revision_id: EntityId
    common_frame_id: EntityId
    common_frame_revision_id: EntityId
    common_coordinate_frame_id: EntityId
    transform: Transform3D
    method: PlacementMethod
    origin_policy: PlacementOriginPolicy
    policy_snapshot_id: EntityId
    height_interval: PlacementInterval | None
    radius_interval: PlacementInterval | None
    profile_match_hypothesis_id: EntityId | None
    profile_revision_id: EntityId | None
    residuals: tuple[PlacementResidual, ...]
    confidence: float
    uncertainty: Uncertainty
    status: PlacementStatus
    provenance: Provenance
    created_at: datetime
    schema_version: int = FRAGMENT_PLACEMENT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != FRAGMENT_PLACEMENT_SCHEMA_VERSION:
            raise ValueError("Unsupported fragment-placement schema version")
        if self.id == self.revision_id or self.subject_entity_id == self.subject_revision_id:
            raise ValueError("Placement entity and revision identities must differ")
        if self.revision < 1 or (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Placement revision chain is inconsistent")
        if self.transform.target_frame_id != self.common_coordinate_frame_id:
            raise ValueError("Placement transform must target the common frame")
        if (self.profile_match_hypothesis_id is None) != (self.profile_revision_id is None):
            raise ValueError("Profile-derived placement requires hypothesis and profile revision")
        if (
            self.method is PlacementMethod.PROFILE_MATCH
            and self.profile_match_hypothesis_id is None
        ):
            raise ValueError("Profile-match placement requires frozen profile evidence")
        if not isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Placement confidence must be within [0, 1]")
        names = tuple(item.name for item in self.residuals)
        if names != tuple(sorted(set(names))):
            raise ValueError("Placement residuals must be unique and deterministic")
        required = {
            self.subject_revision_id,
            self.orientation_revision_id,
            self.common_frame_revision_id,
            self.transform.id,
            self.policy_snapshot_id,
        }
        if self.profile_match_hypothesis_id is not None:
            assert self.profile_revision_id is not None
            required.update((self.profile_match_hypothesis_id, self.profile_revision_id))
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Fragment-placement provenance is incomplete")
        _validate_time(self.created_at, "Fragment placement")


@dataclass(frozen=True, slots=True)
class PlacementProposal:
    transform: Transform3D
    residuals: tuple[PlacementResidual, ...]
    confidence: float
    uncertainty: Uncertainty
    backend_id: str
    backend_version: str

    def __post_init__(self) -> None:
        if not self.backend_id.strip() or not self.backend_version.strip():
            raise ValueError("Placement proposal requires backend identity")
        if not isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Placement proposal confidence must be within [0, 1]")


@dataclass(frozen=True, slots=True)
class PlacementRank:
    placement_id: EntityId
    rank: int
    score: float
    reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.rank < 1 or not isfinite(self.score) or not 0.0 <= self.score <= 1.0:
            raise ValueError("Placement rank and score are invalid")
        if self.reasons != tuple(sorted(set(self.reasons))):
            raise ValueError("Placement rank reasons must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class PlacementSetEvaluation:
    id: EntityId
    common_frame_revision_id: EntityId
    ranks: tuple[PlacementRank, ...]
    provenance: Provenance
    created_at: datetime

    def __post_init__(self) -> None:
        ranks = tuple(item.rank for item in self.ranks)
        if not self.ranks or ranks != tuple(range(1, len(self.ranks) + 1)):
            raise ValueError("Placement-set ranks must be non-empty and contiguous")
        if self.common_frame_revision_id not in self.provenance.parent_ids:
            raise ValueError("Placement-set provenance must include common frame")
        _validate_time(self.created_at, "Placement-set evaluation")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
