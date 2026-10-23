from __future__ import annotations

from datetime import UTC, datetime
from math import cos, isclose, sin

import pytest
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import (
    ProfileFitRequest,
    ProfileInterval,
    ProfileSurfacePolicy,
    RigidTransform2D,
)
from reconstellate_core.provenance import Parameter
from reconstellate_core.units import LengthUnit
from reconstellate_services.profile_fitting_backend import (
    CalibratedPolylineIntervalFittingBackend,
    ProfileFittingBenchmarkCase,
    run_profile_fitting_benchmark,
)


def profile(name: str, points: tuple[Point2D, ...]) -> Profile2D:
    return Profile2D(
        id=EntityId(name),
        geometry=Curve2D(points),
        unit=LengthUnit.MILLIMETRE,
        coordinate_frame_id=EntityId(f"{name}-frame"),
    )


def request(
    target: Profile2D,
    reference: Profile2D,
    *,
    surface_policy: ProfileSurfacePolicy = ProfileSurfacePolicy.PROFILE_CURVE,
) -> ProfileFitRequest:
    return ProfileFitRequest(
        id=EntityId("fit-request"),
        retrieval_candidate_id=EntityId("candidate"),
        target_profile_id=target.id,
        target_profile_revision_id=target.id,
        reference_profile_id=reference.id,
        reference_profile_revision_id=reference.id,
        target_interval=ProfileInterval(0.0, 1.0),
        reference_interval=ProfileInterval(0.0, 1.0),
        initial_transform=RigidTransform2D(0.0, 0.0, 0.0),
        surface_policy=surface_policy,
        backend_id="calibrated-polyline-interval",
        backend_version="1.0",
        parameters=(
            Parameter("ambiguity_tolerance", 0.001),
            Parameter("max_alternatives", 2),
            Parameter("sample_count", 24),
            Parameter("window_count", 1),
        ),
        idempotency_key="backend-test",
        actor_id="test",
        created_at=datetime(2026, 10, 4, tzinfo=UTC),
    )


def transform_points(
    points: tuple[Point2D, ...], angle: float, dx: float, dy: float
) -> tuple[Point2D, ...]:
    cosine, sine = cos(angle), sin(angle)
    return tuple(
        Point2D(
            cosine * point.x - sine * point.y + dx,
            sine * point.x + cosine * point.y + dy,
        )
        for point in points
    )


def test_calibrated_backend_recovers_rigid_transform_deterministically() -> None:
    points = (
        Point2D(1.0, 0.0),
        Point2D(2.0, 1.0),
        Point2D(2.5, 3.0),
        Point2D(4.0, 4.5),
    )
    target = profile("target", points)
    reference = profile("reference", transform_points(points, 0.3, 7.0, -2.0))
    backend = CalibratedPolylineIntervalFittingBackend()

    first = backend.fit(request(target, reference), target, reference)
    second = backend.fit(request(target, reference), target, reference)

    assert first == second
    assert len(first) == 2
    assert first[0].combined_score == pytest.approx(1.0)
    assert first[0].transform.scale == 1.0
    assert first[0].transform.rotation_radians == pytest.approx(0.3)
    assert first[0].transform.translation_x == pytest.approx(7.0)
    assert first[0].transform.translation_y == pytest.approx(-2.0)
    assert first[0].within_uncertainty_of_best
    assert all(
        isclose(sample.signed_residual, 0.0, abs_tol=1e-10)
        for sample in first[0].metrics[0].samples
    )


def test_backend_rejects_material_section_without_boundary_semantics() -> None:
    target = profile("target", (Point2D(0.0, 0.0), Point2D(1.0, 2.0)))
    reference = profile("reference", (Point2D(1.0, 0.0), Point2D(2.0, 2.0)))

    with pytest.raises(ValueError, match="boundary-aware"):
        CalibratedPolylineIntervalFittingBackend().fit(
            request(
                target,
                reference,
                surface_policy=ProfileSurfacePolicy.MATERIAL_SECTION,
            ),
            target,
            reference,
        )


def test_benchmark_harness_reports_threshold_and_alternative_count() -> None:
    points = (Point2D(0.0, 0.0), Point2D(1.0, 1.0), Point2D(1.5, 3.0))
    target = profile("target", points)
    reference = profile("reference", transform_points(points, -0.2, 2.0, 5.0))
    backend = CalibratedPolylineIntervalFittingBackend()
    case = ProfileFittingBenchmarkCase(
        "synthetic-rigid-fit",
        request(target, reference),
        target,
        reference,
        0.999,
    )

    result = run_profile_fitting_benchmark(backend, (case,))

    assert result[0].passed
    assert result[0].alternative_count == 2
    assert result[0].best_score == pytest.approx(1.0)
