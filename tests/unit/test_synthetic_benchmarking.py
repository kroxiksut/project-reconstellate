from __future__ import annotations

from datetime import UTC, datetime
from math import cos, pi, sin, sqrt

import pytest
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import ProfileHeightDirection, ProfileInterval
from reconstellate_core.synthetic_benchmarking import (
    AngularRange,
    AxisLine3D,
    ControlledSurfaceScenario,
    Plane3D,
    ProfilePlacementPrediction,
    RadialProfileSample,
    SyntheticHoleMask,
    UnitVector3D,
)
from reconstellate_core.units import LengthUnit
from reconstellate_services.synthetic_benchmarking import (
    SyntheticSurfaceBenchmarkService,
)

NOW = datetime(2026, 10, 4, 15, 0, tzinfo=UTC)


def service() -> SyntheticSurfaceBenchmarkService:
    identifiers = iter(EntityId(f"synthetic-{index}") for index in range(20))
    return SyntheticSurfaceBenchmarkService(
        clock=lambda: NOW,
        id_factory=lambda: next(identifiers),
    )


def test_controlled_scenarios_preserve_distinct_ground_truth_and_ambiguity() -> None:
    benchmark = service()
    definitions = tuple(
        benchmark.create_controlled_definition(
            scenario,
            source_template_id=EntityId("surface-template"),
            angular_sample_count=8,
        )
        for scenario in ControlledSurfaceScenario
    )

    assert {item.scenario for item in definitions} == set(ControlledSurfaceScenario)
    ambiguous = {item.scenario for item in definitions if item.ambiguity_expected}
    assert ambiguous == {
        ControlledSurfaceScenario.FLAT_BASE,
        ControlledSurfaceScenario.SHORT_ARC,
        ControlledSurfaceScenario.WEAK_CURVATURE,
    }
    short_arc = next(
        item for item in definitions if item.scenario is ControlledSurfaceScenario.SHORT_ARC
    )
    assert short_arc.angular_span_radians == pytest.approx(pi / 8.0)
    non_monotonic = next(
        item
        for item in definitions
        if item.scenario is ControlledSurfaceScenario.NON_MONOTONIC_THICKNESS
    )
    thickness = tuple(item.thickness for item in non_monotonic.profile_samples)
    gradients = tuple(end - start for start, end in zip(thickness, thickness[1:]))
    assert any(value > 0.0 for value in gradients)
    assert any(value < 0.0 for value in gradients)
    thickened_rim = next(
        item for item in definitions if item.scenario is ControlledSurfaceScenario.THICKENED_RIM
    )
    assert thickened_rim.profile_samples[-1].thickness > thickened_rim.profile_samples[-2].thickness


def test_generator_is_deterministic_and_applies_noise_and_holes_to_observations_only() -> None:
    benchmark = service()
    holes = SyntheticHoleMask(
        missing_height_indices=(1,),
        missing_angular_ranges=(AngularRange(0.0, pi / 4.0),),
    )
    definition = benchmark.create_controlled_definition(
        ControlledSurfaceScenario.RING_BASE,
        source_template_id=EntityId("surface-template"),
        angular_sample_count=12,
        radial_noise_amplitude=0.2,
        noise_seed=42,
        holes=holes,
    )

    first = benchmark.generate(definition)
    second = benchmark.generate(definition)

    assert first == second
    assert len(first.outer_points) == 40
    assert len(first.inner_points) == 40
    assert all(key[0] != 1 for key in first.retained_sample_keys)
    assert definition.profile_samples[0].outer_radius == 13.0
    radial_distance = sqrt(first.outer_points[0].x ** 2 + first.outer_points[0].y ** 2)
    assert abs(radial_distance - definition.profile_samples[0].outer_radius) <= 0.2
    paired_thickness = sqrt(
        (first.outer_points[0].x - first.inner_points[0].x) ** 2
        + (first.outer_points[0].y - first.inner_points[0].y) ** 2
        + (first.outer_points[0].z - first.inner_points[0].z) ** 2
    )
    assert paired_thickness == pytest.approx(definition.profile_samples[0].thickness)


