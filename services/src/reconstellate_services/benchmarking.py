"""Solver-neutral benchmark evaluation over frozen predictions and ground truth."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from math import acos, sqrt

from reconstellate_core.benchmarking import (
    BenchmarkCase,
    EvaluationMetricInput,
    EvaluationMetricResult,
    EvaluationRun,
    EvaluationRunStatus,
    NamedMetricValue,
    NeighbourPair,
    PredictedFragmentPose,
)
from reconstellate_core.comparison_validation import DistanceMetricSummary
from reconstellate_core.ground_truth import GroundTruthAssembly
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance


class BenchmarkEvaluationService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def evaluate(
        self,
        case: BenchmarkCase,
        ground_truth: GroundTruthAssembly,
        predictions: tuple[PredictedFragmentPose, ...],
        predicted_neighbours: tuple[NeighbourPair, ...],
        *,
        backend_id: str,
        backend_version: str,
        method_id: str,
        parameters: tuple[Parameter, ...] = (),
        runtime_seconds: float = 0.0,
        peak_memory_bytes: int | None = None,
        comparison_metrics: tuple[DistanceMetricSummary, ...] = (),
        additional_metrics: tuple[EvaluationMetricInput, ...] = (),
    ) -> EvaluationRun:
        if case.ground_truth_assembly_id != ground_truth.id:
            raise ValueError("Benchmark case references different ground truth")
        if method_id not in case.allowed_method_ids:
            raise ValueError("Evaluation method is not allowed by this benchmark case")
        truth_by_id = {item.fragment_id: item for item in ground_truth.fragments}
        prediction_by_id = {item.fragment_id: item for item in predictions}
        expected_ids = set(case.input_fragment_ids)
        if set(truth_by_id) != expected_ids or set(prediction_by_id) != expected_ids:
            raise ValueError("Ground truth and predictions must cover every benchmark input")
        for fragment_id in expected_ids:
            truth = truth_by_id[fragment_id].transform
            predicted = prediction_by_id[fragment_id].transform
            if (
                truth.source_frame_id != predicted.source_frame_id
                or truth.target_frame_id != predicted.target_frame_id
                or truth.target_frame_id != ground_truth.target_frame_id
            ):
                raise ValueError("Prediction and ground-truth frames must agree")

        now = self._clock()
        scope = tuple(sorted(expected_ids, key=str))
        metric_parents = tuple(sorted({case.id, ground_truth.id, *scope}, key=str))
        translation_errors = tuple(
            self._translation_error(
                prediction_by_id[item].transform.translation,
                truth_by_id[item].transform.translation,
            )
            for item in scope
        )
        rotation_errors = tuple(
            self._rotation_error(
                prediction_by_id[item].transform.rotation,
                truth_by_id[item].transform.rotation,
            )
            for item in scope
        )
        expected_neighbours = set(case.expected_neighbours)
        actual_neighbours = set(predicted_neighbours)
        true_positive = len(expected_neighbours & actual_neighbours)
        precision = (
            1.0
            if not actual_neighbours and not expected_neighbours
            else (0.0 if not actual_neighbours else true_positive / len(actual_neighbours))
        )
        recall = 1.0 if not expected_neighbours else true_positive / len(expected_neighbours)
        f1 = 0.0 if precision + recall == 0.0 else 2.0 * precision * recall / (precision + recall)
        metrics = [
            self._metric(
                "translation_rmse",
                "length",
                (NamedMetricValue("rmse", self._rmse(translation_errors)),),
                scope,
                metric_parents,
                now,
                ground_truth.length_unit.value,
            ),
            self._metric(
                "rotation_rmse",
                "angle",
                (NamedMetricValue("rmse", self._rmse(rotation_errors)),),
                scope,
                metric_parents,
                now,
                "radian",
            ),
            self._metric(
                "neighbour_consistency",
                "ratio",
                (
                    NamedMetricValue("f1", f1),
                    NamedMetricValue("precision", precision),
                    NamedMetricValue("recall", recall),
                ),
                scope,
                metric_parents,
                now,
                "ratio",
            ),
        ]
        for summary in comparison_metrics:
            if not set(summary.scope_ids).issubset(expected_ids):
                raise ValueError("Comparison metric scope is outside the benchmark case")
            metrics.append(
                self._metric(
                    summary.metric_id,
                    "comparison-distance",
                    (
                        NamedMetricValue("maximum", summary.maximum),
                        NamedMetricValue("mean", summary.mean),
                        NamedMetricValue("root_mean_square", summary.root_mean_square),
                        NamedMetricValue("sample_count", float(summary.sample_count)),
                    ),
                    summary.scope_ids,
                    tuple(sorted({case.id, ground_truth.id, *summary.scope_ids}, key=str)),
                    now,
                    summary.unit.value,
                    metric_version=summary.metric_version,
                )
            )
        for metric in additional_metrics:
            if not set(metric.scope_ids).issubset(expected_ids):
                raise ValueError("Additional metric scope is outside the benchmark case")
            metrics.append(
                self._metric(
                    metric.metric_id,
                    "domain",
                    metric.values,
                    metric.scope_ids,
                    tuple(sorted({case.id, ground_truth.id, *metric.scope_ids}, key=str)),
                    now,
                    metric.unit,
                    metric_version=metric.metric_version,
                )
            )
        ordered_predictions = tuple(sorted(predictions, key=lambda item: str(item.fragment_id)))
        ordered_neighbours = tuple(
            sorted(
                predicted_neighbours,
                key=lambda item: (str(item.first_fragment_id), str(item.second_fragment_id)),
            )
        )
        run_provenance = Provenance(
            method_id="benchmark.evaluate",
            implementation_id="reconstellate-benchmarking",
            implementation_version="1.0",
            parent_ids=tuple(
                sorted(
                    {
                        case.id,
                        ground_truth.id,
                        *(item.transform.id for item in ordered_predictions),
                    },
                    key=str,
                )
            ),
            parameters=tuple(sorted(parameters, key=lambda item: item.name)),
            created_at=now,
        )
        return EvaluationRun(
            id=self._id_factory(),
            case_id=case.id,
            backend_id=backend_id.strip(),
            backend_version=backend_version.strip(),
            method_id=method_id.strip(),
            parameters=tuple(sorted(parameters, key=lambda item: item.name)),
            predictions=ordered_predictions,
            predicted_neighbours=ordered_neighbours,
            status=EvaluationRunStatus.COMPLETED,
            metric_results=tuple(metrics),
            runtime_seconds=runtime_seconds,
            peak_memory_bytes=peak_memory_bytes,
            provenance=run_provenance,
            created_at=now,
        )

    def _metric(
        self,
        metric_id: str,
        method_suffix: str,
        values: tuple[NamedMetricValue, ...],
        scope_ids: tuple[EntityId, ...],
        parent_ids: tuple[EntityId, ...],
        created_at: datetime,
        unit: str,
        *,
        metric_version: str = "1.0",
    ) -> EvaluationMetricResult:
        return EvaluationMetricResult(
            id=self._id_factory(),
            metric_id=metric_id,
            metric_version=metric_version,
            values=tuple(sorted(values, key=lambda item: item.name)),
            unit=unit,
            scope_ids=tuple(sorted(scope_ids, key=str)),
            provenance=Provenance(
                method_id=f"benchmark.metric.{method_suffix}",
                implementation_id="reconstellate-benchmarking",
                implementation_version="1.0",
                parent_ids=parent_ids,
                parameters=(),
                created_at=created_at,
            ),
            created_at=created_at,
        )

    @staticmethod
    def _rotation_error(first, second) -> float:
        dot = abs(first.w * second.w + first.x * second.x + first.y * second.y + first.z * second.z)
        return 2.0 * acos(min(1.0, max(-1.0, dot)))

    @staticmethod
    def _translation_error(first, second) -> float:
        return sqrt(
            (first.x - second.x) ** 2 + (first.y - second.y) ** 2 + (first.z - second.z) ** 2
        )

    @staticmethod
    def _rmse(values: tuple[float, ...]) -> float:
        return sqrt(sum(value * value for value in values) / len(values))
