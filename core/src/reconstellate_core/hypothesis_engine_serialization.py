"""Canonical JSON mappings for staged hypothesis runs and their nodes.

A run maps to one object that lists its nodes, so storage can keep the run header
and the node payloads in separate tables and list runs without decoding candidate
graphs. Nodes carry payload references only: mesh and profile bytes stay external.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.archaeology_serialization import (
    archaeological_context_from_dict,
    archaeological_context_to_dict,
)
from reconstellate_core.hypothesis_engine import (
    HypothesisCheckpoint,
    HypothesisGraph,
    HypothesisNode,
    HypothesisNodeStatus,
    HypothesisParameterSnapshot,
    HypothesisPruningReason,
    HypothesisRank,
    HypothesisResourceBudget,
    HypothesisRunStatus,
    HypothesisScoreComponent,
    HypothesisSearchRun,
    HypothesisStage,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Uncertainty
from reconstellate_core.serialization import (
    provenance_from_dict,
    provenance_to_dict,
    uncertainty_from_dict,
    uncertainty_to_dict,
)

HYPOTHESIS_RUN_SERIALIZATION_VERSION = 1


def hypothesis_node_to_dict(node: HypothesisNode) -> dict[str, Any]:
    return {
        "schema_version": node.schema_version,
        "id": str(node.id),
        "stage": node.stage.value,
        "branch_key": node.branch_key,
        "parent_ids": [str(item) for item in node.parent_ids],
        "payload_ref_id": str(node.payload_ref_id),
        "method_id": node.method_id,
        "method_version": node.method_version,
        "parameters": [_parameter_to_dict(item) for item in node.parameters],
        "score_components": [
            {
                "name": item.name,
                "value": item.value,
                "weight": item.weight,
                "uncertainty": item.uncertainty,
            }
            for item in node.score_components
        ],
        "aggregate_score": node.aggregate_score,
        "aggregate_uncertainty": node.aggregate_uncertainty,
        "confidence": node.confidence,
        "uncertainty": uncertainty_to_dict(node.uncertainty),
        "status": node.status.value,
        "pruning_reasons": [
            {"code": item.code, "detail": item.detail} for item in node.pruning_reasons
        ],
        "provenance": provenance_to_dict(node.provenance),
        "created_at": node.created_at.isoformat(),
    }


def hypothesis_node_from_dict(payload: Mapping[str, Any]) -> HypothesisNode:
    uncertainty = uncertainty_from_dict(_mapping(payload, "uncertainty"))
    if not isinstance(uncertainty, Uncertainty):
        raise ValueError("Hypothesis node uncertainty must be a scalar uncertainty")
    return HypothesisNode(
        schema_version=_integer(payload, "schema_version"),
        id=_identifier(payload, "id"),
        stage=HypothesisStage(_text(payload, "stage")),
        branch_key=_text(payload, "branch_key"),
        parent_ids=_identifiers(payload, "parent_ids"),
        payload_ref_id=_identifier(payload, "payload_ref_id"),
        method_id=_text(payload, "method_id"),
        method_version=_text(payload, "method_version"),
        parameters=_parameters(payload, "parameters"),
        score_components=tuple(
            HypothesisScoreComponent(
                name=_text(item, "name"),
                value=_number(item, "value"),
                weight=_number(item, "weight"),
                uncertainty=_number(item, "uncertainty"),
            )
            for item in _mappings(payload, "score_components")
        ),
        aggregate_score=_number(payload, "aggregate_score"),
        aggregate_uncertainty=_number(payload, "aggregate_uncertainty"),
        confidence=_number(payload, "confidence"),
        uncertainty=uncertainty,
        status=HypothesisNodeStatus(_text(payload, "status")),
        pruning_reasons=tuple(
            HypothesisPruningReason(code=_text(item, "code"), detail=_text(item, "detail"))
            for item in _mappings(payload, "pruning_reasons")
        ),
        provenance=provenance_from_dict(_mapping(payload, "provenance")),
        created_at=_time(payload, "created_at"),
    )


def hypothesis_run_to_dict(run: HypothesisSearchRun) -> dict[str, Any]:
    graph = run.graph
    snapshot = graph.parameter_snapshot
    budget = snapshot.budget
    return {
        "serialization_version": HYPOTHESIS_RUN_SERIALIZATION_VERSION,
        "schema_version": run.schema_version,
        "id": str(run.id),
        "status": run.status.value,
        "checkpoint": {
            "completed_stage_count": run.checkpoint.completed_stage_count,
            "candidate_count": run.checkpoint.candidate_count,
            "memory_bytes": run.checkpoint.memory_bytes,
            "parameter_snapshot_hash": run.checkpoint.parameter_snapshot_hash,
        },
        "resumed_from_run_id": (
            None if run.resumed_from_run_id is None else str(run.resumed_from_run_id)
        ),
        "diagnostics": list(run.diagnostics),
        "started_at": run.started_at.isoformat(),
        "completed_at": None if run.completed_at is None else run.completed_at.isoformat(),
        "graph": {
            "schema_version": graph.schema_version,
            "id": str(graph.id),
            "context_hypotheses": [
                archaeological_context_to_dict(item) for item in graph.context_hypotheses
            ],
            "seed_ids": [str(item) for item in graph.seed_ids],
            "ranks": [
                {
                    "node_id": str(item.node_id),
                    "rank": item.rank,
                    "score": item.score,
                    "uncertainty": item.uncertainty,
                    "component_names": list(item.component_names),
                }
                for item in graph.ranks
            ],
            "parameter_snapshot": {
                "content_hash": snapshot.content_hash,
                "parameters": [_parameter_to_dict(item) for item in snapshot.parameters],
                "budget": {
                    "maximum_candidates": budget.maximum_candidates,
                    "maximum_active_per_stage": budget.maximum_active_per_stage,
                    "maximum_seconds": budget.maximum_seconds,
                    "maximum_memory_bytes": budget.maximum_memory_bytes,
                },
            },
            "provenance": provenance_to_dict(graph.provenance),
            "created_at": graph.created_at.isoformat(),
        },
        "nodes": [hypothesis_node_to_dict(node) for node in graph.nodes],
    }


def hypothesis_run_from_dict(payload: Mapping[str, Any]) -> HypothesisSearchRun:
    version = payload.get("serialization_version")
    if version != HYPOTHESIS_RUN_SERIALIZATION_VERSION:
        raise ValueError(f"Unsupported hypothesis-run serialization version: {version!r}")
    graph = _mapping(payload, "graph")
    checkpoint = _mapping(payload, "checkpoint")
    snapshot = _mapping(graph, "parameter_snapshot")
    budget = _mapping(snapshot, "budget")
    completed_at = payload.get("completed_at")
    if completed_at is not None and not isinstance(completed_at, str):
        raise ValueError("Hypothesis run completion must be a string or null")
    diagnostics = payload.get("diagnostics")
    if not isinstance(diagnostics, list) or not all(isinstance(item, str) for item in diagnostics):
        raise ValueError("Hypothesis run diagnostics must be a list of strings")
    return HypothesisSearchRun(
        schema_version=_integer(payload, "schema_version"),
        id=_identifier(payload, "id"),
        status=HypothesisRunStatus(_text(payload, "status")),
        checkpoint=HypothesisCheckpoint(
            completed_stage_count=_integer(checkpoint, "completed_stage_count"),
            candidate_count=_integer(checkpoint, "candidate_count"),
            memory_bytes=_integer(checkpoint, "memory_bytes"),
            parameter_snapshot_hash=_text(checkpoint, "parameter_snapshot_hash"),
        ),
        resumed_from_run_id=_optional_identifier(payload, "resumed_from_run_id"),
        diagnostics=tuple(diagnostics),
        started_at=_time(payload, "started_at"),
        completed_at=None if completed_at is None else datetime.fromisoformat(completed_at),
        graph=HypothesisGraph(
            schema_version=_integer(graph, "schema_version"),
            id=_identifier(graph, "id"),
            nodes=tuple(hypothesis_node_from_dict(item) for item in _mappings(payload, "nodes")),
            context_hypotheses=tuple(
                archaeological_context_from_dict(item)
                for item in _mappings(graph, "context_hypotheses")
            ),
            seed_ids=_identifiers(graph, "seed_ids"),
            ranks=tuple(
                HypothesisRank(
                    node_id=_identifier(item, "node_id"),
                    rank=_integer(item, "rank"),
                    score=_number(item, "score"),
                    uncertainty=_number(item, "uncertainty"),
                    component_names=_strings(item, "component_names"),
                )
                for item in _mappings(graph, "ranks")
            ),
            parameter_snapshot=HypothesisParameterSnapshot(
                content_hash=_text(snapshot, "content_hash"),
                parameters=_parameters(snapshot, "parameters"),
                budget=HypothesisResourceBudget(
                    maximum_candidates=_integer(budget, "maximum_candidates"),
                    maximum_active_per_stage=_integer(budget, "maximum_active_per_stage"),
                    maximum_seconds=_number(budget, "maximum_seconds"),
                    maximum_memory_bytes=_integer(budget, "maximum_memory_bytes"),
                ),
            ),
            provenance=provenance_from_dict(_mapping(graph, "provenance")),
            created_at=_time(graph, "created_at"),
        ),
    )


def _parameter_to_dict(parameter: Parameter) -> dict[str, Any]:
    return {"name": parameter.name, "value": parameter.value}


def _parameters(payload: Mapping[str, Any], name: str) -> tuple[Parameter, ...]:
    return tuple(
        Parameter(name=_text(item, "name"), value=item.get("value"))
        for item in _mappings(payload, name)
    )


def _mapping(payload: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    value = payload.get(name)
    if not isinstance(value, Mapping):
        raise ValueError(f"Hypothesis {name.replace('_', ' ')} must be an object")
    return value


def _mappings(payload: Mapping[str, Any], name: str) -> list[Mapping[str, Any]]:
    value = payload.get(name)
    if not isinstance(value, list):
        raise ValueError(f"Hypothesis {name.replace('_', ' ')} must be a list")
    return [_mapping({name: item}, name) for item in value]


def _strings(payload: Mapping[str, Any], name: str) -> tuple[str, ...]:
    value = payload.get(name)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"Hypothesis {name.replace('_', ' ')} must be a list of strings")
    return tuple(value)


def _text(payload: Mapping[str, Any], name: str) -> str:
    value = payload.get(name)
    if not isinstance(value, str):
        raise ValueError(f"Hypothesis {name.replace('_', ' ')} must be a string")
    return value


def _number(payload: Mapping[str, Any], name: str) -> float:
    value = payload.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"Hypothesis {name.replace('_', ' ')} must be a number")
    return float(value)


def _integer(payload: Mapping[str, Any], name: str) -> int:
    value = payload.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Hypothesis {name.replace('_', ' ')} must be an integer")
    return value


def _identifier(payload: Mapping[str, Any], name: str) -> EntityId:
    return EntityId(_text(payload, name))


def _optional_identifier(payload: Mapping[str, Any], name: str) -> EntityId | None:
    value = payload.get(name)
    if value is None:
        return None
    return EntityId(_text(payload, name))


def _identifiers(payload: Mapping[str, Any], name: str) -> tuple[EntityId, ...]:
    return tuple(EntityId(item) for item in _strings(payload, name))


def _time(payload: Mapping[str, Any], name: str) -> datetime:
    return datetime.fromisoformat(_text(payload, name))