def test_axis_plane_and_profile_metrics_have_known_errors() -> None:
    expected_axis = AxisLine3D(
        Point3D(0.0, 0.0, 0.0),
        UnitVector3D(0.0, 0.0, 1.0),
    )
    predicted_axis = AxisLine3D(
        Point3D(3.0, 4.0, 7.0),
        UnitVector3D(sin(0.1), 0.0, cos(0.1)),
    )
    axis = SyntheticSurfaceBenchmarkService.axis_errors(
        expected_axis,
        predicted_axis,
        LengthUnit.MILLIMETRE,
    )
    assert axis.angular_error_radians == pytest.approx(0.1)
    assert axis.offset_error == pytest.approx(5.0)

    expected_plane = Plane3D(
        Point3D(0.0, 0.0, 0.0),
        UnitVector3D(0.0, 0.0, 1.0),
    )
    predicted_plane = Plane3D(
        Point3D(8.0, 9.0, 2.0),
        UnitVector3D(0.0, sin(0.2), cos(0.2)),
    )
    plane = SyntheticSurfaceBenchmarkService.base_plane_errors(
        expected_plane,
        predicted_plane,
        LengthUnit.MILLIMETRE,
    )
    assert plane.angular_error_radians == pytest.approx(0.2)
    assert plane.offset_error == pytest.approx(2.0)

    expected_profile = (
        RadialProfileSample(0.0, 10.0, 9.0),
        RadialProfileSample(1.0, 11.0, 10.0),
        RadialProfileSample(2.0, 12.0, 11.0),
    )
    predicted_profile = tuple(
        RadialProfileSample(item.height, item.outer_radius + 1.0, item.inner_radius + 0.5)
        for item in expected_profile
    )
    profile = SyntheticSurfaceBenchmarkService.profile_errors(
        expected_profile,
        predicted_profile,
        LengthUnit.MILLIMETRE,
    )
    assert profile.outer_root_mean_square == pytest.approx(1.0)
    assert profile.inner_root_mean_square == pytest.approx(0.5)
    assert profile.thickness_root_mean_square == pytest.approx(0.5)
    assert profile.section_curve_root_mean_square == pytest.approx(sqrt(0.625))
    inputs = SyntheticSurfaceBenchmarkService.metric_inputs(
        (EntityId("fragment-a"),),
        axis=axis,
        base_plane=plane,
        profile=profile,
    )
    assert tuple(item.metric_id for item in inputs) == (
        "axis_angular_error",
        "axis_offset_error",
        "base_plane_angular_error",
        "base_plane_offset_error",
        "section_profile_errors",
    )


def test_reference_interval_direction_and_top_n_recall_remain_separate() -> None:
    expected_interval = ProfileInterval(0.2, 0.5)
    predictions = (
        ProfilePlacementPrediction(
            1,
            ProfileInterval(0.6, 0.9),
            ProfileHeightDirection.OPPOSITE_REFERENCE,
        ),
        ProfilePlacementPrediction(
            2,
            ProfileInterval(0.2, 0.5),
            ProfileHeightDirection.SAME_AS_REFERENCE,
        ),
        ProfilePlacementPrediction(
            3,
            ProfileInterval(0.21, 0.51),
            ProfileHeightDirection.OPPOSITE_REFERENCE,
        ),
    )

    top_one = SyntheticSurfaceBenchmarkService.placement_metrics(
        expected_interval,
        ProfileHeightDirection.SAME_AS_REFERENCE,
        predictions,
        top_n=1,
    )
    top_two = SyntheticSurfaceBenchmarkService.placement_metrics(
        expected_interval,
        ProfileHeightDirection.SAME_AS_REFERENCE,
        predictions,
        top_n=2,
    )

    assert top_one.joint_recall_at_n == 0.0
    assert not top_one.correct_interval_in_top_n
    assert not top_one.correct_direction_in_top_n
    assert top_two.joint_recall_at_n == 1.0
    assert top_two.correct_interval_in_top_n
    assert top_two.correct_direction_in_top_n
    assert top_two.best_interval_iou == pytest.approx(1.0)
    placement_input = SyntheticSurfaceBenchmarkService.metric_inputs(
        (EntityId("fragment-a"),),
        placement=top_two,
    )
    assert placement_input[0].metric_id == "profile_placement_recall"
