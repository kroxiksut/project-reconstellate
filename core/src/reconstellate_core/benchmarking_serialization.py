"""JSON-compatible serialization for benchmarking schema v1."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

from reconstellate_core.benchmarking import (
    BenchmarkCase,
    EvaluationMetricResult,
    EvaluationRun,
    EvaluationRunStatus,
    NamedMetricValue,
    NeighbourPair,
    PredictedFragmentPose,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter
from reconstellate_core.serialization import (
    provenance_from_dict,
    provenance_to_dict,
    transform3d_from_dict,
    transform3d_to_dict,
)


def benchmark_case_to_dict(value: BenchmarkCase) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "name": value.name,
        "input_fragment_ids": [str(item) for item in value.input_fragment_ids],
        "ground_truth_assembly_id": str(value.ground_truth_assembly_id),
        "expected_neighbours": [_pair_to_dict(item) for item in value.expected_neighbours],
        "allowed_method_ids": list(value.allowed_method_ids),
        "dataset_parameters": [_parameter_to_dict(item) for item in value.dataset_parameters],
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def benchmark_case_from_dict(payload: Mapping[str, Any]) -> BenchmarkCase:
    return BenchmarkCase(
        id=EntityId(_string(payload, "id")),
        name=_string(payload, "name"),
        input_fragment_ids=tuple(
            EntityId(item) for item in _strings(payload, "input_fragment_ids")
        ),
        ground_truth_assembly_id=EntityId(_string(payload, "ground_truth_assembly_id")),
        expected_neighbours=tuple(
            _pair_from_dict(item) for item in _mappings(payload, "expected_neighbours")
        ),
        allowed_method_ids=_strings(payload, "allowed_method_ids"),
        dataset_parameters=tuple(
            _parameter_from_dict(item) for item in _mappings(payload, "dataset_parameters")
        ),
        provenance=provenance_from_dict(_mapping(payload, "provenance")),
        created_at=datetime.fromisoformat(_string(payload, "created_at")),
        schema_version=_integer(payload, "schema_version"),
    )


def evaluation_metric_to_dict(value: EvaluationMetricResult) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "metric_id": value.metric_id,
        "metric_version": value.metric_version,
        "values": [{"name": item.name, "value": item.value} for item in value.values],
        "unit": value.unit,
        "scope_ids": [str(item) for item in value.scope_ids],
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def evaluation_metric_from_dict(payload: Mapping[str, Any]) -> EvaluationMetricResult:
    return EvaluationMetricResult(
        id=EntityId(_string(payload, "id")),
        metric_id=_string(payload, "metric_id"),
        metric_version=_string(payload, "metric_version"),
        values=tuple(
            NamedMetricValue(_string(item, "name"), _number(item, "value"))
            for item in _mappings(payload, "values")
        ),
        unit=_string(payload, "unit"),
        scope_ids=tuple(EntityId(item) for item in _strings(payload, "scope_ids")),
        provenance=provenance_from_dict(_mapping(payload, "provenance")),
        created_at=datetime.fromisoformat(_string(payload, "created_at")),
        schema_version=_integer(payload, "schema_version"),
    )


def evaluation_run_to_dict(value: EvaluationRun) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "case_id": str(value.case_id),
        "backend_id": value.backend_id,
        "backend_version": value.backend_version,
        "method_id": value.method_id,
        "parameters": [_parameter_to_dict(item) for item in value.parameters],
        "predictions": [
            {"fragment_id": str(item.fragment_id), "transform": transform3d_to_dict(item.transform)}
            for item in value.predictions
        ],
        "predicted_neighbours": [_pair_to_dict(item) for item in value.predicted_neighbours],
        "status": value.status.value,
        "metric_results": [evaluation_metric_to_dict(item) for item in value.metric_results],
        "runtime_seconds": value.runtime_seconds,
        "peak_memory_bytes": value.peak_memory_bytes,
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
        "diagnostics": value.diagnostics,
    }


def evaluation_run_from_dict(payload: Mapping[str, Any]) -> EvaluationRun:
    predictions = tuple(
        PredictedFragmentPose(
            EntityId(_string(item, "fragment_id")),
            transform3d_from_dict(_mapping(item, "transform")),
        )
        for item in _mappings(payload, "predictions")
    )
    return EvaluationRun(
        id=EntityId(_string(payload, "id")),
        case_id=EntityId(_string(payload, "case_id")),
        backend_id=_string(payload, "backend_id"),
        backend_version=_string(payload, "backend_version"),
        method_id=_string(payload, "method_id"),
        parameters=tuple(_parameter_from_dict(item) for item in _mappings(payload, "parameters")),
        predictions=predictions,
        predicted_neighbours=tuple(
            _pair_from_dict(item) for item in _mappings(payload, "predicted_neighbours")
        ),
        status=EvaluationRunStatus(_string(payload, "status")),
        metric_results=tuple(
            evaluation_metric_from_dict(item) for item in _mappings(payload, "metric_results")
        ),
        runtime_seconds=_number(payload, "runtime_seconds"),
        peak_memory_bytes=_optional_integer(payload, "peak_memory_bytes"),
        provenance=provenance_from_dict(_mapping(payload, "provenance")),
        created_at=datetime.fromisoformat(_string(payload, "created_at")),
        diagnostics=_optional_string(payload, "diagnostics"),
        schema_version=_integer(payload, "schema_version"),
    )


def _pair_to_dict(value: NeighbourPair) -> dict[str, str]:
    return {
        "first_fragment_id": str(value.first_fragment_id),
        "second_fragment_id": str(value.second_fragment_id),
    }


def _pair_from_dict(payload: Mapping[str, Any]) -> NeighbourPair:
    return NeighbourPair(
        EntityId(_string(payload, "first_fragment_id")),
        EntityId(_string(payload, "second_fragment_id")),
    )


def _parameter_to_dict(value: Parameter) -> dict[str, Any]:
    return {"name": value.name, "value": value.value}


def _parameter_from_dict(payload: Mapping[str, Any]) -> Parameter:
    value = cast(str | int | float | bool | None, payload.get("value"))
    return Parameter(_string(payload, "name"), value)


def _mapping(payload: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = payload.get(key)
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be an object")
    return cast(Mapping[str, Any], value)


def _mappings(payload: Mapping[str, Any], key: str) -> tuple[Mapping[str, Any], ...]:
    value = payload.get(key)
    if not isinstance(value, list) or any(not isinstance(item, Mapping) for item in value):
        raise ValueError(f"{key} must be a list of objects")
    return tuple(cast(Mapping[str, Any], item) for item in value)


def _string(payload: Mapping[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def _optional_string(payload: Mapping[str, Any], key: str) -> str | None:
    value = payload.get(key)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{key} must be a string or null")
    return value


def _strings(payload: Mapping[str, Any], key: str) -> tuple[str, ...]:
    value = payload.get(key)
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"{key} must be a list of strings")
    return tuple(value)


def _integer(payload: Mapping[str, Any], key: str) -> int:
    value = payload.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{key} must be an integer")
    return value


def _optional_integer(payload: Mapping[str, Any], key: str) -> int | None:
    value = payload.get(key)
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise ValueError(f"{key} must be an integer or null")
    return value


def _number(payload: Mapping[str, Any], key: str) -> float:
    value = payload.get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{key} must be numeric")
    return float(value)
