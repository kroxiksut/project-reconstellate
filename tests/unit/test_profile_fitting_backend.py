from __future__ import annotations

from datetime import UTC, datetime
from math import cos, hypot, isclose, sin

import pytest
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import (
    ProfileFitRequest,
    ProfileHeightDirection,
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

# A wide open bowl-like half-profile and a tall jar-like one, in millimetres.
BOWL = ((0.0, 0.0), (50.0, 0.0), (70.0, 20.0), (90.0, 45.0), (95.0, 50.0))
VESSEL = ((0.0, 0.0), (40.0, 0.0), (42.0, 30.0), (34.0, 70.0), (26.0, 100.0), (32.0, 120.0))


def profile(name: str, points: tuple[Point2D, ...]) -> Profile2D:
    return Profile2D(
        id=EntityId(name),
        geometry=Curve2D(points),
        unit=LengthUnit.MILLIMETRE,
        coordinate_frame_id=EntityId(f"{name}-frame"),
    )


def curve_points(vertices: tuple[tuple[float, float], ...], count: int) -> tuple[Point2D, ...]:
    """Points along a polyline, evenly spaced by arc length."""
    corners = tuple(Point2D(x, y) for x, y in vertices)
    lengths = [0.0]
    for first, second in zip(corners, corners[1:]):
        lengths.append(lengths[-1] + hypot(second.x - first.x, second.y - first.y))
    points = []
    for index in range(count):
        distance = lengths[-1] * index / (count - 1)
        corner = next(
            position
            for position in range(len(lengths) - 1)
            if lengths[position] <= distance <= lengths[position + 1]
        )
        ratio = (distance - lengths[corner]) / (lengths[corner + 1] - lengths[corner])
        first, second = corners[corner], corners[corner + 1]
        points.append(
            Point2D(first.x + ratio * (second.x - first.x), first.y + ratio * (second.y - first.y))
        )
    return tuple(points)


def section(points: tuple[Point2D, ...], start: float, end: float) -> tuple[Point2D, ...]:
    """The part of an evenly spaced curve between two fractions of its length."""
    last = len(points) - 1
    return points[round(start * last) : round(end * last) + 1]


def request(
    target: Profile2D,
    reference: Profile2D,
    *,
    surface_policy: ProfileSurfacePolicy = ProfileSurfacePolicy.PROFILE_CURVE,
    target_interval: ProfileInterval = ProfileInterval(0.0, 1.0),
    reference_interval: ProfileInterval = ProfileInterval(0.0, 1.0),
    parameters: tuple[Parameter, ...] = (),
    tolerance: float | None = 2.0,
) -> ProfileFitRequest:
    tolerance_parameter = () if tolerance is None else (Parameter("residual_tolerance", tolerance),)
    named = {
        parameter.name: parameter
        for parameter in (
            Parameter("ambiguity_tolerance", 0.001),
            Parameter("max_alternatives", 2),
            Parameter("sample_count", 24),
            Parameter("window_count", 1),
            *tolerance_parameter,
            *parameters,
        )
    }
    return ProfileFitRequest(
        id=EntityId("fit-request"),
        retrieval_candidate_id=EntityId("candidate"),
        target_profile_id=target.id,
        target_profile_revision_id=target.id,
        reference_profile_id=reference.id,
        reference_profile_revision_id=reference.id,
        target_interval=target_interval,
        reference_interval=reference_interval,
        initial_transform=RigidTransform2D(0.0, 0.0, 0.0),
        surface_policy=surface_policy,
        backend_id="calibrated-polyline-interval",
        backend_version="1.1",
        parameters=tuple(named[name] for name in sorted(named)),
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


def test_a_fragment_is_found_in_a_complete_reference_by_its_physical_length() -> None:
    complete = curve_points(BOWL, 201)
    reference = profile("reference", complete)
    # The same vessel between 40% and 70% of its length: a fragment 30% as long, in millimetres.
    fragment = profile("fragment", section(complete, 0.4, 0.7))

    best = CalibratedPolylineIntervalFittingBackend().fit(
        request(fragment, reference, parameters=(Parameter("window_count", 71),)),
        fragment,
        reference,
    )[0]

    # The window is as long as the fragment and lies where the fragment was cut out.
    metric = best.metrics[0]
    assert metric.reference_interval.start == pytest.approx(0.4, abs=1e-3)
    assert metric.reference_interval.end == pytest.approx(0.7, abs=1e-3)
    assert metric.summary.root_mean_square == pytest.approx(0.0, abs=1e-6)
    assert best.combined_score == pytest.approx(1.0)


def test_windows_keep_the_length_of_the_target_inside_a_wider_reference_region() -> None:
    complete = curve_points(BOWL, 201)
    reference = profile("reference", complete)
    fragment = profile("fragment", section(complete, 0.4, 0.7))

    best = CalibratedPolylineIntervalFittingBackend().fit(
        request(
            fragment,
            reference,
            reference_interval=ProfileInterval(0.2, 0.9),
            parameters=(Parameter("window_count", 6),),
        ),
        fragment,
        reference,
    )[0]

    # Six coarse windows straddle the place; the search refines the best one to where the
    # fragment was cut out.
    interval = best.metrics[0].reference_interval
    assert interval.start == pytest.approx(0.4, abs=1e-3)
    assert interval.end == pytest.approx(0.7, abs=1e-3)
    assert best.metrics[0].summary.root_mean_square == pytest.approx(0.0, abs=1e-6)


def test_a_target_longer_than_the_reference_region_is_compared_with_that_whole_region() -> None:
    reference = profile("reference", curve_points(BOWL, 201))
    target = profile("target", curve_points(BOWL, 201))

    alternatives = CalibratedPolylineIntervalFittingBackend().fit(
        request(
            target,
            reference,
            reference_interval=ProfileInterval(0.2, 0.9),
            parameters=(Parameter("window_count", 9),),
        ),
        target,
        reference,
    )

    # No window of the target's length fits into the region: the region itself is compared.
    assert len(alternatives) == 2
    for alternative in alternatives:
        interval = alternative.metrics[0].reference_interval
        assert interval.start == pytest.approx(0.2, abs=1e-3)
        assert interval.end == pytest.approx(0.9, abs=1e-3)


def test_the_score_counts_the_rms_in_residual_tolerances() -> None:
    target = profile("target", curve_points(BOWL, 201))
    reference = profile("reference", transform_points(curve_points(VESSEL, 201), 0.3, 7.0, -2.0))
    backend = CalibratedPolylineIntervalFittingBackend()

    two = backend.fit(request(target, reference, tolerance=2.0), target, reference)[0]
    four = backend.fit(request(target, reference, tolerance=4.0), target, reference)[0]

    # Two profiles that do not fit: the RMS is stated in millimetres and stays the same, while
    # the score says how many tolerances it amounts to.
    rms = two.metrics[0].summary.root_mean_square
    assert rms > 0.0
    assert four.metrics[0].summary.root_mean_square == pytest.approx(rms)
    assert two.combined_score == pytest.approx(1.0 / (1.0 + rms / 2.0))
    assert four.combined_score == pytest.approx(1.0 / (1.0 + rms / 4.0))
    assert backend.backend_version == "1.1"


def test_the_tolerance_is_required_and_must_be_a_positive_length() -> None:
    target = profile("target", curve_points(BOWL, 201))
    reference = profile("reference", transform_points(curve_points(VESSEL, 201), 0.3, 7.0, -2.0))

    with pytest.raises(ValueError, match="residual_tolerance"):
        CalibratedPolylineIntervalFittingBackend().fit(
            request(target, reference, tolerance=None), target, reference
        )
    for tolerance in (0.0, -1.0):
        with pytest.raises(ValueError, match="residual_tolerance"):
            CalibratedPolylineIntervalFittingBackend().fit(
                request(target, reference, tolerance=tolerance), target, reference
            )


def test_a_small_fragment_is_found_by_the_default_search() -> None:
    complete = curve_points(BOWL, 201)
    reference = profile("reference", complete)
    # 5% of the vessel's length around the bend of the wall: a straight piece fits every
    # straight window of the same length, but a bend fits in one place only.
    fragment = profile("fragment", section(complete, 0.4, 0.45))

    best = CalibratedPolylineIntervalFittingBackend().fit(
        request(fragment, reference), fragment, reference
    )[0]

    interval = best.metrics[0].reference_interval
    assert interval.start == pytest.approx(0.4, abs=1e-3)
    assert interval.end == pytest.approx(0.45, abs=1e-3)
    assert best.metrics[0].summary.root_mean_square == pytest.approx(0.0, abs=1e-6)


def test_neighbouring_windows_of_one_place_are_not_separate_alternatives() -> None:
    complete = curve_points(BOWL, 201)
    reference = profile("reference", complete)
    fragment = profile("fragment", section(complete, 0.4, 0.7))

    alternatives = CalibratedPolylineIntervalFittingBackend().fit(
        request(fragment, reference), fragment, reference
    )

    # Each alternative is a place of its own, not the best place shifted by one grid step.
    starts = sorted(item.metrics[0].reference_interval.start for item in alternatives)
    assert len(alternatives) >= 2
    assert all(later - earlier > 0.05 for earlier, later in zip(starts, starts[1:]))


def test_the_window_stride_is_a_share_of_the_window_length() -> None:
    target = profile("target", curve_points(BOWL, 201))
    reference = profile("reference", curve_points(BOWL, 201))

    for stride in (0.0, 1.5):
        with pytest.raises(ValueError, match="window_stride"):
            CalibratedPolylineIntervalFittingBackend().fit(
                request(target, reference, parameters=(Parameter("window_stride", stride),)),
                target,
                reference,
            )


def test_a_straight_fragment_is_listed_once_per_straight_stretch_and_orientation() -> None:
    complete = curve_points(VESSEL, 201)
    reference = profile("reference", complete)
    # A piece of the flat base fits every straight stretch of the vessel exactly, at any
    # position along it. What is listed must be the stretches, not one stretch shifted
    # along itself: which copies survived was decided by rounding noise.
    fragment = profile("fragment", section(complete, 0.05, 0.12))

    alternatives = CalibratedPolylineIntervalFittingBackend().fit(
        request(fragment, reference, parameters=(Parameter("max_alternatives", 10),)),
        fragment,
        reference,
    )

    assert len(alternatives) == 10
    assert all(
        item.metrics[0].summary.root_mean_square == pytest.approx(0.0, abs=1e-6)
        for item in alternatives
    )
    for direction in (
        ProfileHeightDirection.SAME_AS_REFERENCE,
        ProfileHeightDirection.OPPOSITE_REFERENCE,
    ):
        placed = sorted(
            (
                item.metrics[0].reference_interval
                for item in alternatives
                if item.height_direction is direction
            ),
            key=lambda interval: interval.start,
        )
        assert len(placed) == 5
        for earlier, later in zip(placed, placed[1:]):
            assert earlier.end <= later.start + 1e-9

    # Five places are asked for: the ten above are cut, not merged.
    listed = CalibratedPolylineIntervalFittingBackend().fit(
        request(fragment, reference, parameters=(Parameter("max_alternatives", 5),)),
        fragment,
        reference,
    )
    assert len(listed) == 5


def test_the_window_is_as_long_as_the_part_of_the_target_being_compared() -> None:
    complete = curve_points(BOWL, 201)
    target = profile("target", complete)
    reference = profile("reference", complete)

    # Only the middle of the target is compared: a piece of the reference as long as that
    # part is looked for, not one as long as the whole target.
    best = CalibratedPolylineIntervalFittingBackend().fit(
        request(target, reference, target_interval=ProfileInterval(0.4, 0.7)), target, reference
    )[0]

    interval = best.metrics[0].reference_interval
    assert interval.start == pytest.approx(0.4, abs=1e-3)
    assert interval.end == pytest.approx(0.7, abs=1e-3)
    assert best.metrics[0].summary.root_mean_square == pytest.approx(0.0, abs=1e-6)


def test_a_short_distinctive_fragment_is_found_in_a_long_profile() -> None:
    # A metre of straight wall with a small ridge. Forty millimetres of it around the ridge
    # are unlike any other window of that length, but nine windows spread over the whole
    # wall step right across it: the grid must follow the window's own length.
    wall = ((0.0, 0.0), (0.0, 550.0), (4.0, 560.0), (0.0, 570.0), (0.0, 1000.0))
    complete = curve_points(wall, 2001)
    reference = profile("reference", complete)
    fragment = profile("fragment", section(complete, 0.54, 0.58))

    best = CalibratedPolylineIntervalFittingBackend().fit(
        request(fragment, reference), fragment, reference
    )[0]

    interval = best.metrics[0].reference_interval
    assert interval.start == pytest.approx(0.54, abs=1e-3)
    assert interval.end == pytest.approx(0.58, abs=1e-3)
    # A window is located to a millionth of the curve: a micron on a metre-long wall.
    assert best.metrics[0].summary.root_mean_square == pytest.approx(0.0, abs=1e-4)


def test_a_ridge_shorter_than_the_fragment_is_not_stepped_over() -> None:
    # Eight millimetres of ridge on an eighty-millimetre fragment of a metre of wall. A grid
    # that steps by a share of the window's length walks straight across the ridge and then
    # reports a near fit somewhere else, although the fragment fits exactly in one place.
    wall = ((0.0, 0.0), (0.0, 550.0), (1.5, 553.0), (0.0, 556.0), (0.0, 1000.0))
    complete = curve_points(wall, 2001)
    reference = profile("reference", complete)
    fragment = profile("fragment", section(complete, 0.5, 0.58))

    best = CalibratedPolylineIntervalFittingBackend().fit(
        request(fragment, reference), fragment, reference
    )[0]

    interval = best.metrics[0].reference_interval
    assert interval.start == pytest.approx(0.5, abs=1e-3)
    assert interval.end == pytest.approx(0.58, abs=1e-3)
    assert best.metrics[0].summary.root_mean_square == pytest.approx(0.0, abs=1e-4)


def test_a_sliver_of_a_fragment_is_compared_in_bounded_work() -> None:
    # A hairline window over a long reference asks for a grid of millions; the comparison
    # of a degenerate piece must end, not take the worker for good.
    starts = CalibratedPolylineIntervalFittingBackend()._window_starts(
        ProfileInterval(0.0, 1.0), 1e-6, 9, 0.125, 1000.0, 2.0
    )

    assert len(starts) == 2048
    assert starts[0] == 0.0 and starts[-1] == pytest.approx(1.0 - 1e-6)
