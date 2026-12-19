"""Dependency-free calibrated rigid interval fitting baseline."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from math import atan2, ceil, cos, hypot, isfinite, sin, sqrt

from reconstellate_core.geometry2d import Point2D, Profile2D
from reconstellate_core.profile_fitting import (
    FitScoreComponent,
    ProfileFitRequest,
    ProfileHeightDirection,
    ProfileInterval,
    ProfileSurfacePolicy,
    ResidualChannel,
    ResidualSample,
    ResidualSummary,
    RigidTransform2D,
    SurfaceFitMetrics,
)
from reconstellate_core.provenance import Uncertainty

from reconstellate_services.profile_fitting import FitAlternativeDraft

# The target is placed along the reference axis as the reference runs, or the other way round.
_DIRECTIONS = (
    (ProfileHeightDirection.SAME_AS_REFERENCE, False),
    (ProfileHeightDirection.OPPOSITE_REFERENCE, True),
)
# A window position is located to this share of the reference curve's length.
_REFINE_PRECISION = 1e-6
# Scores closer than this belong to one place, not to two.
_TIED_SCORE = 1e-9
# No grid holds more windows than this, however sliver-thin the fragment.
_MAX_WINDOWS = 2048


@dataclass(frozen=True, slots=True)
class ProfileFittingBenchmarkCase:
    name: str
    request: ProfileFitRequest
    target: Profile2D
    reference: Profile2D
    minimum_score: float

    def __post_init__(self) -> None:
        if not self.name.strip() or self.name != self.name.strip():
            raise ValueError("Benchmark case name must be non-empty and trimmed")
        if not 0.0 <= self.minimum_score <= 1.0:
            raise ValueError("Benchmark minimum score must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class ProfileFittingBenchmarkResult:
    name: str
    best_score: float | None
    alternative_count: int
    passed: bool


def run_profile_fitting_benchmark(
    backend: CalibratedPolylineIntervalFittingBackend,
    cases: tuple[ProfileFittingBenchmarkCase, ...],
) -> tuple[ProfileFittingBenchmarkResult, ...]:
    """Run deterministic in-memory fixtures without conflating them with ground truth."""

    results = []
    for case in cases:
        alternatives = backend.fit(case.request, case.target, case.reference)
        best_score = None if not alternatives else alternatives[0].combined_score
        results.append(
            ProfileFittingBenchmarkResult(
                name=case.name,
                best_score=best_score,
                alternative_count=len(alternatives),
                passed=best_score is not None and best_score >= case.minimum_score,
            )
        )
    return tuple(results)


class CalibratedPolylineIntervalFittingBackend:
    """Deterministic 2D least-squares baseline with no third-party runtime.

    The fit has no scale, so a reference window is sought that is as long, in the
    unit of the pair, as the part of the target being matched: a fragment is looked
    for by its physical length, not by its share of the reference curve. The score
    counts the RMS residual in residual tolerances, a length stated in the request.
    """

    backend_id = "calibrated-polyline-interval"
    backend_version = "1.1"

    def fit(
        self,
        request: ProfileFitRequest,
        target: Profile2D,
        reference: Profile2D,
    ) -> tuple[FitAlternativeDraft, ...]:
        if request.surface_policy is not ProfileSurfacePolicy.PROFILE_CURVE:
            raise ValueError(
                "Polyline baseline supports profile-curve fitting only; "
                "material-section fitting requires a boundary-aware backend"
            )
        sample_count = self._int_parameter(request, "sample_count", 32, minimum=4)
        window_count = self._int_parameter(request, "window_count", 9, minimum=1)
        window_stride = self._float_parameter(request, "window_stride", 0.125, minimum=0.0)
        if window_stride <= 0.0 or window_stride > 1.0:
            raise ValueError("window_stride must be greater than 0 and at most 1")
        max_alternatives = self._int_parameter(request, "max_alternatives", 5, minimum=1)
        ambiguity_tolerance = self._float_parameter(
            request, "ambiguity_tolerance", 0.02, minimum=0.0
        )
        residual_tolerance = self._required_length(request, "residual_tolerance")

        target_lengths = self._arc_lengths(target.geometry.points)
        reference_lengths = self._arc_lengths(reference.geometry.points)
        target_points = self._resample(
            target.geometry.points, target_lengths, request.target_interval, sample_count
        )
        region = request.reference_interval
        width = self._window_width(
            region, target_lengths, request.target_interval, reference_lengths
        )
        starts = self._window_starts(
            region,
            width,
            window_count,
            window_stride,
            reference_lengths[-1],
            residual_tolerance,
        )
        lower, upper = starts[0], starts[-1]

        def evaluate(
            start: float, direction: ProfileHeightDirection, reversed_order: bool
        ) -> FitAlternativeDraft:
            start = min(max(start, lower), upper)
            interval = ProfileInterval(start, min(region.end, start + width))
            reference_points = self._resample(
                reference.geometry.points, reference_lengths, interval, sample_count
            )
            comparison = tuple(reversed(reference_points)) if reversed_order else reference_points
            transform = self._rigid_transform(target_points, comparison)
            residuals = tuple(
                self._apply(transform, source).x - destination.x
                for source, destination in zip(target_points, comparison, strict=True)
            )
            absolute = tuple(abs(value) for value in residuals)
            rms = sqrt(sum(value * value for value in residuals) / len(residuals))
            mean = sum(absolute) / len(absolute)
            score = 1.0 / (1.0 + rms / residual_tolerance)
            variance = sum((value - mean) ** 2 for value in absolute) / len(absolute)
            metrics = SurfaceFitMetrics(
                channel=ResidualChannel.PROFILE_CURVE,
                target_interval=request.target_interval,
                reference_interval=interval,
                samples=tuple(
                    ResidualSample(
                        request.target_interval.start
                        + index
                        * (request.target_interval.end - request.target_interval.start)
                        / (sample_count - 1),
                        interval.start
                        + index * (interval.end - interval.start) / (sample_count - 1),
                        residual,
                    )
                    for index, residual in enumerate(residuals)
                ),
                summary=ResidualSummary(
                    sample_count,
                    1.0,
                    mean,
                    rms,
                    max(absolute),
                ),
            )
            return FitAlternativeDraft(
                transform=transform,
                metrics=(metrics,),
                combined_score=score,
                uncertainty=Uncertainty(
                    confidence=None,
                    standard_deviation=sqrt(variance),
                    note="Residual dispersion of deterministic polyline fit",
                ),
                within_uncertainty_of_best=False,
                height_direction=direction,
                reference_height_offset=interval.start,
                score_components=(
                    FitScoreComponent(
                        "geometry",
                        score,
                        1.0,
                        "Inverse RMS radial residual in residual-tolerance units "
                        "after calibrated rigid alignment",
                    ),
                ),
            )

        grid = {
            (index, direction): evaluate(start, direction, reversed_order)
            for index, start in enumerate(starts)
            for direction, reversed_order in _DIRECTIONS
        }
        # A place is where the score peaks against the windows outside it. Listing every grid
        # window would show the same place several times, shifted by one step; and windows
        # that score alike side by side are one place, listed once, in their middle.
        peaks: list[FitAlternativeDraft] = []
        for direction, reversed_order in _DIRECTIONS:
            scores = [grid[index, direction].combined_score for index in range(len(starts))]
            for first, last in self._tied_runs(scores):
                left = scores[first - 1] if first > 0 else -1.0
                right = scores[last + 1] if last + 1 < len(scores) else -1.0
                if scores[first] > left and scores[first] >= right:
                    middle = first + (last - first) // 2
                    peaks.append(
                        self._refine(
                            grid[middle, direction],
                            starts[max(first - 1, 0)],
                            starts[min(last + 1, len(starts) - 1)],
                            lambda position: evaluate(position, direction, reversed_order),
                        )
                    )
        ordered = sorted(
            peaks,
            key=lambda item: (
                -item.combined_score,
                item.metrics[0].reference_interval.start,
                item.height_direction.value,
            ),
        )[:max_alternatives]
        if not ordered:
            return ()
        best = ordered[0].combined_score
        return tuple(
            FitAlternativeDraft(
                transform=item.transform,
                metrics=item.metrics,
                combined_score=item.combined_score,
                uncertainty=item.uncertainty,
                within_uncertainty_of_best=(best - item.combined_score <= ambiguity_tolerance),
                warnings=item.warnings,
                height_direction=item.height_direction,
                reference_height_offset=item.reference_height_offset,
                score_components=item.score_components,
            )
            for item in ordered
        )

    @staticmethod
    def _arc_lengths(points: tuple[Point2D, ...]) -> tuple[float, ...]:
        """Distance along the curve at every vertex, starting from zero."""
        lengths = [0.0]
        for start, end in zip(points, points[1:]):
            lengths.append(lengths[-1] + hypot(end.x - start.x, end.y - start.y))
        return tuple(lengths)

    @staticmethod
    def _window_width(
        region: ProfileInterval,
        target_lengths: tuple[float, ...],
        target_interval: ProfileInterval,
        reference_lengths: tuple[float, ...],
    ) -> float:
        """The share of the reference curve as long as the target's part, in the pair's unit.

        A region shorter than the target's part keeps its whole span: it is compared as a whole.
        """
        span = region.end - region.start
        if reference_lengths[-1] <= 0.0:
            return span
        target_length = target_lengths[-1] * (target_interval.end - target_interval.start)
        return min(span, target_length / reference_lengths[-1])

    @staticmethod
    def _window_starts(
        region: ProfileInterval,
        width: float,
        window_count: int,
        window_stride: float,
        reference_length: float,
        residual_tolerance: float,
    ) -> tuple[float, ...]:
        """Where windows begin, as shares of the reference curve.

        At least ``window_count`` of them; never further apart than a share of the window's
        own length, so that a short fragment gets a fine grid too; and never further apart
        than half the residual tolerance measured along the reference, so that a ridge
        shorter than the fragment is not stepped over. The grid is capped: a sliver of a
        fragment is compared in bounded work, not exhaustively.
        """
        lower, upper = region.start, region.end - width
        travel = upper - lower
        if travel <= 0.0:
            return (lower,)
        step = width * window_stride
        if reference_length > 0.0:
            step = min(step, 0.5 * residual_tolerance / reference_length)
        count = min(max(window_count, ceil(travel / step) + 1), _MAX_WINDOWS)
        return tuple(lower + travel * index / (count - 1) for index in range(count))

    @staticmethod
    def _tied_runs(scores: list[float]) -> list[tuple[int, int]]:
        """First and last index of every run of neighbouring scores that are equal up to
        rounding: a fragment lying on a straight stretch scores the same all along it."""
        runs: list[tuple[int, int]] = []
        first = 0
        for index in range(1, len(scores) + 1):
            if index == len(scores) or abs(scores[index] - scores[index - 1]) > _TIED_SCORE:
                runs.append((first, index - 1))
                first = index
        return runs

    @staticmethod
    def _refine(
        draft: FitAlternativeDraft,
        lower: float,
        upper: float,
        evaluate: Callable[[float], FitAlternativeDraft],
    ) -> FitAlternativeDraft:
        """Move a window between its neighbouring grid positions to where its score peaks."""
        golden = (sqrt(5.0) - 1.0) / 2.0
        first = upper - golden * (upper - lower)
        second = lower + golden * (upper - lower)
        first_draft, second_draft = evaluate(first), evaluate(second)
        best = draft
        while upper - lower > _REFINE_PRECISION:
            if first_draft.combined_score > second_draft.combined_score:
                upper, second, second_draft = second, first, first_draft
                first = upper - golden * (upper - lower)
                first_draft = evaluate(first)
            else:
                lower, first, first_draft = first, second, second_draft
                second = lower + golden * (upper - lower)
                second_draft = evaluate(second)
            for candidate in (first_draft, second_draft):
                if candidate.combined_score > best.combined_score:
                    best = candidate
        return best

    @staticmethod
    def _resample(
        points: tuple[Point2D, ...],
        lengths: tuple[float, ...],
        interval: ProfileInterval,
        count: int,
    ) -> tuple[Point2D, ...]:
        """Points along a curve, evenly spaced by arc length inside an interval."""
        total = lengths[-1]
        if total == 0.0:
            raise ValueError("Cannot fit a zero-length profile curve")
        samples = []
        for index in range(count):
            fraction = interval.start + (interval.end - interval.start) * index / (count - 1)
            distance = fraction * total
            segment = min(bisect_right(lengths, distance) - 1, len(points) - 2)
            span = lengths[segment + 1] - lengths[segment]
            ratio = 0.0 if span == 0.0 else (distance - lengths[segment]) / span
            samples.append(
                Point2D(
                    points[segment].x + ratio * (points[segment + 1].x - points[segment].x),
                    points[segment].y + ratio * (points[segment + 1].y - points[segment].y),
                )
            )
        return tuple(samples)

    @staticmethod
    def _rigid_transform(
        source: tuple[Point2D, ...], destination: tuple[Point2D, ...]
    ) -> RigidTransform2D:
        source_x = sum(item.x for item in source) / len(source)
        source_y = sum(item.y for item in source) / len(source)
        destination_x = sum(item.x for item in destination) / len(destination)
        destination_y = sum(item.y for item in destination) / len(destination)
        dot = 0.0
        cross = 0.0
        for first, second in zip(source, destination, strict=True):
            px, py = first.x - source_x, first.y - source_y
            qx, qy = second.x - destination_x, second.y - destination_y
            dot += px * qx + py * qy
            cross += px * qy - py * qx
        angle = atan2(cross, dot)
        cosine, sine = cos(angle), sin(angle)
        return RigidTransform2D(
            destination_x - (cosine * source_x - sine * source_y),
            destination_y - (sine * source_x + cosine * source_y),
            angle,
        )

    @staticmethod
    def _apply(transform: RigidTransform2D, point: Point2D) -> Point2D:
        cosine, sine = cos(transform.rotation_radians), sin(transform.rotation_radians)
        return Point2D(
            cosine * point.x - sine * point.y + transform.translation_x,
            sine * point.x + cosine * point.y + transform.translation_y,
        )

    @staticmethod
    def _int_parameter(
        request: ProfileFitRequest,
        name: str,
        default: int,
        *,
        minimum: int,
    ) -> int:
        value = next((item.value for item in request.parameters if item.name == name), default)
        if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
            raise ValueError(f"{name} must be an integer >= {minimum}")
        return value

    @staticmethod
    def _required_length(request: ProfileFitRequest, name: str) -> float:
        """A length the caller has to state; a fit never assumes one."""
        value = next((item.value for item in request.parameters if item.name == name), None)
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not isfinite(value)
            or value <= 0.0
        ):
            raise ValueError(f"{name} must be a positive length in the unit of the profiles")
        return float(value)

    @staticmethod
    def _float_parameter(
        request: ProfileFitRequest,
        name: str,
        default: float,
        *,
        minimum: float,
    ) -> float:
        value = next((item.value for item in request.parameters if item.name == name), default)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError(f"{name} must be numeric")
        result = float(value)
        if result < minimum:
            raise ValueError(f"{name} must be >= {minimum}")
        return result
