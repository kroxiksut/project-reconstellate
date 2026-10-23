"""Dependency-free calibrated rigid interval fitting baseline."""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, hypot, sin, sqrt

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
    """Deterministic 2D least-squares baseline with no third-party runtime."""

    backend_id = "calibrated-polyline-interval"
    backend_version = "1.0"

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
        max_alternatives = self._int_parameter(request, "max_alternatives", 5, minimum=1)
        ambiguity_tolerance = self._float_parameter(
            request, "ambiguity_tolerance", 0.02, minimum=0.0
        )
        target_points = self._resample_interval(
            target.geometry.points,
            request.target_interval,
            sample_count,
        )
        windows = self._windows(request.reference_interval, request.target_interval, window_count)
        drafts: list[FitAlternativeDraft] = []
        for interval in windows:
            reference_points = self._resample_interval(
                reference.geometry.points,
                interval,
                sample_count,
            )
            for direction, comparison in (
                (ProfileHeightDirection.SAME_AS_REFERENCE, reference_points),
                (
                    ProfileHeightDirection.OPPOSITE_REFERENCE,
                    tuple(reversed(reference_points)),
                ),
            ):
                transform = self._rigid_transform(target_points, comparison)
                residuals = tuple(
                    self._apply(transform, source).x - destination.x
                    for source, destination in zip(target_points, comparison, strict=True)
                )
                absolute = tuple(abs(value) for value in residuals)
                rms = sqrt(sum(value * value for value in residuals) / len(residuals))
                mean = sum(absolute) / len(absolute)
                score = 1.0 / (1.0 + rms)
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
                drafts.append(
                    FitAlternativeDraft(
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
                                "Inverse RMS radial residual after calibrated rigid alignment",
                            ),
                        ),
                    )
                )
        ordered = sorted(
            drafts,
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
    def _windows(
        reference: ProfileInterval,
        target: ProfileInterval,
        count: int,
    ) -> tuple[ProfileInterval, ...]:
        reference_span = reference.end - reference.start
        width = min(reference_span, target.end - target.start)
        if count == 1 or reference_span == width:
            return (ProfileInterval(reference.start, reference.start + width),)
        travel = reference_span - width
        return tuple(
            ProfileInterval(
                reference.start + travel * index / (count - 1),
                reference.start + travel * index / (count - 1) + width,
            )
            for index in range(count)
        )

    @classmethod
    def _resample_interval(
        cls,
        points: tuple[Point2D, ...],
        interval: ProfileInterval,
        count: int,
    ) -> tuple[Point2D, ...]:
        lengths = [0.0]
        for start, end in zip(points, points[1:]):
            lengths.append(lengths[-1] + hypot(end.x - start.x, end.y - start.y))
        total = lengths[-1]
        if total == 0.0:
            raise ValueError("Cannot fit a zero-length profile curve")
        samples = []
        for index in range(count):
            fraction = interval.start + (interval.end - interval.start) * index / (count - 1)
            distance = fraction * total
            segment = next(
                (
                    position
                    for position in range(len(lengths) - 1)
                    if lengths[position] <= distance <= lengths[position + 1]
                ),
                len(lengths) - 2,
            )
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
