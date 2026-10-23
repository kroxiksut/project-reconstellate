"""Immutable contracts for combining and fitting several partial profiles."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.combined_profile_workflow import CombinedReviewStatus
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import (
    ProfileInterval,
    ResidualChannel,
    RigidTransform2D,
    SurfaceFitMetrics,
)
from reconstellate_core.profile_lifecycle import EvidenceKind
from reconstellate_core.provenance import Provenance, Uncertainty
from reconstellate_core.units import LengthUnit

COMBINED_PROFILE_MATCHING_SCHEMA_VERSION = 1


class MaterialSectionPolicy(StrEnum):
    CLOSED_FRAGMENT_LOOP = "closed_fragment_loop"
    RIM_SECTION_OPEN_MOUTH = "rim_section_open_mouth"


class PlacementRole(StrEnum):
    BASAL = "basal"
    LOWER_WALL = "lower_wall"
    MIDDLE_WALL = "middle_wall"
    UPPER_WALL = "upper_wall"
    RIM = "rim"
    UNDETERMINED = "undetermined"


class PlacementValidationState(StrEnum):
    VALID = "valid"
    UNIT_CONFLICT = "unit_conflict"
    AXIS_CONFLICT = "axis_conflict"
    SCALE_CONFLICT = "scale_conflict"
    TOPOLOGY_CONFLICT = "topology_conflict"


@dataclass(frozen=True, slots=True)
class CombinedProfileInput:
    profile_id: EntityId
    profile_revision_id: EntityId
    evidence_id: EntityId
    evidence_kind: EvidenceKind
    coordinate_frame_id: EntityId
    axis_revision_id: EntityId | None
    calibration_revision_id: EntityId | None
    unit: LengthUnit
    material_section_policy: MaterialSectionPolicy
    provenance: Provenance
    axis_to_rim_cap: bool = False

    def __post_init__(self) -> None:
        if self.profile_id != self.profile_revision_id:
            raise ValueError("Baseline combined input requires an immutable profile revision")
        if self.unit in {LengthUnit.PIXEL, LengthUnit.UNITLESS}:
            raise ValueError("Combined matching requires calibrated physical units")
        if self.axis_to_rim_cap:
            raise ValueError("Combined profile inputs must never add an axis-to-rim cap")
        if self.profile_revision_id not in self.provenance.parent_ids:
            raise ValueError("Combined input provenance must include its profile revision")


@dataclass(frozen=True, slots=True)
class CombinedProfileGroupRequest:
    id: EntityId
    inputs: tuple[CombinedProfileInput, ...]
    relationship_basis: str
    idempotency_key: str
    actor_id: str
    created_at: datetime
    schema_version: int = COMBINED_PROFILE_MATCHING_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "CombinedProfileGroupRequest")
        if len(self.inputs) < 2:
            raise ValueError("Combined profile group requires at least two inputs")
        revision_ids = tuple(item.profile_revision_id for item in self.inputs)
        if revision_ids != tuple(sorted(revision_ids, key=str)) or len(revision_ids) != len(
            set(revision_ids)
        ):
            raise ValueError("Combined inputs must be unique and deterministically ordered")
        _validate_text(self.relationship_basis, "Combined relationship basis")
        _validate_text(self.idempotency_key, "Combined group idempotency key")
        _validate_text(self.actor_id, "Combined group actor")
        _validate_time(self.created_at, "Combined group request")


@dataclass(frozen=True, slots=True)
class PlacedProfileInput:
    profile_revision_id: EntityId
    transform: RigidTransform2D
    role: PlacementRole
    order: int
    uncertainty: Uncertainty
    provenance: Provenance
    manual_history_id: EntityId | None = None

    def __post_init__(self) -> None:
        if self.order < 1:
            raise ValueError("Placed profile order must be positive")
        if self.profile_revision_id not in self.provenance.parent_ids:
            raise ValueError("Placement provenance must include its input revision")


@dataclass(frozen=True, slots=True)
class UnobservedProfileGap:
    id: EntityId
    lower_profile_revision_id: EntityId
    upper_profile_revision_id: EntityId
    start_height: float
    end_height: float
    excluded_from_fit: bool = True

    def __post_init__(self) -> None:
        if self.lower_profile_revision_id == self.upper_profile_revision_id:
            raise ValueError("A profile gap requires two different inputs")
        if not all(isfinite(value) for value in (self.start_height, self.end_height)):
            raise ValueError("Profile gap heights must be finite")
        if self.start_height >= self.end_height:
            raise ValueError("Profile gap start must precede its end")
        if not self.excluded_from_fit:
            raise ValueError("Unobserved gaps must be excluded from fit metrics")


@dataclass(frozen=True, slots=True)
class ProfilePlacementAlternative:
    id: EntityId
    group_request_id: EntityId
    common_frame_id: EntityId
    placements: tuple[PlacedProfileInput, ...]
    gaps: tuple[UnobservedProfileGap, ...]
    validation_state: PlacementValidationState
    warnings: tuple[str, ...]
    provenance: Provenance
    created_at: datetime
    constraint_snapshot_id: EntityId | None = None
    schema_version: int = COMBINED_PROFILE_MATCHING_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfilePlacementAlternative")
        if len(self.placements) < 2:
            raise ValueError("Placement alternative requires at least two inputs")
        orders = tuple(item.order for item in self.placements)
        if orders != tuple(range(1, len(self.placements) + 1)):
            raise ValueError("Placement input order must be contiguous")
        revision_ids = tuple(item.profile_revision_id for item in self.placements)
        if len(revision_ids) != len(set(revision_ids)):
            raise ValueError("Placement alternative cannot repeat an input revision")
        if self.warnings != tuple(sorted(set(self.warnings))):
            raise ValueError("Placement warnings must be unique and deterministic")
        if self.validation_state is not PlacementValidationState.VALID and not self.warnings:
            raise ValueError("Invalid placement state requires a visible warning")
        if self.group_request_id not in self.provenance.parent_ids:
            raise ValueError("Placement provenance must include its group request")
        _validate_time(self.created_at, "Profile placement alternative")


@dataclass(frozen=True, slots=True)
class CombinedPartFit:
    profile_revision_id: EntityId
    transform: RigidTransform2D
    reference_interval: ProfileInterval
    metrics: tuple[SurfaceFitMetrics, ...]
    geometry_score: float
    uncertainty: Uncertainty
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        channels = tuple(metric.channel for metric in self.metrics)
        if channels != tuple(sorted(set(channels), key=str)):
            raise ValueError("Per-input fit channels must be unique and deterministic")
        if not {ResidualChannel.OUTER, ResidualChannel.INNER}.issubset(channels):
            raise ValueError("Each combined input fit requires separate outer and inner metrics")
        if not isfinite(self.geometry_score) or not 0.0 <= self.geometry_score <= 1.0:
            raise ValueError("Per-input geometry score must be between 0 and 1")
        if self.warnings != tuple(sorted(set(self.warnings))):
            raise ValueError("Per-input fit warnings must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class CombinedProfileFitResult:
    id: EntityId
    placement_alternative_id: EntityId
    reference_profile_id: EntityId
    reference_profile_revision_id: EntityId
    part_fits: tuple[CombinedPartFit, ...]
    combined_geometry_score: float
    warnings: tuple[str, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = COMBINED_PROFILE_MATCHING_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "CombinedProfileFitResult")
        if self.reference_profile_id != self.reference_profile_revision_id:
            raise ValueError("Combined fit requires an immutable reference revision")
        if len(self.part_fits) < 2:
            raise ValueError("Combined fit requires at least two per-input fits")
        revision_ids = tuple(item.profile_revision_id for item in self.part_fits)
        if len(revision_ids) != len(set(revision_ids)):
            raise ValueError("Combined fit cannot repeat an input revision")
        if not isfinite(self.combined_geometry_score) or not (
            0.0 <= self.combined_geometry_score <= 1.0
        ):
            raise ValueError("Combined geometry score must be between 0 and 1")
        if self.warnings != tuple(sorted(set(self.warnings))):
            raise ValueError("Combined fit warnings must be unique and deterministic")
        if self.placement_alternative_id not in self.provenance.parent_ids:
            raise ValueError("Combined fit provenance must include its placement")
        if self.reference_profile_revision_id not in self.provenance.parent_ids:
            raise ValueError("Combined fit provenance must include its reference revision")
        _validate_time(self.created_at, "Combined profile fit")


@dataclass(frozen=True, slots=True)
class CombinedContextComponent:
    name: str
    score: float | None
    explanation: str

    def __post_init__(self) -> None:
        if self.name not in {"chronology", "culture", "geography"}:
            raise ValueError("Combined context component must be archaeological, not geometry")
        if self.score is not None and (not isfinite(self.score) or not 0.0 <= self.score <= 1.0):
            raise ValueError("Combined context score must be null or between 0 and 1")
        _validate_text(self.explanation, "Combined context component explanation")


@dataclass(frozen=True, slots=True)
class CombinedProfilePairReview:
    id: EntityId
    revision_id: EntityId
    revision: int
    combined_fit_result_id: EntityId
    status: CombinedReviewStatus
    actor_id: str
    created_at: datetime
    researcher_confidence: float | None = None
    decision_note: str | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = COMBINED_PROFILE_MATCHING_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "CombinedProfilePairReview")
        if self.revision < 1 or (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Combined pair review revision chain is inconsistent")
        _validate_text(self.actor_id, "Combined pair review actor")
        _validate_time(self.created_at, "Combined pair review")
        if self.researcher_confidence is not None and not (
            0.0 <= self.researcher_confidence <= 1.0
        ):
            raise ValueError("Researcher confidence must be between 0 and 1")
        if self.decision_note is not None:
            _validate_text(self.decision_note, "Combined pair review note")


@dataclass(frozen=True, slots=True)
class CombinedProfileMatchHypothesis:
    id: EntityId
    combined_fit_result_id: EntityId
    review_revision_id: EntityId
    placement_alternative_id: EntityId
    reference_profile_id: EntityId
    reference_profile_revision_id: EntityId
    input_profile_revision_ids: tuple[EntityId, ...]
    part_fits: tuple[CombinedPartFit, ...]
    combined_geometry_score: float
    search_context_id: EntityId
    archaeological_context_revision_ids: tuple[EntityId, ...]
    context_components: tuple[CombinedContextComponent, ...]
    fit_backend_id: str
    fit_backend_version: str
    provenance: Provenance
    idempotency_key: str
    actor_id: str
    created_at: datetime
    researcher_confidence: float | None = None
    decision_note: str | None = None
    schema_version: int = COMBINED_PROFILE_MATCHING_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "CombinedProfileMatchHypothesis")
        if self.reference_profile_id != self.reference_profile_revision_id:
            raise ValueError("Combined hypothesis requires an immutable reference revision")
        if len(self.input_profile_revision_ids) < 2 or self.input_profile_revision_ids != tuple(
            sorted(set(self.input_profile_revision_ids), key=str)
        ):
            raise ValueError("Combined hypothesis inputs must be unique and deterministic")
        if {item.profile_revision_id for item in self.part_fits} != set(
            self.input_profile_revision_ids
        ):
            raise ValueError("Combined hypothesis part fits must preserve every frozen input")
        if not isfinite(self.combined_geometry_score) or not (
            0.0 <= self.combined_geometry_score <= 1.0
        ):
            raise ValueError("Combined hypothesis geometry score must be between 0 and 1")
        context_names = tuple(item.name for item in self.context_components)
        if context_names != tuple(sorted(context_names)) or len(context_names) != len(
            set(context_names)
        ):
            raise ValueError("Combined context components must be unique and deterministic")
        if self.archaeological_context_revision_ids != tuple(
            sorted(set(self.archaeological_context_revision_ids), key=str)
        ):
            raise ValueError("Archaeological context revisions must be unique and deterministic")
        _validate_text(self.idempotency_key, "Combined hypothesis idempotency key")
        _validate_text(self.actor_id, "Combined hypothesis actor")
        _validate_text(self.fit_backend_id, "Combined hypothesis fit backend")
        _validate_text(self.fit_backend_version, "Combined hypothesis fit backend version")
        _validate_time(self.created_at, "Combined profile hypothesis")
        if self.researcher_confidence is not None and not (
            0.0 <= self.researcher_confidence <= 1.0
        ):
            raise ValueError("Researcher confidence must be between 0 and 1")
        if self.decision_note is not None:
            _validate_text(self.decision_note, "Combined hypothesis decision note")
        required_parents = {
            self.combined_fit_result_id,
            self.review_revision_id,
            self.placement_alternative_id,
            self.reference_profile_revision_id,
            self.search_context_id,
            *self.input_profile_revision_ids,
            *self.archaeological_context_revision_ids,
        }
        if not required_parents.issubset(self.provenance.parent_ids):
            raise ValueError("Combined hypothesis provenance is missing frozen parents")


def _validate_schema(version: int, label: str) -> None:
    if version != COMBINED_PROFILE_MATCHING_SCHEMA_VERSION:
        raise ValueError(f"Unsupported {label} schema version: {version}")


def _validate_text(value: str, label: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be non-empty and trimmed")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
