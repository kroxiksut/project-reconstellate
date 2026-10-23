"""Deterministic synthetic surface generation and benchmark measurement services."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from math import acos, cos, isclose, pi, sin, sqrt
from random import Random

from reconstellate_core.benchmarking import (
    EvaluationMetricInput,
    NamedMetricValue,
)
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import ProfileHeightDirection, ProfileInterval
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.synthetic_benchmarking import (
    AngularRange,
    AxisErrorMetrics,
    AxisLine3D,
    BasePlaneErrorMetrics,
    ControlledSurfaceScenario,
    Plane3D,
    ProfileErrorMetrics,
    ProfilePlacementMetrics,
    ProfilePlacementPrediction,
    RadialProfileSample,
    SyntheticHoleMask,
    SyntheticSurfaceDefinition,
    SyntheticSurfaceFixture,
    UnitVector3D,
)
from reconstellate_core.units import LengthUnit


class SyntheticSurfaceBenchmarkService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_controlled_definition(
        self,
        scenario: ControlledSurfaceScenario,
        *,
        source_template_id: EntityId,
        angular_sample_count: int = 24,
        radial_noise_amplitude: float = 0.0,
        noise_seed: int = 0,
        holes: SyntheticHoleMask = SyntheticHoleMask(),
        length_unit: LengthUnit = LengthUnit.MILLIMETRE,
    ) -> SyntheticSurfaceDefinition:
        samples = self._scenario_samples(scenario)
        span = pi / 8.0 if scenario is ControlledSurfaceScenario.SHORT_ARC else 2.0 * pi
        definition_id = self._id_factory()
        parameters = (
            Parameter("angular_sample_count", angular_sample_count),
            Parameter("noise_seed", noise_seed),
            Parameter("radial_noise_amplitude", radial_noise_amplitude),
            Parameter("scenario", scenario.value),
        )
        now = self._clock()
        return SyntheticSurfaceDefinition(
            id=definition_id,
            source_template_id=source_template_id,
            scenario=scenario,
            axis=AxisLine3D(Point3D(0.0, 0.0, 0.0), UnitVector3D(0.0, 0.0, 1.0)),
            base_plane=Plane3D(Point3D(0.0, 0.0, 0.0), UnitVector3D(0.0, 0.0, 1.0)),
            profile_samples=samples,
            angular_start_radians=0.0,
            angular_span_radians=span,
            angular_sample_count=angular_sample_count,
            radial_noise_amplitude=radial_noise_amplitude,
            noise_seed=noise_seed,
            holes=holes,
            length_unit=length_unit,
            ambiguity_expected=scenario
            in {
                ControlledSurfaceScenario.SHORT_ARC,
                ControlledSurfaceScenario.WEAK_CURVATURE,
                ControlledSurfaceScenario.FLAT_BASE,
            },
            provenance=Provenance(
                method_id="benchmark.synthetic-surface-definition",
                implementation_id="reconstellate-synthetic-benchmarking",
                implementation_version="1.0",
                parent_ids=(source_template_id,),
                parameters=parameters,
                created_at=now,
            ),
            created_at=now,
        )

    def generate(self, definition: SyntheticSurfaceDefinition) -> SyntheticSurfaceFixture:
        first_basis, second_basis = self._radial_basis(definition.axis.direction)
        random = Random(definition.noise_seed)
        outer_points = []
        inner_points = []
        keys = []
        full_circle = isclose(definition.angular_span_radians, 2.0 * pi)
        denominator = (
            definition.angular_sample_count if full_circle else definition.angular_sample_count - 1
        )
        for height_index, sample in enumerate(definition.profile_samples):
            if height_index in definition.holes.missing_height_indices:
                continue
            for angular_index in range(definition.angular_sample_count):
                angle = (
                    definition.angular_start_radians
                    + definition.angular_span_radians * angular_index / denominator
                )
                if self._in_hole(angle, definition.holes.missing_angular_ranges):
                    continue
                radial_noise = random.uniform(
                    -definition.radial_noise_amplitude,
                    definition.radial_noise_amplitude,
                )
                outer_points.append(
                    self._surface_point(
                        definition.axis,
                        first_basis,
                        second_basis,
                        sample.height,
                        sample.outer_radius + radial_noise,
                        angle,
                    )
                )
                inner_points.append(
                    self._surface_point(
                        definition.axis,
                        first_basis,
                        second_basis,
                        sample.height,
                        sample.inner_radius + radial_noise,
                        angle,
                    )
                )
                keys.append((height_index, angular_index))
        return SyntheticSurfaceFixture(
            definition,
            tuple(outer_points),
            tuple(inner_points),
            tuple(keys),
        )

    @staticmethod
    def axis_errors(
        expected: AxisLine3D,
        predicted: AxisLine3D,
        unit: LengthUnit,
    ) -> AxisErrorMetrics:
        dot = abs(SyntheticSurfaceBenchmarkService._dot(expected.direction, predicted.direction))
        angular = acos(min(1.0, max(-1.0, dot)))
        delta = Point3D(
            predicted.origin.x - expected.origin.x,
            predicted.origin.y - expected.origin.y,
            predicted.origin.z - expected.origin.z,
        )
        axial = (
            delta.x * expected.direction.x
            + delta.y * expected.direction.y
            + delta.z * expected.direction.z
        )
        offset = sqrt(
            max(
                0.0,
                delta.x * delta.x + delta.y * delta.y + delta.z * delta.z - axial * axial,
            )
        )
        return AxisErrorMetrics(angular, offset, unit)

    @staticmethod
    def base_plane_errors(
        expected: Plane3D,
        predicted: Plane3D,
        unit: LengthUnit,
    ) -> BasePlaneErrorMetrics:
        dot = abs(SyntheticSurfaceBenchmarkService._dot(expected.normal, predicted.normal))
        angular = acos(min(1.0, max(-1.0, dot)))
        delta = Point3D(
            predicted.origin.x - expected.origin.x,
            predicted.origin.y - expected.origin.y,
            predicted.origin.z - expected.origin.z,
        )
        offset = abs(
            delta.x * expected.normal.x + delta.y * expected.normal.y + delta.z * expected.normal.z
        )
        return BasePlaneErrorMetrics(angular, offset, unit)

    @classmethod
    def profile_errors(
        cls,
        expected: tuple[RadialProfileSample, ...],
        predicted: tuple[RadialProfileSample, ...],
        unit: LengthUnit,
    ) -> ProfileErrorMetrics:
        if len(expected) < 2 or len(predicted) < 2:
            raise ValueError("Profile error metrics require at least two samples per profile")
        cls._validate_profile_order(expected)
        cls._validate_profile_order(predicted)
        if expected[0].height < predicted[0].height or expected[-1].height > predicted[-1].height:
            raise ValueError("Predicted profile does not cover the expected height interval")
        predicted_at_expected = tuple(
            cls._interpolate_profile(predicted, item.height) for item in expected
        )
        outer = tuple(
            actual.outer_radius - truth.outer_radius
            for truth, actual in zip(expected, predicted_at_expected, strict=True)
        )
        inner = tuple(
            actual.inner_radius - truth.inner_radius
            for truth, actual in zip(expected, predicted_at_expected, strict=True)
        )
        thickness = tuple(
            actual.thickness - truth.thickness
            for truth, actual in zip(expected, predicted_at_expected, strict=True)
        )
        section = (*outer, *inner)
        return ProfileErrorMetrics(
            section_curve_root_mean_square=cls._rmse(section),
            outer_root_mean_square=cls._rmse(outer),
            inner_root_mean_square=cls._rmse(inner),
            thickness_root_mean_square=cls._rmse(thickness),
            sample_count=len(expected),
            unit=unit,
        )

    @staticmethod
    def placement_metrics(
        expected_interval: ProfileInterval,
        expected_direction: ProfileHeightDirection,
        predictions: tuple[ProfilePlacementPrediction, ...],
        *,
        top_n: int,
        interval_iou_threshold: float = 0.8,
    ) -> ProfilePlacementMetrics:
        if top_n < 1:
            raise ValueError("Placement metric top-N must be positive")
        if not 0.0 <= interval_iou_threshold <= 1.0:
            raise ValueError("Placement interval IoU threshold must be between zero and one")
        ranks = tuple(item.rank for item in predictions)
        if ranks != tuple(range(1, len(predictions) + 1)):
            raise ValueError("Placement predictions must have contiguous rank order")
        selected = predictions[:top_n]
        ious = tuple(
            SyntheticSurfaceBenchmarkService._interval_iou(
                expected_interval, item.reference_interval
            )
            for item in selected
        )
        interval_correct = any(value >= interval_iou_threshold for value in ious)
        direction_correct = any(item.height_direction is expected_direction for item in selected)
        joint = any(
            iou >= interval_iou_threshold and item.height_direction is expected_direction
            for item, iou in zip(selected, ious, strict=True)
        )
        return ProfilePlacementMetrics(
            evaluated_top_n=top_n,
            correct_interval_in_top_n=interval_correct,
            correct_direction_in_top_n=direction_correct,
            joint_recall_at_n=float(joint),
            best_interval_iou=max(ious, default=0.0),
        )

    @staticmethod
    def metric_inputs(
        scope_ids: tuple[EntityId, ...],
        *,
        axis: AxisErrorMetrics | None = None,
        base_plane: BasePlaneErrorMetrics | None = None,
        profile: ProfileErrorMetrics | None = None,
        placement: ProfilePlacementMetrics | None = None,
    ) -> tuple[EvaluationMetricInput, ...]:
        scope = tuple(sorted(set(scope_ids), key=str))
        if not scope:
            raise ValueError("Synthetic benchmark metric scope cannot be empty")
        values = []
        if axis is not None:
            values.extend(
                (
                    EvaluationMetricInput(
                        "axis_angular_error",
                        "1.0",
                        (NamedMetricValue("error", axis.angular_error_radians),),
                        "radian",
                        scope,
                    ),
                    EvaluationMetricInput(
                        "axis_offset_error",
                        "1.0",
                        (NamedMetricValue("error", axis.offset_error),),
                        axis.unit.value,
                        scope,
                    ),
                )
            )
        if base_plane is not None:
            values.extend(
                (
                    EvaluationMetricInput(
                        "base_plane_angular_error",
                        "1.0",
                        (NamedMetricValue("error", base_plane.angular_error_radians),),
                        "radian",
                        scope,
                    ),
                    EvaluationMetricInput(
                        "base_plane_offset_error",
                        "1.0",
                        (NamedMetricValue("error", base_plane.offset_error),),
                        base_plane.unit.value,
                        scope,
                    ),
                )
            )
        if profile is not None:
            values.append(
                EvaluationMetricInput(
                    "section_profile_errors",
                    "1.0",
                    (
                        NamedMetricValue("inner_rmse", profile.inner_root_mean_square),
                        NamedMetricValue("outer_rmse", profile.outer_root_mean_square),
                        NamedMetricValue(
                            "section_curve_rmse", profile.section_curve_root_mean_square
                        ),
                        NamedMetricValue("thickness_rmse", profile.thickness_root_mean_square),
                    ),
                    profile.unit.value,
                    scope,
                )
            )
        if placement is not None:
            values.append(
                EvaluationMetricInput(
                    "profile_placement_recall",
                    "1.0",
                    (
                        NamedMetricValue("best_interval_iou", placement.best_interval_iou),
                        NamedMetricValue(
                            "correct_direction",
                            float(placement.correct_direction_in_top_n),
                        ),
                        NamedMetricValue(
                            "correct_interval",
                            float(placement.correct_interval_in_top_n),
                        ),
                        NamedMetricValue("joint_recall_at_n", placement.joint_recall_at_n),
                        NamedMetricValue("top_n", float(placement.evaluated_top_n)),
                    ),
                    "ratio",
                    scope,
                )
            )
        if not values:
            raise ValueError("At least one synthetic benchmark metric is required")
        return tuple(values)

    @staticmethod
    def _scenario_samples(
        scenario: ControlledSurfaceScenario,
    ) -> tuple[RadialProfileSample, ...]:
        heights = (0.0, 2.0, 4.0, 6.0, 8.0)
        if scenario is ControlledSurfaceScenario.SHORT_ARC:
            outer, thickness = (10.0, 10.8, 11.7, 12.5, 13.0), (1.0,) * 5
        elif scenario is ControlledSurfaceScenario.WEAK_CURVATURE:
            outer, thickness = (10.0, 10.01, 10.02, 10.03, 10.04), (1.0,) * 5
        elif scenario is ControlledSurfaceScenario.FLAT_BASE:
            outer, thickness = (12.0, 12.0, 11.8, 11.2, 10.5), (1.2,) * 5
        elif scenario is ControlledSurfaceScenario.RING_BASE:
            outer, thickness = (13.0, 13.5, 12.0, 11.0, 10.0), (1.3, 1.3, 1.1, 1.0, 1.0)
        elif scenario is ControlledSurfaceScenario.THICKENED_RIM:
            outer, thickness = (10.0, 10.5, 11.0, 11.5, 12.0), (1.0, 1.0, 1.0, 1.3, 2.0)
        else:
            outer, thickness = (10.0, 10.7, 11.3, 11.7, 12.0), (1.0, 1.8, 1.1, 2.0, 1.2)
        return tuple(
            RadialProfileSample(height, radius, radius - wall)
            for height, radius, wall in zip(heights, outer, thickness, strict=True)
        )

    @staticmethod
    def _radial_basis(direction: UnitVector3D) -> tuple[UnitVector3D, UnitVector3D]:
        helper = (
            UnitVector3D(1.0, 0.0, 0.0) if abs(direction.x) < 0.9 else UnitVector3D(0.0, 1.0, 0.0)
        )
        first = SyntheticSurfaceBenchmarkService._normalised_cross(direction, helper)
        second = SyntheticSurfaceBenchmarkService._normalised_cross(direction, first)
        return first, second

    @staticmethod
    def _normalised_cross(first: UnitVector3D, second: UnitVector3D) -> UnitVector3D:
        x = first.y * second.z - first.z * second.y
        y = first.z * second.x - first.x * second.z
        z = first.x * second.y - first.y * second.x
        norm = sqrt(x * x + y * y + z * z)
        return UnitVector3D(x / norm, y / norm, z / norm)

    @staticmethod
    def _surface_point(
        axis: AxisLine3D,
        first_basis: UnitVector3D,
        second_basis: UnitVector3D,
        height: float,
        radius: float,
        angle: float,
    ) -> Point3D:
        radial_x = cos(angle) * first_basis.x + sin(angle) * second_basis.x
        radial_y = cos(angle) * first_basis.y + sin(angle) * second_basis.y
        radial_z = cos(angle) * first_basis.z + sin(angle) * second_basis.z
        return Point3D(
            axis.origin.x + height * axis.direction.x + radius * radial_x,
            axis.origin.y + height * axis.direction.y + radius * radial_y,
            axis.origin.z + height * axis.direction.z + radius * radial_z,
        )

    @staticmethod
    def _in_hole(angle: float, ranges: tuple[AngularRange, ...]) -> bool:
        return any(item.start_radians <= angle <= item.end_radians for item in ranges)

    @staticmethod
    def _dot(first: UnitVector3D, second: UnitVector3D) -> float:
        return first.x * second.x + first.y * second.y + first.z * second.z

    @staticmethod
    def _validate_profile_order(samples: tuple[RadialProfileSample, ...]) -> None:
        heights = tuple(item.height for item in samples)
        if heights != tuple(sorted(set(heights))):
            raise ValueError("Profile samples must have unique ascending heights")

    @staticmethod
    def _interpolate_profile(
        samples: tuple[RadialProfileSample, ...], height: float
    ) -> RadialProfileSample:
        for sample in samples:
            if sample.height == height:
                return sample
        for start, end in zip(samples, samples[1:]):
            if start.height <= height <= end.height:
                ratio = (height - start.height) / (end.height - start.height)
                return RadialProfileSample(
                    height,
                    start.outer_radius + ratio * (end.outer_radius - start.outer_radius),
                    start.inner_radius + ratio * (end.inner_radius - start.inner_radius),
                )
        raise ValueError("Profile interpolation height is outside the sampled interval")

    @staticmethod
    def _rmse(values: tuple[float, ...]) -> float:
        return sqrt(sum(value * value for value in values) / len(values))

    @staticmethod
    def _interval_iou(first: ProfileInterval, second: ProfileInterval) -> float:
        intersection = max(0.0, min(first.end, second.end) - max(first.start, second.start))
        union = max(first.end, second.end) - min(first.start, second.start)
        return intersection / union
