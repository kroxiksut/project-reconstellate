"""Application service for generic profile-derived technical drawings."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from reconstellate_core.geometry2d import CurveLoop2D, Point2D, ProfileContour2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.technical_illustration import (
    ContourPrimitive,
    DimensionPrimitive,
    DrawingScale,
    HatchingPrimitive,
    IllustrationSheet,
    IllustrationStyle,
    LabelPrimitive,
    LineSegment2D,
    SectionPrimitive,
    TechnicalIllustrationScene,
)
from reconstellate_core.units import LengthUnit


class IllustrationStyleProvider(Protocol):
    provider_id: str
    provider_version: str

    def style(self) -> IllustrationStyle: ...


class TechnicalIllustrationService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_profile_scene(
        self,
        source_entity_id: EntityId,
        source_revision_id: EntityId,
        coordinate_frame_id: EntityId,
        contour: ProfileContour2D,
        unit: LengthUnit,
        style: IllustrationStyle,
        sheet: IllustrationSheet,
        scale: DrawingScale,
        *,
        title: str,
        export_parameters: tuple[Parameter, ...] = (),
    ) -> TechnicalIllustrationScene:
        if unit in {LengthUnit.PIXEL, LengthUnit.UNITLESS}:
            raise ValueError("Technical illustration requires physical source units")
        if not isinstance(contour.geometry, CurveLoop2D):
            raise ValueError("Section and hatching require a closed material contour")
        points = contour.geometry.points
        minimum_x = min(point.x for point in points)
        maximum_x = max(point.x for point in points)
        minimum_y = min(point.y for point in points)
        maximum_y = max(point.y for point in points)
        if minimum_x == maximum_x or minimum_y == maximum_y:
            raise ValueError("Technical illustration contour must have non-zero area bounds")
        hatch_segments = _horizontal_hatching(points, style.hatch_spacing)
        offset = style.dimension_offset
        primitives = (
            SectionPrimitive(self._id_factory(), 1, points, style.section_fill),
            ContourPrimitive(self._id_factory(), 2, points, True, style.contour_stroke_width),
            HatchingPrimitive(self._id_factory(), 3, hatch_segments, style.hatch_stroke_width),
            DimensionPrimitive(
                self._id_factory(),
                4,
                LineSegment2D(
                    Point2D(minimum_x, minimum_y - offset),
                    Point2D(maximum_x, minimum_y - offset),
                ),
                f"{maximum_x - minimum_x:g} {unit.value}",
                style.dimension_stroke_width,
            ),
            DimensionPrimitive(
                self._id_factory(),
                5,
                LineSegment2D(
                    Point2D(maximum_x + offset, minimum_y),
                    Point2D(maximum_x + offset, maximum_y),
                ),
                f"{maximum_y - minimum_y:g} {unit.value}",
                style.dimension_stroke_width,
            ),
            LabelPrimitive(
                self._id_factory(),
                6,
                Point2D(minimum_x, maximum_y + offset),
                title,
                style.font_family,
                style.font_size,
            ),
            LabelPrimitive(
                self._id_factory(),
                7,
                Point2D(maximum_x, maximum_y + offset),
                f"Scale {scale.label}",
                style.font_family,
                style.font_size,
            ),
        )
        now = self._clock()
        ordered_parameters = tuple(sorted(export_parameters, key=lambda item: item.name))
        provenance = Provenance(
            "technical-illustration.profile-scene",
            "reconstellate-technical-illustration",
            parent_ids=(source_revision_id, style.id),
            implementation_version="1.0",
            parameters=ordered_parameters,
            created_at=now,
        )
        return TechnicalIllustrationScene(
            self._id_factory(),
            source_entity_id,
            source_revision_id,
            coordinate_frame_id,
            style.id,
            scale,
            sheet,
            primitives,
            ordered_parameters,
            provenance,
            now,
        )


def _horizontal_hatching(polygon: tuple[Point2D, ...], spacing: float) -> tuple[LineSegment2D, ...]:
    minimum_y = min(point.y for point in polygon)
    maximum_y = max(point.y for point in polygon)
    scanlines = []
    y = minimum_y + spacing / 2.0
    while y < maximum_y and len(scanlines) < 10000:
        scanlines.append(y)
        y += spacing
    if not scanlines:
        scanlines.append((minimum_y + maximum_y) / 2.0)
    segments: list[LineSegment2D] = []
    closed = (*polygon[1:], polygon[0])
    for scan_y in scanlines:
        intersections = []
        for first, second in zip(polygon, closed, strict=True):
            crosses = (first.y <= scan_y < second.y) or (second.y <= scan_y < first.y)
            if not crosses:
                continue
            ratio = (scan_y - first.y) / (second.y - first.y)
            intersections.append(first.x + ratio * (second.x - first.x))
        intersections.sort()
        for first_x, second_x in zip(intersections[::2], intersections[1::2], strict=False):
            if first_x < second_x:
                segments.append(LineSegment2D(Point2D(first_x, scan_y), Point2D(second_x, scan_y)))
    if not segments:
        raise ValueError("Unable to hatch the supplied material contour")
    return tuple(segments)
