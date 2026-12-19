"""Precise profile-fitting contracts, residual channels and alternatives."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite, pi

from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty

PROFILE_FIT_SCHEMA_VERSION = 2
SUPPORTED_PROFILE_FIT_SCHEMA_VERSIONS = frozenset({1, 2})


@dataclass(frozen=True, slots=True)
class ProfileInterval:
    start: float
    end: float

    def __post_init__(self) -> None:
        if not isfinite(self.start) or not isfinite(self.end):
            raise ValueError("Profile interval bounds must be finite")
        if not 0.0 <= self.start < self.end <= 1.0:
            raise ValueError("Profile interval must satisfy 0 <= start < end <= 1")


@dataclass(frozen=True, slots=True)
class RigidTransform2D:
    translation_x: float
    translation_y: float
    rotation_radians: float
    scale: float = 1.0

    def __post_init__(self) -> None:
        if any(
            not isfinite(value)
            for value in (self.translation_x, self.translation_y, self.rotation_radians)
        ):
            raise ValueError("Rigid 2D transform values must be finite")
        if not -pi <= self.rotation_radians <= pi:
            raise ValueError("Rigid 2D rotation must use the canonical [-pi, pi] range")
        if self.scale != 1.0:
            raise ValueError("Calibrated profile fitting fixes scale at 1.0")


class ProfileSurfacePolicy(StrEnum):
    PROFILE_CURVE = "profile_curve"
    MATERIAL_SECTION = "material_section"


class ResidualChannel(StrEnum):
    PROFILE_CURVE = "profile_curve"
    OUTER = "outer"
    INNER = "inner"
    THICKNESS = "thickness"


class ProfileHeightDirection(StrEnum):
    """Placement direction of the target along the reference profile axis."""

    SAME_AS_REFERENCE = "same_as_reference"
    OPPOSITE_REFERENCE = "opposite_reference"
    UNDETERMINED = "undetermined"


@dataclass(frozen=True, slots=True)
class FitScoreComponent:
    name: str
    score: float | None
    weight: float
    explanation: str

    def __post_init__(self) -> None:
        _validate_text(self.name, "Fit score component name")
        if self.score is not None and (not isfinite(self.score) or not 0.0 <= self.score <= 1.0):
            raise ValueError("Fit component score must be null or between 0 and 1")
        if not isfinite(self.weight) or self.weight < 0.0:
            raise ValueError("Fit component weight must be finite and non-negative")
        _validate_text(self.explanation, "Fit score component explanation")


@dataclass(frozen=True, slots=True)
class ResidualSample:
    target_position: float
    reference_position: float
    signed_residual: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.target_position <= 1.0:
            raise ValueError("Target residual position must be normalised")
        if not 0.0 <= self.reference_position <= 1.0:
            raise ValueError("Reference residual position must be normalised")
        if not isfinite(self.signed_residual):
            raise ValueError("Residual sample must be finite")


@dataclass(frozen=True, slots=True)
class ResidualSummary:
    sample_count: int
    coverage: float
    mean_absolute: float
    root_mean_square: float
    maximum_absolute: float

    def __post_init__(self) -> None:
        if self.sample_count < 1:
            raise ValueError("Residual summary requires at least one sample")
        if not isfinite(self.coverage) or not 0.0 <= self.coverage <= 1.0:
            raise ValueError("Residual coverage must be between 0 and 1")
        for value in (
            self.mean_absolute,
            self.root_mean_square,
            self.maximum_absolute,
        ):
            if not isfinite(value) or value < 0.0:
                raise ValueError("Residual summary values must be finite and non-negative")
        if self.maximum_absolute < self.mean_absolute:
            raise ValueError("Maximum residual cannot be smaller than mean absolute residual")


@dataclass(frozen=True, slots=True)
class SurfaceFitMetrics:
    channel: ResidualChannel
    target_interval: ProfileInterval
    reference_interval: ProfileInterval
    samples: tuple[ResidualSample, ...]
    summary: ResidualSummary

    def __post_init__(self) -> None:
        if len(self.samples) != self.summary.sample_count:
            raise ValueError("Residual summary sample count does not match samples")


@dataclass(frozen=True, slots=True)
class ProfileFitRequest:
    id: EntityId
    retrieval_candidate_id: EntityId
    target_profile_id: EntityId
    target_profile_revision_id: EntityId
    reference_profile_id: EntityId
    reference_profile_revision_id: EntityId
    target_interval: ProfileInterval
    reference_interval: ProfileInterval
    initial_transform: RigidTransform2D
    surface_policy: ProfileSurfacePolicy
    backend_id: str
    backend_version: str
    parameters: tuple[Parameter, ...]
    idempotency_key: str
    actor_id: str
    created_at: datetime
    schema_version: int = PROFILE_FIT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfileFitRequest")
        if self.target_profile_id != self.target_profile_revision_id:
            raise ValueError("Baseline fit requires an immutable target profile revision")
        if self.reference_profile_id != self.reference_profile_revision_id:
            raise ValueError("Baseline fit requires an immutable reference profile revision")
        for label, value in (
            ("backend id", self.backend_id),
            ("backend version", self.backend_version),
            ("idempotency key", self.idempotency_key),
            ("actor id", self.actor_id),
        ):
            _validate_text(value, f"Fit {label}")
        names = tuple(parameter.name for parameter in self.parameters)
        if names != tuple(sorted(names)) or len(names) != len(set(names)):
            raise ValueError("Fit parameters must have unique deterministic names")
        _validate_time(self.created_at, "Profile fit request")


class FitAttemptStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED_WITH_ALTERNATIVES = "completed_with_alternatives"
    COMPLETED_NO_FIT = "completed_no_fit"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"

    @property
    def terminal(self) -> bool:
        return self not in {self.QUEUED, self.RUNNING}


@dataclass(frozen=True, slots=True)
class ProfileFitAttempt:
    id: EntityId
    revision_id: EntityId
    revision: int
    request_id: EntityId
    status: FitAttemptStatus
    alternative_ids: tuple[EntityId, ...]
    started_at: datetime
    updated_at: datetime
    correlation_id: str
    error_code: str | None = None
    diagnostics: str | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = PROFILE_FIT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfileFitAttempt")
        if self.revision < 1 or (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Profile fit attempt revision chain is inconsistent")
        if len(self.alternative_ids) != len(set(self.alternative_ids)):
            raise ValueError("Profile fit alternative ids must be unique")
        if self.status is FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES:
            if not self.alternative_ids:
                raise ValueError("Completed fit attempt requires alternatives")
        elif self.alternative_ids:
            raise ValueError("Only a completed fit attempt may expose alternatives")
        if self.status is FitAttemptStatus.FAILED:
            _validate_text(self.error_code or "", "Fit error code")
            _validate_text(self.diagnostics or "", "Fit diagnostics")
        elif self.error_code is not None or self.diagnostics is not None:
            raise ValueError("Only a failed fit attempt may carry diagnostics")
        _validate_text(self.correlation_id, "Fit correlation id")
        _validate_time(self.started_at, "Profile fit attempt start")
        _validate_time(self.updated_at, "Profile fit attempt update")
        if self.updated_at < self.started_at:
            raise ValueError("Profile fit attempt update cannot precede its start")


@dataclass(frozen=True, slots=True)
class ProfileFitAlternative:
    id: EntityId
    attempt_id: EntityId
    rank: int
    transform: RigidTransform2D
    metrics: tuple[SurfaceFitMetrics, ...]
    combined_score: float
    uncertainty: Uncertainty
    within_uncertainty_of_best: bool
    warnings: tuple[str, ...]
    provenance: Provenance
    height_direction: ProfileHeightDirection = ProfileHeightDirection.UNDETERMINED
    reference_height_offset: float = 0.0
    score_components: tuple[FitScoreComponent, ...] = ()
    schema_version: int = PROFILE_FIT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfileFitAlternative")
        if self.rank < 1:
            raise ValueError("Profile fit alternative rank must be positive")
        channels = tuple(metric.channel for metric in self.metrics)
        if not channels or channels != tuple(sorted(set(channels), key=str)):
            raise ValueError("Fit residual channels must be unique and deterministic")
        if not isfinite(self.combined_score) or not 0.0 <= self.combined_score <= 1.0:
            raise ValueError("Fit combined score must be between 0 and 1")
        if not isfinite(self.reference_height_offset):
            raise ValueError("Reference height offset must be finite")
        component_names = tuple(component.name for component in self.score_components)
        if component_names != tuple(sorted(component_names)) or len(component_names) != len(
            set(component_names)
        ):
            raise ValueError("Fit score components must have unique deterministic names")
        if self.warnings != tuple(sorted(set(self.warnings))):
            raise ValueError("Fit warnings must be unique and deterministic")
        if self.attempt_id not in self.provenance.parent_ids:
            raise ValueError("Fit alternative provenance must include its attempt")
        if self.provenance.implementation_version is None:
            raise ValueError("Fit alternative provenance requires backend version")


def _validate_schema(version: int, label: str) -> None:
    if version not in SUPPORTED_PROFILE_FIT_SCHEMA_VERSIONS:
        raise ValueError(f"Unsupported {label} schema version: {version}")


def _validate_text(value: str, label: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be non-empty and trimmed")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
