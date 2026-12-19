"""Resource-bounded orchestration for baseline hypothesis workflows."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Protocol

from reconstellate_core.archaeology_context import ArchaeologicalContextHypothesis
from reconstellate_core.hypothesis_engine import (
    STAGE_ORDER,
    HypothesisCandidateDraft,
    HypothesisCheckpoint,
    HypothesisGraph,
    HypothesisNode,
    HypothesisNodeStatus,
    HypothesisParameterSnapshot,
    HypothesisPruningReason,
    HypothesisRank,
    HypothesisResourceBudget,
    HypothesisRunStatus,
    HypothesisSearchRun,
    HypothesisSeed,
    HypothesisStage,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance


@dataclass(frozen=True, slots=True)
class StageCandidate:
    branch_key: str
    parent_ids: tuple[EntityId, ...]
    draft: HypothesisCandidateDraft

    def __post_init__(self) -> None:
        if not self.branch_key.strip() or self.branch_key != self.branch_key.strip():
            raise ValueError("Stage candidate branch key must be non-empty and trimmed")
        if self.parent_ids != tuple(sorted(set(self.parent_ids), key=str)):
            raise ValueError("Stage candidate parents must be deterministic")


class HypothesisStageProvider(Protocol):
    provider_id: str
    provider_version: str

    def generate(
        self,
        stage: HypothesisStage,
        parents: tuple[HypothesisNode, ...],
        seeds: tuple[HypothesisSeed, ...],
        maximum_new_candidates: int,
    ) -> tuple[StageCandidate, ...]: ...


class HypothesisEngineService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._monotonic = monotonic or time.monotonic
        self._id_factory = id_factory or EntityId.new

    def run(
        self,
        provider: HypothesisStageProvider,
        contexts: tuple[ArchaeologicalContextHypothesis, ...],
        seeds: tuple[HypothesisSeed, ...],
        budget: HypothesisResourceBudget,
        parameters: tuple[Parameter, ...],
        *,
        cancellation_requested: Callable[[], bool] | None = None,
        resume_from: HypothesisSearchRun | None = None,
        checkpoint_sink: Callable[[HypothesisSearchRun], None] | None = None,
    ) -> HypothesisSearchRun:
        """Run the staged search and offer its progress to ``checkpoint_sink``.

        The sink receives an in-progress snapshot of the same run when the run is
        registered and after each completed stage, before the next stage starts. A sink
        that fails stops the run: stages that cannot be recorded are not silently
        continued.
        """
        started_at = self._clock()
        started_tick = self._monotonic()
        run_id = self._id_factory()
        graph_id = self._id_factory()
        ordered_parameters = tuple(sorted(parameters, key=lambda item: item.name))
        ordered_contexts = tuple(sorted(contexts, key=lambda item: str(item.revision_id)))
        ordered_seeds = tuple(sorted(seeds, key=lambda item: str(item.id)))
        snapshot = _parameter_snapshot(ordered_parameters, budget)
        nodes: list[HypothesisNode] = []
        completed_stage_count = 0
        memory_bytes = 0
        resumed_from_id = None
        if resume_from is not None:
            if resume_from.checkpoint.parameter_snapshot_hash != snapshot.content_hash:
                raise ValueError("Resumed hypothesis run requires the same parameter snapshot")
            if tuple(item.revision_id for item in resume_from.graph.context_hypotheses) != tuple(
                item.revision_id for item in ordered_contexts
            ):
                raise ValueError("Resumed hypothesis run requires the same context hypotheses")
            if resume_from.graph.seed_ids != tuple(item.id for item in ordered_seeds):
                raise ValueError("Resumed hypothesis run requires the same branch seeds")
            nodes.extend(resume_from.graph.nodes)
            completed_stage_count = resume_from.checkpoint.completed_stage_count
            memory_bytes = resume_from.checkpoint.memory_bytes
            resumed_from_id = resume_from.id
        seed_ids = tuple(item.id for item in ordered_seeds)

        def snapshot_run(
            *,
            status: HypothesisRunStatus,
            ranks: tuple[HypothesisRank, ...],
            stage_diagnostics: tuple[str, ...],
            recorded_at: datetime,
            completed_at: datetime | None,
        ) -> HypothesisSearchRun:
            node_ids = tuple(item.id for item in nodes)
            context_ids = tuple(item.revision_id for item in ordered_contexts)
            return HypothesisSearchRun(
                run_id,
                HypothesisGraph(
                    graph_id,
                    tuple(nodes),
                    ordered_contexts,
                    seed_ids,
                    ranks,
                    snapshot,
                    Provenance(
                        "hypothesis-engine.aggregate",
                        provider.provider_id,
                        parent_ids=tuple(sorted({*node_ids, *context_ids, *seed_ids}, key=str)),
                        implementation_version=provider.provider_version,
                        parameters=ordered_parameters,
                        created_at=recorded_at,
                    ),
                    recorded_at,
                ),
                status,
                HypothesisCheckpoint(
                    completed_stage_count,
                    len(nodes),
                    memory_bytes,
                    snapshot.content_hash,
                ),
                resumed_from_id,
                tuple(sorted(set(stage_diagnostics))),
                started_at,
                completed_at,
            )

        status = HypothesisRunStatus.COMPLETED
        diagnostics: list[str] = []
        if checkpoint_sink is not None:
            # The first snapshot registers the attempt before any stage starts, so an
            # application that goes away mid-stage still leaves a trace of the run.
            try:
                checkpoint_sink(
                    snapshot_run(
                        status=HypothesisRunStatus.IN_PROGRESS,
                        ranks=(),
                        stage_diagnostics=(),
                        recorded_at=started_at,
                        completed_at=None,
                    )
                )
            except Exception as error:
                return snapshot_run(
                    status=HypothesisRunStatus.FAILED,
                    ranks=(),
                    stage_diagnostics=(f"checkpoint_failure:run_start:{type(error).__name__}",),
                    recorded_at=started_at,
                    completed_at=self._clock(),
                )
        cancel = cancellation_requested or (lambda: False)
        for stage_index in range(completed_stage_count, len(STAGE_ORDER)):
            stage = STAGE_ORDER[stage_index]
            if cancel():
                status = HypothesisRunStatus.CANCELLED
                diagnostics.append(f"cancelled_before:{stage.value}")
                break
            if self._monotonic() - started_tick >= budget.maximum_seconds:
                status = HypothesisRunStatus.BUDGET_EXHAUSTED
                diagnostics.append("time_budget_exhausted")
                break
            remaining = budget.maximum_candidates - len(nodes)
            if remaining <= 0:
                status = HypothesisRunStatus.BUDGET_EXHAUSTED
                diagnostics.append("candidate_budget_exhausted")
                break
            parents = tuple(
                item
                for item in nodes
                if item.status is HypothesisNodeStatus.ACTIVE
                and (stage_index == 0 or item.stage is STAGE_ORDER[stage_index - 1])
            )
            try:
                candidates = provider.generate(stage, parents, ordered_seeds, remaining)
            except Exception as error:
                status = HypothesisRunStatus.FAILED
                diagnostics.append(f"provider_failure:{stage.value}:{type(error).__name__}")
                break
            if len(candidates) > remaining:
                status = HypothesisRunStatus.FAILED
                diagnostics.append(f"provider_exceeded_candidate_budget:{stage.value}")
                break
            stage_nodes: list[HypothesisNode] = []
            for candidate in sorted(
                candidates,
                key=lambda item: (item.branch_key, str(item.draft.payload_ref_id)),
            ):
                if stage_index and not candidate.parent_ids:
                    raise ValueError("Non-root stage candidates require explicit parents")
                known_parent_ids = {item.id for item in parents}
                if not set(candidate.parent_ids).issubset(known_parent_ids):
                    raise ValueError("Stage candidate references a non-active parent")
                score, score_uncertainty = _aggregate(candidate.draft)
                reasons: tuple[HypothesisPruningReason, ...] = ()
                candidate_memory = candidate.draft.estimated_memory_bytes
                if memory_bytes + candidate_memory > budget.maximum_memory_bytes:
                    reasons = (
                        HypothesisPruningReason(
                            "memory_budget",
                            "Candidate retained as pruned metadata because the memory budget "
                            "is exhausted",
                        ),
                    )
                    status = HypothesisRunStatus.BUDGET_EXHAUSTED
                    diagnostics.append("memory_budget_exhausted")
                else:
                    memory_bytes += candidate_memory
                now = self._clock()
                seed_parents = tuple(
                    seed.id for seed in ordered_seeds if seed.branch_key == candidate.branch_key
                )
                parent_ids = tuple(sorted(candidate.parent_ids, key=str))
                provenance_parents = tuple(
                    sorted(
                        {
                            candidate.draft.payload_ref_id,
                            *parent_ids,
                            *seed_parents,
                        },
                        key=str,
                    )
                )
                stage_nodes.append(
                    HypothesisNode(
                        self._id_factory(),
                        stage,
                        candidate.branch_key,
                        parent_ids,
                        candidate.draft.payload_ref_id,
                        candidate.draft.method_id,
                        candidate.draft.method_version,
                        candidate.draft.parameters,
                        candidate.draft.score_components,
                        score,
                        score_uncertainty,
                        candidate.draft.confidence,
                        candidate.draft.uncertainty,
                        HypothesisNodeStatus.PRUNED if reasons else HypothesisNodeStatus.ACTIVE,
                        reasons,
                        Provenance(
                            f"hypothesis-engine.{stage.value}",
                            provider.provider_id,
                            parent_ids=provenance_parents,
                            implementation_version=provider.provider_version,
                            parameters=candidate.draft.parameters,
                            uncertainty=candidate.draft.uncertainty,
                            created_at=now,
                        ),
                        now,
                    )
                )
            stage_nodes = _prune_stage(stage_nodes, budget.maximum_active_per_stage)
            nodes.extend(stage_nodes)
            completed_stage_count = stage_index + 1
            if status is HypothesisRunStatus.BUDGET_EXHAUSTED:
                break
            if checkpoint_sink is not None:
                try:
                    checkpoint_sink(
                        snapshot_run(
                            status=HypothesisRunStatus.IN_PROGRESS,
                            ranks=(),
                            stage_diagnostics=(),
                            recorded_at=self._clock(),
                            completed_at=None,
                        )
                    )
                except Exception as error:
                    status = HypothesisRunStatus.FAILED
                    diagnostics.append(f"checkpoint_failure:{stage.value}:{type(error).__name__}")
                    break
        recorded_at = self._clock()
        return snapshot_run(
            status=status,
            ranks=_rank_active(nodes),
            stage_diagnostics=tuple(diagnostics),
            recorded_at=recorded_at,
            completed_at=recorded_at,
        )


def _parameter_snapshot(
    parameters: tuple[Parameter, ...], budget: HypothesisResourceBudget
) -> HypothesisParameterSnapshot:
    payload = {
        "parameters": [[item.name, item.value] for item in parameters],
        "budget": [
            budget.maximum_candidates,
            budget.maximum_active_per_stage,
            budget.maximum_seconds,
            budget.maximum_memory_bytes,
        ],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return HypothesisParameterSnapshot(
        hashlib.sha256(encoded.encode("utf-8")).hexdigest(), parameters, budget
    )


def _aggregate(draft: HypothesisCandidateDraft) -> tuple[float, float]:
    total_weight = sum(item.weight for item in draft.score_components)
    if total_weight <= 0.0:
        raise ValueError("Hypothesis ranking requires a positive component weight")
    score = sum(item.value * item.weight for item in draft.score_components) / total_weight
    uncertainty = (
        sum(item.uncertainty * item.weight for item in draft.score_components) / total_weight
    )
    return score, uncertainty


def _prune_stage(nodes: list[HypothesisNode], maximum_active: int) -> list[HypothesisNode]:
    available = [item for item in nodes if item.status is HypothesisNodeStatus.ACTIVE]
    ordered = sorted(available, key=lambda item: (-item.aggregate_score, str(item.id)))
    if len(ordered) <= maximum_active:
        return nodes
    cutoff = ordered[maximum_active - 1]
    keep_ids = {item.id for item in ordered[:maximum_active]}
    for item in ordered[maximum_active:]:
        if item.aggregate_score + item.aggregate_uncertainty >= (
            cutoff.aggregate_score - cutoff.aggregate_uncertainty
        ):
            keep_ids.add(item.id)
    result = []
    for item in nodes:
        if item.status is HypothesisNodeStatus.ACTIVE and item.id not in keep_ids:
            result.append(
                replace(
                    item,
                    status=HypothesisNodeStatus.PRUNED,
                    pruning_reasons=(
                        HypothesisPruningReason(
                            "below_uncertainty_band",
                            "Score interval does not overlap the retained cutoff interval",
                        ),
                    ),
                )
            )
        else:
            result.append(item)
    return result


def _rank_active(nodes: list[HypothesisNode]) -> tuple[HypothesisRank, ...]:
    active = sorted(
        (item for item in nodes if item.status is HypothesisNodeStatus.ACTIVE),
        key=lambda item: (-item.aggregate_score, str(item.id)),
    )
    return tuple(
        HypothesisRank(
            item.id,
            rank,
            item.aggregate_score,
            item.aggregate_uncertainty,
            tuple(component.name for component in item.score_components),
        )
        for rank, item in enumerate(active, start=1)
    )
