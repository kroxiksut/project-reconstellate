"""Operation, draft-edit and presentation contracts for combined profile matching."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import RigidTransform2D
from reconstellate_core.provenance import Parameter

COMBINED_PROFILE_WORKFLOW_SCHEMA_VERSION = 1


class CombinedReviewStatus(StrEnum):
    SHORTLISTED = "shortlisted"
    ACCEPTED_FOR_HYPOTHESIS = "accepted_for_hypothesis"
    REJECTED = "rejected"
    DEFERRED = "deferred"
    SURFACE_CONFLICT = "surface_conflict"


class PlacementAxisPolicy(StrEnum):
    REQUIRED = "required"
    OPTIONAL_WITH_WARNING = "optional_with_warning"


@dataclass(frozen=True, slots=True)
class PlacementConstraintSnapshot:
    id: EntityId
    axis_policy: PlacementAxisPolicy
    axis_tolerance: float
    role_order_required: bool
    minimum_gap: float
    material_loop_overlap_tolerance: float
    created_at: datetime
    schema_version: int = COMBINED_PROFILE_WORKFLOW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "PlacementConstraintSnapshot")
        for value in (
            self.axis_tolerance,
            self.minimum_gap,
            self.material_loop_overlap_tolerance,
        ):
            if not isfinite(value) or value < 0.0:
                raise ValueError("Placement constraint tolerances must be non-negative")
        _validate_time(self.created_at, "Placement constraint snapshot")


class PlacementEditInputMode(StrEnum):
    POINTER = "pointer"
    KEYBOARD = "keyboard"
    NUMERIC = "numeric"
    NEAREST_VALID_PREVIEW = "nearest_valid_preview"


@dataclass(frozen=True, slots=True)
class PlacementEditCommand:
    sequence: int
    profile_revision_id: EntityId
    before: RigidTransform2D
    after: RigidTransform2D
    input_mode: PlacementEditInputMode
    created_at: datetime
    preview_id: EntityId | None = None

    def __post_init__(self) -> None:
        if self.sequence < 1:
            raise ValueError("Placement edit sequence must be positive")
        if self.before == self.after:
            raise ValueError("Placement edit command must change the transform")
        if (self.input_mode is PlacementEditInputMode.NEAREST_VALID_PREVIEW) != (
            self.preview_id is not None
        ):
            raise ValueError("Nearest-valid edit commands require exactly one preview id")
        _validate_time(self.created_at, "Placement edit command")


class PlacementEditSessionStatus(StrEnum):
    OPEN = "open"
    COMMITTED = "committed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class PlacementEditSession:
    id: EntityId
    base_placement_alternative_id: EntityId
    constraint_snapshot: PlacementConstraintSnapshot
    draft_transforms: tuple[tuple[EntityId, RigidTransform2D], ...]
    commands: tuple[PlacementEditCommand, ...]
    redo_commands: tuple[PlacementEditCommand, ...]
    status: PlacementEditSessionStatus
    active_gesture_profile_id: EntityId | None
    created_at: datetime
    updated_at: datetime
    committed_placement_alternative_id: EntityId | None = None
    schema_version: int = COMBINED_PROFILE_WORKFLOW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "PlacementEditSession")
        ids = tuple(item[0] for item in self.draft_transforms)
        if ids != tuple(sorted(ids, key=str)) or len(ids) != len(set(ids)):
            raise ValueError("Draft transforms must have unique deterministic input ids")
        sequences = tuple(item.sequence for item in self.commands)
        if sequences != tuple(range(1, len(self.commands) + 1)):
            raise ValueError("Applied placement commands must have contiguous sequences")
        if self.status is not PlacementEditSessionStatus.OPEN and (
            self.active_gesture_profile_id is not None or self.redo_commands
        ):
            raise ValueError("Closed edit sessions cannot retain active gestures or redo state")
        if (self.status is PlacementEditSessionStatus.COMMITTED) != (
            self.committed_placement_alternative_id is not None
        ):
            raise ValueError("Committed session must identify exactly one placement alternative")
        _validate_time(self.created_at, "Placement edit session creation")
        _validate_time(self.updated_at, "Placement edit session update")
        if self.updated_at < self.created_at:
            raise ValueError("Placement edit session update cannot precede creation")


@dataclass(frozen=True, slots=True)
class NearestValidTransformPreview:
    id: EntityId
    session_id: EntityId
    profile_revision_id: EntityId
    constraint_snapshot_id: EntityId
    before: RigidTransform2D
    proposed: RigidTransform2D
    translation_delta_x: float
    translation_delta_y: float
    rotation_delta_radians: float
    created_at: datetime
    schema_version: int = COMBINED_PROFILE_WORKFLOW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "NearestValidTransformPreview")
        if not all(
            isfinite(value)
            for value in (
                self.translation_delta_x,
                self.translation_delta_y,
                self.rotation_delta_radians,
            )
        ):
            raise ValueError("Nearest-valid transform deltas must be finite")
        if self.before == self.proposed:
            raise ValueError("Nearest-valid preview must propose a changed transform")
        _validate_time(self.created_at, "Nearest-valid transform preview")


@dataclass(frozen=True, slots=True)
class FrozenPartTransform:
    profile_revision_id: EntityId
    transform: RigidTransform2D


@dataclass(frozen=True, slots=True)
class CombinedFitRequestSnapshot:
    id: EntityId
    placement_alternative_id: EntityId
    placement_constraint_snapshot_id: EntityId
    reference_profile_revision_id: EntityId
    part_transforms: tuple[FrozenPartTransform, ...]
    gap_ids: tuple[EntityId, ...]
    gaps_excluded: bool
    surface_policy: str
    backend_id: str
    backend_version: str
    parameters: tuple[Parameter, ...]
    idempotency_key: str
    actor_id: str
    created_at: datetime
    schema_version: int = COMBINED_PROFILE_WORKFLOW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "CombinedFitRequestSnapshot")
        ids = tuple(item.profile_revision_id for item in self.part_transforms)
        if ids != tuple(sorted(ids, key=str)) or len(ids) < 2 or len(ids) != len(set(ids)):
            raise ValueError("Combined fit request requires deterministic unique part transforms")
        if not self.gaps_excluded:
            raise ValueError("Combined fit request must exclude unobserved gaps")
        if self.surface_policy != "outer_inner_separate":
            raise ValueError("Combined fit v1 requires separate outer/inner surfaces")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(names)) or len(names) != len(set(names)):
            raise ValueError("Combined fit parameters must be unique and deterministic")
        for value, label in (
            (self.backend_id, "backend id"),
            (self.backend_version, "backend version"),
            (self.idempotency_key, "idempotency key"),
            (self.actor_id, "actor"),
        ):
            _validate_text(value, f"Combined fit {label}")
        _validate_time(self.created_at, "Combined fit request")


class CombinedFitAttemptStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"

    @property
    def terminal(self) -> bool:
        return self in {self.COMPLETED, self.FAILED, self.CANCELLED, self.INTERRUPTED}


class CombinedFitStage(StrEnum):
    VALIDATING = "validating"
    ALIGNING = "aligning"
    SAMPLING_SURFACES = "sampling_surfaces"
    SCORING = "scoring"
    FINALIZING = "finalizing"


@dataclass(frozen=True, slots=True)
class CombinedFitStageProgress:
    stage: CombinedFitStage
    fraction: float
    message: str
    updated_at: datetime

    def __post_init__(self) -> None:
        if not isfinite(self.fraction) or not 0.0 <= self.fraction <= 1.0:
            raise ValueError("Combined fit progress fraction must be between 0 and 1")
        _validate_text(self.message, "Combined fit progress message")
        _validate_time(self.updated_at, "Combined fit progress")


@dataclass(frozen=True, slots=True)
class CombinedFitAttempt:
    id: EntityId
    revision_id: EntityId
    revision: int
    request_snapshot_id: EntityId
    status: CombinedFitAttemptStatus
    progress: tuple[CombinedFitStageProgress, ...]
    correlation_id: str
    started_at: datetime
    updated_at: datetime
    result_id: EntityId | None = None
    error_code: str | None = None
    diagnostics: str | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = COMBINED_PROFILE_WORKFLOW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "CombinedFitAttempt")
        if self.revision < 1 or (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Combined fit attempt revision chain is inconsistent")
        if self.status is CombinedFitAttemptStatus.COMPLETED:
            if self.result_id is None:
                raise ValueError("Completed combined fit attempt requires a result")
        elif self.result_id is not None:
            raise ValueError("Only completed combined fit attempt may expose a result")
        if self.status is CombinedFitAttemptStatus.FAILED:
            _validate_text(self.error_code or "", "Combined fit error code")
            _validate_text(self.diagnostics or "", "Combined fit diagnostics")
        elif self.error_code is not None or self.diagnostics is not None:
            raise ValueError("Only failed combined fit attempt may carry diagnostics")
        _validate_text(self.correlation_id, "Combined fit correlation id")
        _validate_time(self.started_at, "Combined fit attempt start")
        _validate_time(self.updated_at, "Combined fit attempt update")


class ReferenceProfilePresentationMode(StrEnum):
    RADIAL_HALF_SECTION = "radial_half_section"


class CombinedFitFreshnessStatus(StrEnum):
    CURRENT = "current"
    STALE = "stale"


@dataclass(frozen=True, slots=True)
class CombinedFitFreshness:
    fit_result_id: EntityId
    frozen_placement_alternative_id: EntityId
    current_placement_alternative_id: EntityId
    frozen_reference_revision_id: EntityId
    current_reference_revision_id: EntityId
    frozen_input_revision_ids: tuple[EntityId, ...]
    current_input_revision_ids: tuple[EntityId, ...]
    status: CombinedFitFreshnessStatus
    reasons: tuple[str, ...]
    historical_result_valid: bool = True

    def __post_init__(self) -> None:
        if self.frozen_input_revision_ids != tuple(
            sorted(set(self.frozen_input_revision_ids), key=str)
        ) or self.current_input_revision_ids != tuple(
            sorted(set(self.current_input_revision_ids), key=str)
        ):
            raise ValueError("Fit freshness input revisions must be unique and deterministic")
        if self.reasons != tuple(sorted(set(self.reasons))):
            raise ValueError("Fit freshness reasons must be unique and deterministic")
        if (self.status is CombinedFitFreshnessStatus.STALE) != bool(self.reasons):
            raise ValueError("Stale fit freshness requires reasons, current freshness forbids them")
        if not self.historical_result_valid:
            raise ValueError("Frozen historical fit result must remain valid")


@dataclass(frozen=True, slots=True)
class ReferenceEvidenceAvailability:
    reference_profile_revision_id: EntityId
    cached_geometry_available: bool
    external_evidence_available: bool
    historical_read_allowed: bool
    new_fit_allowed: bool
    blocking_reason: str | None = None

    def __post_init__(self) -> None:
        expected = self.cached_geometry_available and self.external_evidence_available
        if self.new_fit_allowed != expected:
            raise ValueError("New-fit availability must require cached and external evidence")
        if not self.historical_read_allowed:
            raise ValueError("Reference availability must never block historical reads")
        if self.new_fit_allowed == (self.blocking_reason is not None):
            raise ValueError("Blocked reference availability requires exactly one reason")


@dataclass(frozen=True, slots=True)
class CombinedFitOperationSummary:
    attempt_id: EntityId
    request_snapshot_id: EntityId
    status: CombinedFitAttemptStatus
    backend_id: str
    backend_version: str
    correlation_id: str
    started_at: datetime
    updated_at: datetime
    output_id: EntityId | None
    error_code: str | None


@dataclass(frozen=True, slots=True)
class CombinedFitOperationDetail:
    summary: CombinedFitOperationSummary
    frozen_request: CombinedFitRequestSnapshot
    progress: tuple[CombinedFitStageProgress, ...]
    diagnostics: str | None


@dataclass(frozen=True, slots=True)
class CombinedFitComparisonProjection:
    fit_result_ids: tuple[EntityId, ...]
    placement_alternative_ids: tuple[EntityId, ...]
    presentation_mode: ReferenceProfilePresentationMode
    bilateral_mirroring_view: bool
    persisted_winner_id: EntityId | None = None

    def __post_init__(self) -> None:
        if len(self.fit_result_ids) != len(self.placement_alternative_ids):
            raise ValueError("Compare projection fit and placement counts must agree")
        if len(self.fit_result_ids) < 2:
            raise ValueError("Compare projection requires at least two alternatives")
        if self.persisted_winner_id is not None:
            raise ValueError("Combined comparison must not persist an automatic winner")


def _validate_schema(version: int, label: str) -> None:
    if version != COMBINED_PROFILE_WORKFLOW_SCHEMA_VERSION:
        raise ValueError(f"Unsupported {label} schema version: {version}")


def _validate_text(value: str, label: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be non-empty and trimmed")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
