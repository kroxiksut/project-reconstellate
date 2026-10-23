"""Pure application services for inspectable 2D/3D comparison projections."""

from __future__ import annotations

from math import cos, hypot, sin, sqrt

from reconstellate_core.comparison_validation import (
    DistanceMetricSummary,
    ProfileComparisonRequest,
    ProfileOverlayProjection,
    ResidualVector2D,
    SurfaceComparisonRequest,
    SurfaceOverlayProjection,
)
from reconstellate_core.geometry2d import Point2D, Profile2D
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.profile_fitting import RigidTransform2D


class ComparisonValidationService:
    """Build read-only overlays; never alters either compared input."""

    def compare_profiles(
        self,
        request: ProfileComparisonRequest,
        target: Profile2D,
        reference: Profile2D,
        *,
        uncertainty: tuple[float, float] | None = None,
    ) -> ProfileOverlayProjection:
        if target.unit is not request.length_unit or reference.unit is not request.length_unit:
            raise ValueError("Profile comparison units must match the frozen request")
        target_points = tuple(
            self._apply_2d(request.target_transform, point)
            for point in self._resample(target.geometry.points, request.sample_count)
        )
        reference_points = tuple(
            self._apply_2d(request.reference_transform, point)
            for point in self._resample(reference.geometry.points, request.sample_count)
        )
        residuals = tuple(
            ResidualVector2D(
                target_position=index / (request.sample_count - 1),
                reference_position=index / (request.sample_count - 1),
                target_point=target_point,
                reference_point=reference_point,
                signed_radial_residual=target_point.x - reference_point.x,
                distance=hypot(
                    target_point.x - reference_point.x,
                    target_point.y - reference_point.y,
                ),
            )
            for index, (target_point, reference_point) in enumerate(
                zip(target_points, reference_points, strict=True)
            )
        )
        summary = self._summary(
            "profile_correspondence_distance",
            tuple(item.distance for item in residuals),
            request.length_unit,
            (request.target_profile_revision_id, request.reference_profile_revision_id),
        )
        return ProfileOverlayProjection(
            request=request,
            target=target,
            reference=reference,
            transformed_target_points=target_points,
            transformed_reference_points=reference_points,
            residual_vectors=residuals,
            distance=summary,
            uncertainty_lower=None if uncertainty is None else uncertainty[0],
            uncertainty_upper=None if uncertainty is None else uncertainty[1],
        )

    def compare_sampled_surfaces(
        self,
        request: SurfaceComparisonRequest,
        target_points: tuple[Point3D, ...],
        reference_points: tuple[Point3D, ...],
        *,
        uncertainty_radius: float | None = None,
    ) -> SurfaceOverlayProjection:
        if not target_points or not reference_points:
            raise ValueError("Surface comparison requires non-empty sampled surfaces")
        transformed_target = tuple(
            self._apply_3d(request.target_transform, point) for point in target_points
        )
        transformed_reference = tuple(
            self._apply_3d(request.reference_transform, point) for point in reference_points
        )
        nearest = tuple(
            min(
                transformed_reference,
                key=lambda reference: self._squared_distance(target, reference),
            )
            for target in transformed_target
        )
        distances = tuple(
            sqrt(self._squared_distance(target, reference))
            for target, reference in zip(transformed_target, nearest, strict=True)
        )
        summary = self._summary(
            "directed_point_to_sampled_surface_distance",
            distances,
            request.length_unit,
            (request.target_surface_revision_id, request.reference_surface_revision_id),
        )
        return SurfaceOverlayProjection(
            request=request,
            transformed_target_points=transformed_target,
            transformed_reference_points=transformed_reference,
            nearest_reference_points=nearest,
            distances=distances,
            distance=summary,
            uncertainty_radius=uncertainty_radius,
        )

    @staticmethod
    def _summary(metric_id, values, unit, scope_ids) -> DistanceMetricSummary:
        return DistanceMetricSummary(
            metric_id=metric_id,
            metric_version="1.0",
            sample_count=len(values),
            mean=sum(values) / len(values),
            root_mean_square=sqrt(sum(value * value for value in values) / len(values)),
            maximum=max(values),
            unit=unit,
            scope_ids=tuple(sorted(scope_ids, key=str)),
        )

    @staticmethod
    def _resample(points: tuple[Point2D, ...], count: int) -> tuple[Point2D, ...]:
        lengths = [0.0]
        for start, end in zip(points, points[1:]):
            lengths.append(lengths[-1] + hypot(end.x - start.x, end.y - start.y))
        total = lengths[-1]
        if total == 0.0:
            raise ValueError("Cannot compare a zero-length profile")
        samples = []
        for index in range(count):
            distance = total * index / (count - 1)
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
    def _apply_2d(transform: RigidTransform2D, point: Point2D) -> Point2D:
        cosine, sine = cos(transform.rotation_radians), sin(transform.rotation_radians)
        return Point2D(
            cosine * point.x - sine * point.y + transform.translation_x,
            sine * point.x + cosine * point.y + transform.translation_y,
        )

    @classmethod
    def _apply_3d(cls, transform: Transform3D, point: Point3D) -> Point3D:
        rotated = cls._rotate(transform.rotation, point)
        return Point3D(
            rotated.x + transform.translation.x,
            rotated.y + transform.translation.y,
            rotated.z + transform.translation.z,
        )

    @staticmethod
    def _rotate(rotation: Quaternion, point: Point3D) -> Point3D:
        vector = (rotation.x, rotation.y, rotation.z)
        dot = vector[0] * point.x + vector[1] * point.y + vector[2] * point.z
        cross = (
            vector[1] * point.z - vector[2] * point.y,
            vector[2] * point.x - vector[0] * point.z,
            vector[0] * point.y - vector[1] * point.x,
        )
        scale = rotation.w * rotation.w - sum(value * value for value in vector)
        return Point3D(
            scale * point.x + 2.0 * dot * vector[0] + 2.0 * rotation.w * cross[0],
            scale * point.y + 2.0 * dot * vector[1] + 2.0 * rotation.w * cross[1],
            scale * point.z + 2.0 * dot * vector[2] + 2.0 * rotation.w * cross[2],
        )

    @staticmethod
    def _squared_distance(first: Point3D, second: Point3D) -> float:
        return (first.x - second.x) ** 2 + (first.y - second.y) ** 2 + (first.z - second.z) ** 2
