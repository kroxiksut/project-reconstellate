"""Generic contracts for staged, explainable hypothesis orchestration."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.archaeology_context import ArchaeologicalContextHypothesis
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty

HYPOTHESIS_ENGINE_SCHEMA_VERSION = 1


class HypothesisStage(StrEnum):
    FRAGMENT_FEATURES = "fragment_features"
    ORIENTATION_AXIS = "orientation_axis"
    SECTION_FAMILIES = "section_families"
    PROFILE_APPROXIMATIONS = "profile_approximations"
    REFERENCE_INTERVALS = "reference_intervals"
    FRAGMENT_PLACEMENTS = "fragment_placements"


STAGE_ORDER = (
    HypothesisStage.FRAGMENT_FEATURES,
    HypothesisStage.ORIENTATION_AXIS,
    HypothesisStage.SECTION_FAMILIES,
    HypothesisStage.PROFILE_APPROXIMATIONS,
    HypothesisStage.REFERENCE_INTERVALS,
    HypothesisStage.FRAGMENT_PLACEMENTS,
)


class HypothesisNodeStatus(StrEnum):
    ACTIVE = "active"
    PRUNED = "pruned"


@dataclass(frozen=True, slots=True)
class HypothesisScoreComponent:
    name: str
    value: float
    weight: float
    uncertainty: float = 0.0

    def __post_init__(self) -> None:
        if not self.name.strip() or self.name != self.name.strip():
            raise ValueError("Hypothesis score name must be non-empty and trimmed")
        if not 0.0 <= self.value <= 1.0:
            raise ValueError("Hypothesis score value must be within [0, 1]")
        if not isfinite(self.weight) or self.weight < 0.0:
            raise ValueError("Hypothesis score weight must be finite and non-negative")
        if not isfinite(self.uncertainty) or self.uncertainty < 0.0:
            raise ValueError("Hypothesis score uncertainty must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class HypothesisPruningReason:
    code: str
    detail: str

    def __post_init__(self) -> None:
        if any(not value.strip() or value != value.strip() for value in (self.code, self.detail)):
            raise ValueError("Hypothesis pruning reason must be non-empty and trimmed")


@dataclass(frozen=True, slots=True)
class HypothesisCandidateDraft:
    payload_ref_id: EntityId
    method_id: str
    method_version: str
    parameters: tuple[Parameter, ...]
    score_components: tuple[HypothesisScoreComponent, ...]
    confidence: float
    uncertainty: Uncertainty
    estimated_memory_bytes: int

    def __post_init__(self) -> None:
        if any(not value.strip() for value in (self.method_id, self.method_version)):
            raise ValueError("Hypothesis candidate requires method identity")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Hypothesis candidate parameters must be deterministic")
        score_names = tuple(item.name for item in self.score_components)
        if not self.score_components or score_names != tuple(sorted(set(score_names))):
            raise ValueError("Hypothesis score components must be deterministic")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Hypothesis candidate confidence must be within [0, 1]")
        if self.estimated_memory_bytes < 0:
            raise ValueError("Hypothesis candidate memory estimate must be non-negative")


@dataclass(frozen=True, slots=True)
class HypothesisNode:
    id: EntityId
    stage: HypothesisStage
    branch_key: str
    parent_ids: tuple[EntityId, ...]
    payload_ref_id: EntityId
    method_id: str
    method_version: str
    parameters: tuple[Parameter, ...]
    score_components: tuple[HypothesisScoreComponent, ...]
    aggregate_score: float
    aggregate_uncertainty: float
    confidence: float
    uncertainty: Uncertainty
    status: HypothesisNodeStatus
    pruning_reasons: tuple[HypothesisPruningReason, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = HYPOTHESIS_ENGINE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != HYPOTHESIS_ENGINE_SCHEMA_VERSION:
            raise ValueError("Unsupported hypothesis-node schema version")
        if not self.branch_key.strip() or self.branch_key != self.branch_key.strip():
            raise ValueError("Hypothesis branch key must be non-empty and trimmed")
        if self.parent_ids != tuple(sorted(set(self.parent_ids), key=str)):
            raise ValueError("Hypothesis node parents must be deterministic")
        if not 0.0 <= self.aggregate_score <= 1.0:
            raise ValueError("Aggregate hypothesis score must be within [0, 1]")
        if not isfinite(self.aggregate_uncertainty) or self.aggregate_uncertainty < 0.0:
            raise ValueError("Aggregate hypothesis uncertainty must be finite and non-negative")
        if (self.status is HypothesisNodeStatus.PRUNED) != bool(self.pruning_reasons):
            raise ValueError("Only pruned hypotheses carry pruning reasons")
        required = {self.payload_ref_id, *self.parent_ids}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Hypothesis-node provenance is incomplete")
        _validate_time(self.created_at, "Hypothesis node")


@dataclass(frozen=True, slots=True)
class HypothesisRank:
    node_id: EntityId
    rank: int
    score: float
    uncertainty: float
    component_names: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.rank < 1 or not 0.0 <= self.score <= 1.0 or self.uncertainty < 0.0:
            raise ValueError("Hypothesis rank is invalid")
        if self.component_names != tuple(sorted(set(self.component_names))):
            raise ValueError("Rank component names must be deterministic")


@dataclass(frozen=True, slots=True)
class HypothesisSeed:
    id: EntityId
    branch_key: str
    provider_id: str
    provider_version: str
    parameters: tuple[Parameter, ...]

    def __post_init__(self) -> None:
        if any(
            not value.strip() or value != value.strip()
            for value in (self.branch_key, self.provider_id, self.provider_version)
        ):
            raise ValueError("Hypothesis seed identity must be non-empty and trimmed")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Hypothesis seed parameters must be deterministic")


@dataclass(frozen=True, slots=True)
class HypothesisResourceBudget:
    maximum_candidates: int
    maximum_active_per_stage: int
    maximum_seconds: float
    maximum_memory_bytes: int

    def __post_init__(self) -> None:
        if self.maximum_candidates < 1 or self.maximum_active_per_stage < 1:
            raise ValueError("Hypothesis candidate budgets must be positive")
        if not isfinite(self.maximum_seconds) or self.maximum_seconds <= 0.0:
            raise ValueError("Hypothesis time budget must be finite and positive")
        if self.maximum_memory_bytes < 1:
            raise ValueError("Hypothesis memory budget must be positive")


@dataclass(frozen=True, slots=True)
class HypothesisParameterSnapshot:
    content_hash: str
    parameters: tuple[Parameter, ...]
    budget: HypothesisResourceBudget

    def __post_init__(self) -> None:
        if len(self.content_hash) != 64 or any(
            character not in "0123456789abcdef" for character in self.content_hash
        ):
            raise ValueError("Hypothesis parameter snapshot requires SHA-256")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Hypothesis snapshot parameters must be deterministic")


@dataclass(frozen=True, slots=True)
class HypothesisGraph:
    id: EntityId
    nodes: tuple[HypothesisNode, ...]
    context_hypotheses: tuple[ArchaeologicalContextHypothesis, ...]
    seed_ids: tuple[EntityId, ...]
    ranks: tuple[HypothesisRank, ...]
    parameter_snapshot: HypothesisParameterSnapshot
    provenance: Provenance
    created_at: datetime
    schema_version: int = HYPOTHESIS_ENGINE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != HYPOTHESIS_ENGINE_SCHEMA_VERSION:
            raise ValueError("Unsupported hypothesis-graph schema version")
        node_ids = tuple(item.id for item in self.nodes)
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("Hypothesis graph node ids must be unique")
        context_ids = tuple(item.revision_id for item in self.context_hypotheses)
        if context_ids != tuple(sorted(set(context_ids), key=str)):
            raise ValueError("Context hypotheses must remain parallel and deterministic")
        if self.seed_ids != tuple(sorted(set(self.seed_ids), key=str)):
            raise ValueError("Hypothesis graph seed ids must be deterministic")
        required = {*node_ids, *context_ids, *self.seed_ids}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Hypothesis-graph provenance is incomplete")
        _validate_time(self.created_at, "Hypothesis graph")


class HypothesisRunStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    BUDGET_EXHAUSTED = "budget_exhausted"
    FAILED = "failed"
    INTERRUPTED = "interrupted"

    @property
    def terminal(self) -> bool:
        return self is not HypothesisRunStatus.IN_PROGRESS


@dataclass(frozen=True, slots=True)
class HypothesisCheckpoint:
    completed_stage_count: int
    candidate_count: int
    memory_bytes: int
    parameter_snapshot_hash: str

    def __post_init__(self) -> None:
        if not 0 <= self.completed_stage_count <= len(STAGE_ORDER):
            raise ValueError("Hypothesis checkpoint stage count is invalid")
        if self.candidate_count < 0 or self.memory_bytes < 0:
            raise ValueError("Hypothesis checkpoint resources must be non-negative")


@dataclass(frozen=True, slots=True)
class HypothesisSearchRun:
    id: EntityId
    graph: HypothesisGraph
    status: HypothesisRunStatus
    checkpoint: HypothesisCheckpoint
    resumed_from_run_id: EntityId | None
    diagnostics: tuple[str, ...]
    started_at: datetime
    completed_at: datetime | None
    schema_version: int = HYPOTHESIS_ENGINE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != HYPOTHESIS_ENGINE_SCHEMA_VERSION:
            raise ValueError("Unsupported hypothesis-run schema version")
        if self.diagnostics != tuple(sorted(set(self.diagnostics))):
            raise ValueError("Hypothesis diagnostics must be deterministic")
        if self.checkpoint.candidate_count != len(self.graph.nodes):
            raise ValueError("Hypothesis checkpoint must count the nodes of its graph")
        if self.checkpoint.parameter_snapshot_hash != self.graph.parameter_snapshot.content_hash:
            raise ValueError("Hypothesis checkpoint must carry the snapshot of its graph")
        _validate_time(self.started_at, "Hypothesis run start")
        if self.completed_at is None:
            if self.status is not HypothesisRunStatus.IN_PROGRESS:
                raise ValueError("A finished hypothesis run requires a completion time")
            return
        if self.status is HypothesisRunStatus.IN_PROGRESS:
            raise ValueError("An in-progress hypothesis run has no completion time")
        _validate_time(self.completed_at, "Hypothesis run completion")
        if self.completed_at < self.started_at:
            raise ValueError("Hypothesis run cannot complete before it starts")

    def interrupt(self, interrupted_at: datetime) -> HypothesisSearchRun:
        """Close a run whose application went away before the run could finish."""
        if self.status is not HypothesisRunStatus.IN_PROGRESS:
            raise ValueError("Only an in-progress hypothesis run can be interrupted")
        _validate_time(interrupted_at, "Hypothesis interruption")
        if interrupted_at < self.started_at:
            raise ValueError("Hypothesis run cannot be interrupted before it starts")
        next_step = (
            STAGE_ORDER[self.checkpoint.completed_stage_count].value
            if self.checkpoint.completed_stage_count < len(STAGE_ORDER)
            else "aggregate"
        )
        return replace(
            self,
            status=HypothesisRunStatus.INTERRUPTED,
            completed_at=interrupted_at,
            diagnostics=tuple(sorted({*self.diagnostics, f"interrupted_before:{next_step}"})),
        )


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
