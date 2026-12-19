"""Dependency-free profile descriptor backends for candidate retrieval."""

from __future__ import annotations

from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.profile_descriptors import DescriptorValue


class BoundingBoxOutlineDescriptorBackend:
    """Scale-, unit- and position-invariant outline summary of one profile.

    The profile is read in its stored frame: height runs along ``+y`` and the material
    extends towards ``+x`` from the leftmost point. Every value lies in ``[0, 1]``:

    - ``aspect``: height divided by height plus width, so a tall vessel lies near ``1``
      and a flat bowl near ``0``;
    - ``bottom_reach``: how far the outline reaches at its lowest height, as a share of
      the full width;
    - ``reach_01`` ... ``reach_08``: the same share at eight heights spaced evenly between
      the lowest and the highest point.

    The axis of revolution is not part of a profile's geometry, so the values are relative
    to the outline's own extent and carry no absolute radius. A profile of zero width or
    zero height (every point on one horizontal or vertical line) has no outline and is
    refused.
    """

    descriptor_name = "bbox-outline-summary"
    descriptor_version = "1.0"
    implementation_id = "bbox-outline-summary"

    def __init__(self, interior_sample_count: int = 8) -> None:
        if interior_sample_count < 1:
            raise ValueError("Outline descriptor requires at least one interior sample")
        self.interior_sample_count = interior_sample_count

    def describe(self, profile: Profile2D) -> tuple[DescriptorValue, ...]:
        points = profile.geometry.points
        segments = list(zip(points, points[1:]))
        if profile.geometry.closed:
            segments.append((points[-1], points[0]))
        x_min = min(point.x for point in points)
        x_max = max(point.x for point in points)
        y_min = min(point.y for point in points)
        y_max = max(point.y for point in points)
        width = x_max - x_min
        height = y_max - y_min
        if width <= 0.0 or height <= 0.0:
            raise ValueError(
                "Profile outline has no two-dimensional extent; it cannot be described"
            )

        def reach(y: float) -> float:
            """The rightmost point of the outline at height ``y``, relative to its width."""
            crossings = [point.x for point in points if point.y == y]
            for start, end in segments:
                if start.y < y < end.y or end.y < y < start.y:
                    crossings.append(
                        start.x + (end.x - start.x) * (y - start.y) / (end.y - start.y)
                    )
            return (max(crossings) - x_min) / width

        values = {"aspect": height / (height + width), "bottom_reach": reach(y_min)}
        count = self.interior_sample_count
        for index in range(1, count + 1):
            values[f"reach_{index:02d}"] = reach(y_min + height * index / (count + 1))
        return tuple(DescriptorValue(name, values[name]) for name in sorted(values))
