"""Versioned solver-neutral benchmark case, run and metric contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry3d import Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance

BENCHMARK_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class NeighbourPair:
    first_fragment_id: EntityId
    second_fragment_id: EntityId

    def __post_init__(self) -> None:
        if str(self.first_fragment_id) >= str(self.second_fragment_id):
            raise ValueError("Neighbour pair ids must use canonical ascending order")


@dataclass(frozen=True, slots=True)
class BenchmarkCase:
    id: EntityId
    name: str
    input_fragment_ids: tuple[EntityId, ...]
    ground_truth_assembly_id: EntityId
    expected_neighbours: tuple[NeighbourPair, ...]
    allowed_method_ids: tuple[str, ...]
    dataset_parameters: tuple[Parameter, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = BENCHMARK_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "BenchmarkCase")
        _validate_text(self.name, "Benchmark case name")
        if (
            self.input_fragment_ids != tuple(sorted(set(self.input_fragment_ids), key=str))
            or not self.input_fragment_ids
        ):
            raise ValueError("Benchmark inputs must be non-empty, unique and deterministic")
        if self.ground_truth_assembly_id not in self.provenance.parent_ids:
            raise ValueError("Benchmark case provenance must include ground truth")
        pairs = tuple(
            (item.first_fragment_id, item.second_fragment_id) for item in self.expected_neighbours
        )
        if pairs != tuple(sorted(set(pairs), key=lambda item: (str(item[0]), str(item[1])))):
            raise ValueError("Expected neighbours must be unique and deterministic")
        if any(item not in set(self.input_fragment_ids) for pair in pairs for item in pair):
            raise ValueError("Expected neighbours must reference benchmark inputs")
        if self.allowed_method_ids != tuple(sorted(set(self.allowed_method_ids))):
            raise ValueError("Allowed methods must be unique and deterministic")
        if not self.allowed_method_ids:
            raise ValueError("Benchmark case requires at least one allowed method")
        names = tuple(item.name for item in self.dataset_parameters)
        if names != tuple(sorted(names)) or len(names) != len(set(names)):
            raise ValueError("Dataset parameters must be unique and deterministic")
        _validate_time(self.created_at, "Benchmark case")


@dataclass(frozen=True, slots=True)
class PredictedFragmentPose:
    fragment_id: EntityId
    transform: Transform3D


@dataclass(frozen=True, slots=True)
class NamedMetricValue:
    name: str
    value: float

    def __post_init__(self) -> None:
        _validate_text(self.name, "Metric value name")
        if not isfinite(self.value):
            raise ValueError("Metric value must be finite")


@dataclass(frozen=True, slots=True)
class EvaluationMetricInput:
    metric_id: str
    metric_version: str
    values: tuple[NamedMetricValue, ...]
    unit: str
    scope_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        _validate_text(self.metric_id, "Metric input id")
        _validate_text(self.metric_version, "Metric input version")
        _validate_text(self.unit, "Metric input unit")
        names = tuple(item.name for item in self.values)
        if names != tuple(sorted(names)) or len(names) != len(set(names)) or not names:
            raise ValueError("Metric input values must be non-empty, unique and deterministic")
        if self.scope_ids != tuple(sorted(set(self.scope_ids), key=str)):
            raise ValueError("Metric input scope must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class EvaluationMetricResult:
    id: EntityId
    metric_id: str
    metric_version: str
    values: tuple[NamedMetricValue, ...]
    unit: str
    scope_ids: tuple[EntityId, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = BENCHMARK_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "EvaluationMetricResult")
        _validate_text(self.metric_id, "Metric id")
        _validate_text(self.metric_version, "Metric version")
        _validate_text(self.unit, "Metric unit")
        names = tuple(item.name for item in self.values)
        if names != tuple(sorted(names)) or len(names) != len(set(names)) or not names:
            raise ValueError("Metric values must be non-empty, unique and deterministic")
        if self.scope_ids != tuple(sorted(set(self.scope_ids), key=str)):
            raise ValueError("Metric scope must be unique and deterministic")
        if not set(self.scope_ids).issubset(self.provenance.parent_ids):
            raise ValueError("Metric provenance must include its scope")
        _validate_time(self.created_at, "Evaluation metric")


class EvaluationRunStatus(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class EvaluationRun:
    id: EntityId
    case_id: EntityId
    backend_id: str
    backend_version: str
    method_id: str
    parameters: tuple[Parameter, ...]
    predictions: tuple[PredictedFragmentPose, ...]
    predicted_neighbours: tuple[NeighbourPair, ...]
    status: EvaluationRunStatus
    metric_results: tuple[EvaluationMetricResult, ...]
    runtime_seconds: float
    peak_memory_bytes: int | None
    provenance: Provenance
    created_at: datetime
    diagnostics: str | None = None
    schema_version: int = BENCHMARK_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "EvaluationRun")
        for value, label in (
            (self.backend_id, "Evaluation backend id"),
            (self.backend_version, "Evaluation backend version"),
            (self.method_id, "Evaluation method id"),
        ):
            _validate_text(value, label)
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(names)) or len(names) != len(set(names)):
            raise ValueError("Evaluation parameters must be unique and deterministic")
        prediction_ids = tuple(item.fragment_id for item in self.predictions)
        if prediction_ids != tuple(sorted(set(prediction_ids), key=str)):
            raise ValueError("Predictions must be unique and deterministic")
        neighbour_keys = tuple(
            (item.first_fragment_id, item.second_fragment_id) for item in self.predicted_neighbours
        )
        if neighbour_keys != tuple(
            sorted(set(neighbour_keys), key=lambda item: (str(item[0]), str(item[1])))
        ):
            raise ValueError("Predicted neighbours must be unique and deterministic")
        if not isfinite(self.runtime_seconds) or self.runtime_seconds < 0.0:
            raise ValueError("Evaluation runtime must be finite and non-negative")
        if self.peak_memory_bytes is not None and self.peak_memory_bytes < 0:
            raise ValueError("Evaluation peak memory cannot be negative")
        if self.status is EvaluationRunStatus.COMPLETED:
            if not self.metric_results or self.diagnostics is not None:
                raise ValueError("Completed evaluation requires metrics and no diagnostics")
        elif self.metric_results or self.diagnostics is None:
            raise ValueError("Failed/cancelled evaluation requires diagnostics and no metrics")
        if self.case_id not in self.provenance.parent_ids:
            raise ValueError("Evaluation provenance must include the benchmark case")
        _validate_time(self.created_at, "Evaluation run")


def _validate_schema(version: int, label: str) -> None:
    if version != BENCHMARK_SCHEMA_VERSION:
        raise ValueError(f"Unsupported {label} schema version: {version}")


def _validate_text(value: str, label: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be non-empty and trimmed")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
