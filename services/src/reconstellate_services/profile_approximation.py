"""Dependency-free baseline methods for reproducible profile approximation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from math import hypot, sqrt

from reconstellate_core.geometry2d import CurveChain2D, Point2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_approximation import (
    ApproximationMethod,
    ApproximationThicknessSample,
    ApproximationVariantKind,
    BoundaryResidual,
    ExtrapolatedSegment,
    ProfileApproximationAlternative,
    ProfileApproximationRequest,
    ProfileApproximationResult,
    ProfileBoundaryRole,
)
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty


class ProfileApproximationService:
    """Create inspectable alternatives without changing observed geometry."""

    def __init__(
        self,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        id_factory: Callable[[], EntityId] = EntityId.new,
    ) -> None:
        self._clock = clock
        self._id_factory = id_factory

    def approximate(self, request: ProfileApproximationRequest) -> ProfileApproximationResult:
        outer_points = request.outer.curve.points
        inner_points = request.inner.curve.points
        if len(outer_points) != len(inner_points):
            raise ValueError("Outer and inner observations require paired samples")
        if len(outer_points) < 3:
            raise ValueError("Approximation requires at least three paired samples")

        alternatives: list[ProfileApproximationAlternative] = []
        for ordinal in range(1, request.tolerance.alternative_count + 1):
            strength = ordinal / request.tolerance.alternative_count
            smoothed_outer = self._approximate_points(outer_points, request.method, strength)
            independently_smoothed_inner = self._approximate_points(
                inner_points, request.method, strength
            )
            variant = (
                ApproximationVariantKind.THICKNESS_GRADIENT_PRESERVING
                if ordinal % 2 == 1
                else ApproximationVariantKind.INDEPENDENTLY_SMOOTHED
            )
            if variant is ApproximationVariantKind.THICKNESS_GRADIENT_PRESERVING:
                smoothed_inner = tuple(
                    Point2D(
                        approximated.x + observed_inner.x - observed_outer.x,
                        approximated.y + observed_inner.y - observed_outer.y,
                    )
                    for approximated, observed_outer, observed_inner in zip(
                        smoothed_outer, outer_points, inner_points, strict=True
                    )
                )
            else:
                smoothed_inner = independently_smoothed_inner

            outer_residual = _residual(ProfileBoundaryRole.OUTER, outer_points, smoothed_outer)
            inner_residual = _residual(ProfileBoundaryRole.INNER, inner_points, smoothed_inner)
            maximum = max(outer_residual.maximum, inner_residual.maximum)
            if maximum > request.tolerance.maximum_residual:
                blend = request.tolerance.maximum_residual / maximum
                smoothed_outer = _blend(outer_points, smoothed_outer, blend)
                smoothed_inner = _blend(inner_points, smoothed_inner, blend)
                outer_residual = _residual(ProfileBoundaryRole.OUTER, outer_points, smoothed_outer)
                inner_residual = _residual(ProfileBoundaryRole.INNER, inner_points, smoothed_inner)

            thickness = _thickness_samples(
                request,
                outer_points,
                inner_points,
                smoothed_outer,
                smoothed_inner,
            )
            residual_rms = max(outer_residual.root_mean_square, inner_residual.root_mean_square)
            uncertainty = Uncertainty(
                confidence=max(
                    0.0,
                    1.0 - residual_rms / request.tolerance.maximum_residual,
                ),
                standard_deviation=residual_rms,
                note="Derived from paired boundary residuals; no monotonicity imposed.",
            )
            parameters = (
                Parameter("strength", strength),
                Parameter("tolerance", request.tolerance.maximum_residual),
                Parameter("variant", variant.value),
            )
            alternative_id = self._id_factory()
            alternatives.append(
                ProfileApproximationAlternative(
                    id=alternative_id,
                    request_id=request.id,
                    ordinal=ordinal,
                    variant_kind=variant,
                    outer=CurveChain2D(smoothed_outer),
                    inner=CurveChain2D(smoothed_inner),
                    residuals=(outer_residual, inner_residual),
                    thickness_samples=thickness,
                    extrapolated_segments=_extrapolated_segments(
                        smoothed_outer,
                        smoothed_inner,
                        request.extrapolation_distance,
                        uncertainty,
                    ),
                    uncertainty=uncertainty,
                    parameters=parameters,
                    provenance=Provenance(
                        method_id=request.method.value,
                        implementation_id="reconstellate-baseline-profile-approximation",
                        implementation_version="v1",
                        parent_ids=(request.id, request.observed_revision_id),
                        parameters=parameters,
                        uncertainty=uncertainty,
                    ),
                )
            )

        created_at = self._clock()
        return ProfileApproximationResult(
            id=self._id_factory(),
            request_id=request.id,
            alternatives=tuple(alternatives),
            method_id=request.method.value,
            implementation_id="reconstellate-baseline-profile-approximation",
            implementation_version="v1",
            provenance=Provenance(
                method_id="profile-approximation-alternative-generation",
                implementation_id="reconstellate-profile-approximation-service",
                implementation_version="v1",
                parent_ids=(request.id,),
                parameters=(Parameter("alternative_count", len(alternatives)),),
                created_at=created_at,
            ),
            created_at=created_at,
        )

    @staticmethod
    def _approximate_points(
        points: tuple[Point2D, ...], method: ApproximationMethod, strength: float
    ) -> tuple[Point2D, ...]:
        if method is ApproximationMethod.MOVING_AVERAGE:
            return _moving_average(points, strength)
        return _catmull_rom(points, strength)


def _moving_average(points: tuple[Point2D, ...], strength: float) -> tuple[Point2D, ...]:
    result = [points[0]]
    for previous, current, following in zip(points, points[1:], points[2:]):
        average = Point2D(
            (previous.x + current.x + following.x) / 3.0,
            (previous.y + current.y + following.y) / 3.0,
        )
        result.append(
            Point2D(
                current.x + (average.x - current.x) * strength,
                current.y + (average.y - current.y) * strength,
            )
        )
    result.append(points[-1])
    return tuple(result)


def _catmull_rom(points: tuple[Point2D, ...], strength: float) -> tuple[Point2D, ...]:
    result = [points[0]]
    tension = 0.5 * strength
    for index in range(1, len(points) - 1):
        previous = points[index - 1]
        current = points[index]
        following = points[index + 1]
        tangent_x = (following.x - previous.x) * tension
        tangent_y = (following.y - previous.y) * tension
        midpoint = Point2D(
            (previous.x + following.x) / 2.0,
            (previous.y + following.y) / 2.0,
        )
        result.append(
            Point2D(
                current.x * (1.0 - tension) + midpoint.x * tension + tangent_x * 0.05,
                current.y * (1.0 - tension) + midpoint.y * tension + tangent_y * 0.05,
            )
        )
    result.append(points[-1])
    return tuple(result)


def _blend(
    observed: tuple[Point2D, ...], approximated: tuple[Point2D, ...], factor: float
) -> tuple[Point2D, ...]:
    return tuple(
        Point2D(
            source.x + (target.x - source.x) * factor,
            source.y + (target.y - source.y) * factor,
        )
        for source, target in zip(observed, approximated, strict=True)
    )


def _residual(
    role: ProfileBoundaryRole,
    observed: tuple[Point2D, ...],
    approximated: tuple[Point2D, ...],
) -> BoundaryResidual:
    distances = tuple(
        hypot(source.x - target.x, source.y - target.y)
        for source, target in zip(observed, approximated, strict=True)
    )
    return BoundaryResidual(
        role=role,
        sample_count=len(distances),
        root_mean_square=sqrt(sum(value * value for value in distances) / len(distances)),
        mean_absolute=sum(distances) / len(distances),
        maximum=max(distances),
    )


def _thickness_samples(
    request: ProfileApproximationRequest,
    observed_outer: tuple[Point2D, ...],
    observed_inner: tuple[Point2D, ...],
    approximated_outer: tuple[Point2D, ...],
    approximated_inner: tuple[Point2D, ...],
) -> tuple[ApproximationThicknessSample, ...]:
    denominator = len(observed_outer) - 1
    return tuple(
        ApproximationThicknessSample(
            position=index / denominator,
            observed=hypot(outer.x - inner.x, outer.y - inner.y),
            approximated=hypot(
                approximated_outer[index].x - approximated_inner[index].x,
                approximated_outer[index].y - approximated_inner[index].y,
            ),
            uncertainty=abs(
                hypot(outer.x - inner.x, outer.y - inner.y)
                - hypot(
                    approximated_outer[index].x - approximated_inner[index].x,
                    approximated_outer[index].y - approximated_inner[index].y,
                )
            ),
            unit=request.unit,
        )
        for index, (outer, inner) in enumerate(zip(observed_outer, observed_inner, strict=True))
    )


def _extrapolated_segments(
    outer: tuple[Point2D, ...],
    inner: tuple[Point2D, ...],
    distance: float,
    uncertainty: Uncertainty,
) -> tuple[ExtrapolatedSegment, ...]:
    if distance == 0.0:
        return ()
    return tuple(
        ExtrapolatedSegment(
            role=role,
            at_start=at_start,
            geometry=CurveChain2D(_extend(points, distance, at_start)),
            uncertainty=Uncertainty(
                confidence=uncertainty.confidence,
                standard_deviation=(uncertainty.standard_deviation or 0.0) + distance * 0.1,
                note="Extrapolated beyond observed geometry.",
            ),
        )
        for role, points in (
            (ProfileBoundaryRole.OUTER, outer),
            (ProfileBoundaryRole.INNER, inner),
        )
        for at_start in (True, False)
    )


def _extend(
    points: tuple[Point2D, ...], distance: float, at_start: bool
) -> tuple[Point2D, Point2D]:
    anchor, neighbour = (points[0], points[1]) if at_start else (points[-1], points[-2])
    dx = anchor.x - neighbour.x
    dy = anchor.y - neighbour.y
    length = hypot(dx, dy)
    if length == 0.0:
        raise ValueError("Cannot extrapolate a zero-length endpoint tangent")
    extension = Point2D(anchor.x + dx / length * distance, anchor.y + dy / length * distance)
    return (extension, anchor) if at_start else (anchor, extension)
