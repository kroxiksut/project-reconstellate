from __future__ import annotations

from datetime import UTC, datetime
from math import pi, sqrt

import pytest
from reconstellate_core.benchmarking import (
    BenchmarkCase,
    EvaluationMetricInput,
    NamedMetricValue,
    NeighbourPair,
    PredictedFragmentPose,
)
from reconstellate_core.benchmarking_serialization import (
    benchmark_case_from_dict,
    benchmark_case_to_dict,
    evaluation_run_from_dict,
    evaluation_run_to_dict,
)
from reconstellate_core.comparison_validation import (
    DistanceMetricSummary,
    ProfileComparisonRequest,
    SurfaceComparisonRequest,
)
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.ground_truth import GroundTruthAssembly, GroundTruthFragment
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import RigidTransform2D
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.units import LengthUnit
from reconstellate_services.benchmarking import BenchmarkEvaluationService
from reconstellate_services.comparison_validation import ComparisonValidationService

NOW = datetime(2026, 10, 4, 12, 0, tzinfo=UTC)


def provenance(method: str, parents: tuple[EntityId, ...]) -> Provenance:
    return Provenance(
        method_id=method,
        implementation_id="test",
        implementation_version="1.0",
        parent_ids=parents,
        parameters=(),
        created_at=NOW,
    )


def transform(
    name: str,
    source: EntityId,
    target: EntityId,
    translation: Point3D,
    rotation: Quaternion | None = None,
) -> Transform3D:
    return Transform3D(
        EntityId(name),
        source,
        target,
        translation,
        Quaternion.identity() if rotation is None else rotation,
    )


def test_profile_overlay_applies_transforms_and_preserves_uncertainty() -> None:
    target_id = EntityId("target-profile")
    reference_id = EntityId("reference-profile")
    frame = EntityId("profile-frame")
    target = Profile2D(
        target_id,
        Curve2D((Point2D(0.0, 0.0), Point2D(2.0, 0.0))),
        LengthUnit.MILLIMETRE,
        frame,
    )
    reference = Profile2D(
        reference_id,
        Curve2D((Point2D(1.0, 0.0), Point2D(3.0, 0.0))),
        LengthUnit.MILLIMETRE,
        frame,
    )
    request = ProfileComparisonRequest(
        EntityId("profile-comparison"),
        target_id,
        reference_id,
        RigidTransform2D(1.0, 0.0, 0.0),
        RigidTransform2D(0.0, 0.0, 0.0),
        LengthUnit.MILLIMETRE,
        5,
        provenance("comparison.profile", (target_id, reference_id)),
        NOW,
    )

    overlay = ComparisonValidationService().compare_profiles(
        request,
        target,
        reference,
        uncertainty=(0.1, 0.3),
    )

    assert overlay.transformed_target_points == overlay.transformed_reference_points
    assert overlay.distance.root_mean_square == pytest.approx(0.0)
    assert all(item.distance == pytest.approx(0.0) for item in overlay.residual_vectors)
    assert (overlay.uncertainty_lower, overlay.uncertainty_upper) == (0.1, 0.3)
    with pytest.raises(ValueError, match="units"):
        ComparisonValidationService().compare_profiles(
            request,
            target,
            Profile2D(
                reference_id,
                reference.geometry,
                LengthUnit.CENTIMETRE,
                frame,
            ),
        )


def test_sampled_surface_overlay_uses_common_frame_and_nearest_samples() -> None:
    target_id = EntityId("target-surface")
    reference_id = EntityId("reference-surface")
    common = EntityId("common-frame")
    request = SurfaceComparisonRequest(
        EntityId("surface-comparison"),
        target_id,
        reference_id,
        transform(
            "target-transform",
            EntityId("target-frame"),
            common,
            Point3D(1.0, 0.0, 0.0),
        ),
        transform(
            "reference-transform",
            EntityId("reference-frame"),
            common,
            Point3D(0.0, 0.0, 0.0),
        ),
        common,
        LengthUnit.MILLIMETRE,
        provenance("comparison.surface", (target_id, reference_id)),
        NOW,
    )

    overlay = ComparisonValidationService().compare_sampled_surfaces(
        request,
        (Point3D(0.0, 0.0, 0.0), Point3D(1.0, 0.0, 0.0)),
        (Point3D(1.0, 0.0, 0.0), Point3D(2.0, 0.0, 0.0)),
        uncertainty_radius=0.2,
    )

    assert overlay.transformed_target_points == overlay.transformed_reference_points
    assert overlay.distance.metric_id == "directed_point_to_sampled_surface_distance"
    assert overlay.distance.root_mean_square == pytest.approx(0.0)
    assert overlay.uncertainty_radius == 0.2


def test_benchmark_evaluates_pose_neighbours_and_comparison_metric() -> None:
    first = EntityId("fragment-a")
    second = EntityId("fragment-b")
    assembly_id = EntityId("ground-truth")
    common = EntityId("assembly-frame")
    first_frame = EntityId("fragment-a-frame")
    second_frame = EntityId("fragment-b-frame")
    truth = GroundTruthAssembly(
        assembly_id,
        common,
        LengthUnit.MILLIMETRE,
        "right-handed-z-up",
        (
            GroundTruthFragment(
                first,
                "a.obj",
                transform("truth-a", first_frame, common, Point3D(0.0, 0.0, 0.0)),
            ),
            GroundTruthFragment(
                second,
                "b.obj",
                transform("truth-b", second_frame, common, Point3D(1.0, 0.0, 0.0)),
            ),
        ),
        source_format="manual-fixture",
    )
    case = BenchmarkCase(
        EntityId("benchmark-case"),
        "Two-fragment controlled pose",
        (first, second),
        assembly_id,
        (NeighbourPair(first, second),),
        ("controlled-solver",),
        (Parameter("noise", 0.0),),
        provenance("benchmark.case", (assembly_id,)),
        NOW,
    )
    quarter_turn = Quaternion(sqrt(0.5), 0.0, 0.0, sqrt(0.5))
    predictions = (
        PredictedFragmentPose(
            first,
            transform("prediction-a", first_frame, common, Point3D(0.0, 0.0, 0.0)),
        ),
        PredictedFragmentPose(
            second,
            transform(
                "prediction-b",
                second_frame,
                common,
                Point3D(2.0, 0.0, 0.0),
                quarter_turn,
            ),
        ),
    )
    profile_metric = DistanceMetricSummary(
        "profile_correspondence_distance",
        "1.0",
        4,
        0.25,
        0.5,
        1.0,
        LengthUnit.MILLIMETRE,
        (first, second),
    )
    ids = iter(EntityId(f"generated-{index}") for index in range(10))
    run = BenchmarkEvaluationService(
        clock=lambda: NOW,
        id_factory=lambda: next(ids),
    ).evaluate(
        case,
        truth,
        predictions,
        (NeighbourPair(first, second),),
        backend_id="fixture-backend",
        backend_version="1.0",
        method_id="controlled-solver",
        parameters=(Parameter("seed", 7),),
        runtime_seconds=1.25,
        peak_memory_bytes=4096,
        comparison_metrics=(profile_metric,),
        additional_metrics=(
            EvaluationMetricInput(
                "axis_offset_error",
                "1.0",
                (NamedMetricValue("error", 0.25),),
                "mm",
                (first,),
            ),
        ),
    )

    metrics = {item.metric_id: item for item in run.metric_results}
    translation = dict((item.name, item.value) for item in metrics["translation_rmse"].values)
    rotation = dict((item.name, item.value) for item in metrics["rotation_rmse"].values)
    neighbours = dict((item.name, item.value) for item in metrics["neighbour_consistency"].values)
    assert translation["rmse"] == pytest.approx(sqrt(0.5))
    assert rotation["rmse"] == pytest.approx(pi / (2.0 * sqrt(2.0)))
    assert neighbours == {"f1": 1.0, "precision": 1.0, "recall": 1.0}
    assert dict(
        (item.name, item.value) for item in metrics["profile_correspondence_distance"].values
    ) == {
        "maximum": 1.0,
        "mean": 0.25,
        "root_mean_square": 0.5,
        "sample_count": 4.0,
    }
    assert dict((item.name, item.value) for item in metrics["axis_offset_error"].values) == {
        "error": 0.25
    }
    assert benchmark_case_from_dict(benchmark_case_to_dict(case)) == case
    assert evaluation_run_from_dict(evaluation_run_to_dict(run)) == run
    assert NamedMetricValue("finite", 1.0).value == 1.0
