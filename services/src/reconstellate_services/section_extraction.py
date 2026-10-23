"""Dependency-free triangle-plane extraction and section-family services."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable
from datetime import UTC, datetime
from math import ceil, cos, sin, sqrt

from reconstellate_core.alignment import (
    AlignmentContextKind,
    AlignmentContextProjection,
    AlignmentPrimitive3D,
    AlignmentPrimitiveKind,
)
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.geometry3d_ops import (
    add,
    apply_transform,
    cross,
    dot,
    norm,
    normalize,
    scale,
    subtract,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_lifecycle import EvidenceKind, EvidenceRef, ObservedProfileV2
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.section_evidence import SectionProfileEvidence
from reconstellate_core.section_extraction import (
    ProfileSeries,
    ProfileSeriesEntry,
    SectionBoundary,
    SectionBoundaryRole,
    SectionCandidate,
    SectionCandidateStatus,
    SectionDefinition,
    SectionExtractionInput,
    SectionExtractionResult,
    SectionFamilyDefinition,
    SectionFamilyKind,
    SectionPath,
    SectionPathStatus,
    SectionPlane3D,
    SectionSourceKind,
    SectionThicknessSample,
    ThicknessSampleStatus,
)
from reconstellate_core.units import LengthUnit


class SectionDefinitionService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create(
        self,
        source_kind: SectionSourceKind,
        source_entity_id: EntityId,
        source_revision_id: EntityId,
        orientation_revision_id: EntityId,
        alignment: AlignmentContextProjection,
        plane: SectionPlane3D,
        length_unit: LengthUnit,
        intersection_tolerance: float,
        *,
        axis_origin: Point3D | None = None,
        axis_direction: Point3D | None = None,
        angle_radians: float | None = None,
        parameters: tuple[Parameter, ...] = (),
        evidence_ids: tuple[EntityId, ...] = (),
    ) -> SectionDefinition:
        if alignment.context_kind is not AlignmentContextKind.SECTION_FRAME:
            raise ValueError("Section definition requires a section-frame alignment projection")
        if alignment.context_parent_id != orientation_revision_id:
            raise ValueError("Section frame does not reference the selected orientation revision")
        now = self._clock()
        revision_id = self._id_factory()
        provenance = Provenance(
            "section-definition.create",
            "reconstellate-section-extraction",
            parent_ids=tuple(
                sorted(
                    {source_revision_id, orientation_revision_id, alignment.id, *evidence_ids},
                    key=str,
                )
            ),
            implementation_version="1.0",
            parameters=tuple(sorted(parameters, key=lambda item: item.name)),
            created_at=now,
        )
        return SectionDefinition(
            self._id_factory(),
            revision_id,
            1,
            None,
            source_kind,
            source_entity_id,
            source_revision_id,
            alignment.transform.source_frame_id,
            alignment.transform.target_frame_id,
            orientation_revision_id,
            alignment.id,
            plane,
            axis_origin,
            axis_direction,
            angle_radians,
            length_unit,
            intersection_tolerance,
            tuple(sorted(parameters, key=lambda item: item.name)),
            provenance,
            now,
        )

    def create_from_shared_primitives(
        self,
        source_kind: SectionSourceKind,
        source_entity_id: EntityId,
        source_revision_id: EntityId,
        orientation_revision_id: EntityId,
        alignment: AlignmentContextProjection,
        plane_primitive: AlignmentPrimitive3D,
        length_unit: LengthUnit,
        intersection_tolerance: float,
        *,
        axis_primitive: AlignmentPrimitive3D | None = None,
        parameters: tuple[Parameter, ...] = (),
    ) -> SectionDefinition:
        if plane_primitive.kind not in {
            AlignmentPrimitiveKind.PLANE_NORMAL,
            AlignmentPrimitiveKind.SURFACE_REGION,
        }:
            raise ValueError("Manual section plane requires shared plane/normal picking")
        if plane_primitive.primary_direction is None:
            raise ValueError("Section plane primitive requires a normal")
        if (
            axis_primitive is not None
            and axis_primitive.kind is not AlignmentPrimitiveKind.LINE_AXIS
        ):
            raise ValueError("Section axis requires shared line/axis picking")
        axis_direction = None if axis_primitive is None else axis_primitive.primary_direction
        return self.create(
            source_kind,
            source_entity_id,
            source_revision_id,
            orientation_revision_id,
            alignment,
            SectionPlane3D(plane_primitive.anchor, plane_primitive.primary_direction),
            length_unit,
            intersection_tolerance,
            axis_origin=None if axis_primitive is None else axis_primitive.anchor,
            axis_direction=axis_direction,
            parameters=parameters,
            evidence_ids=tuple(
                sorted(
                    {
                        plane_primitive.id,
                        *((axis_primitive.id,) if axis_primitive is not None else ()),
                    },
                    key=str,
                )
            ),
        )


class SectionFamilyService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def expand(self, family: SectionFamilyDefinition) -> tuple[SectionDefinition, ...]:
        if family.kind is SectionFamilyKind.RADIAL:
            angles = self._angles(family)
            planes = tuple(
                (
                    SectionPlane3D(
                        family.axis_origin,
                        normalize(
                            _rotate_around_axis(
                                family.reference_normal, family.axis_direction, angle
                            )
                        ),
                    ),
                    angle,
                )
                for angle in angles
            )
        else:
            planes = tuple(
                (
                    SectionPlane3D(
                        add(family.axis_origin, scale(family.axis_direction, offset)),
                        family.axis_direction,
                    ),
                    None,
                )
                for offset in family.offsets
            )
        if len(planes) > family.resource_budget.maximum_sections:
            raise ValueError("Section family exceeds its section-count budget")
        definitions = []
        for plane, angle in planes:
            now = self._clock()
            revision_id = self._id_factory()
            provenance = Provenance(
                "section-family.expand",
                "reconstellate-section-extraction",
                parent_ids=(
                    family.id,
                    family.source_revision_id,
                    family.orientation_revision_id,
                    family.alignment_projection_id,
                ),
                implementation_version="1.0",
                parameters=(Parameter("family_kind", family.kind.value),),
                created_at=now,
            )
            definitions.append(
                SectionDefinition(
                    self._id_factory(),
                    revision_id,
                    1,
                    None,
                    family.source_kind,
                    family.source_entity_id,
                    family.source_revision_id,
                    family.source_frame_id,
                    family.section_frame_id,
                    family.orientation_revision_id,
                    family.alignment_projection_id,
                    plane,
                    family.axis_origin,
                    family.axis_direction,
                    angle,
                    family.length_unit,
                    family.intersection_tolerance,
                    (Parameter("family_id", str(family.id)),),
                    provenance,
                    now,
                )
            )
        return tuple(definitions)

    @staticmethod
    def _angles(family: SectionFamilyDefinition) -> tuple[float, ...]:
        if family.adaptive_sampling:
            count = min(family.resource_budget.maximum_sections, 12)
            if count == 1:
                return (family.angle_start_radians,)
            step = (family.angle_end_radians - family.angle_start_radians) / (count - 1)
        else:
            assert family.angle_step_radians is not None
            step = family.angle_step_radians
            count = int(ceil((family.angle_end_radians - family.angle_start_radians) / step)) + 1
        return tuple(
            min(family.angle_start_radians + index * step, family.angle_end_radians)
            for index in range(count)
        )


class BaselineSectionExtractionService:
    backend_id = "reconstellate-triangle-plane-baseline"
    backend_version = "1.0"

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def extract(
        self,
        definition: SectionDefinition,
        source: SectionExtractionInput,
    ) -> SectionExtractionResult:
        if (source.source_entity_id, source.source_revision_id) != (
            definition.source_entity_id,
            definition.source_revision_id,
        ):
            raise ValueError("Section input does not match the exact source revision")
        if definition.source_kind is SectionSourceKind.MESH_OBJECT and len(source.meshes) != 1:
            raise ValueError("Mesh-object section requires exactly one mesh input")
        segments: list[_Segment] = []
        coplanar_count = 0
        residuals: list[float] = []
        triangle_offset = 0
        for mesh in source.meshes:
            if mesh.transform_to_source.target_frame_id != definition.source_frame_id:
                raise ValueError("Section mesh transform does not target the source frame")
            fracture = set(mesh.fracture_triangle_indices)
            transformed = tuple(
                apply_transform(mesh.transform_to_source, point) for point in mesh.geometry.vertices
            )
            for local_index, triangle in enumerate(mesh.geometry.triangles):
                points = (
                    transformed[triangle[0]],
                    transformed[triangle[1]],
                    transformed[triangle[2]],
                )
                result = _intersect_triangle(
                    points, definition.plane, definition.intersection_tolerance
                )
                if result is None:
                    continue
                if result == ():
                    coplanar_count += 1
                    continue
                if len(result) != 2:
                    continue
                first, second = result[0], result[1]
                residuals.extend(
                    abs(dot(subtract(point, definition.plane.origin), definition.plane.normal))
                    for point in result
                )
                segments.append(
                    _Segment(
                        first,
                        second,
                        triangle_offset + local_index,
                        local_index in fracture,
                    )
                )
            triangle_offset += len(mesh.geometry.triangles)
        paths = _build_paths(segments, definition)
        boundaries = self._boundaries(paths)
        thickness = self._thickness(paths, boundaries, definition.length_unit)
        candidate = self._candidate(
            definition,
            paths,
            boundaries,
            thickness,
            residuals,
            coplanar_count,
        )
        now = self._clock()
        provenance = Provenance(
            "section-extraction.result",
            self.backend_id,
            parent_ids=(definition.revision_id, candidate.id),
            implementation_version=self.backend_version,
            parameters=definition.parameters,
            uncertainty=candidate.uncertainty,
            created_at=now,
        )
        return SectionExtractionResult(
            self._id_factory(),
            definition.revision_id,
            candidate,
            self.backend_id,
            self.backend_version,
            provenance,
            now,
        )

    def _boundaries(self, paths: tuple[SectionPath, ...]) -> tuple[SectionBoundary, ...]:
        ranked = sorted(range(len(paths)), key=lambda index: paths[index].length, reverse=True)
        boundaries = []
        for rank, path_index in enumerate(ranked):
            path = paths[path_index]
            if not path.closed:
                role = SectionBoundaryRole.AMBIGUOUS
            elif rank == 0:
                role = SectionBoundaryRole.EXTERIOR
            elif rank == 1:
                role = SectionBoundaryRole.INTERIOR
            else:
                role = SectionBoundaryRole.AMBIGUOUS
            support = 1.0 if path.status is SectionPathStatus.CONTINUOUS else 0.5
            boundaries.append(SectionBoundary(self._id_factory(), path_index, role, support))
        return tuple(sorted(boundaries, key=lambda item: item.path_index))

    @staticmethod
    def _thickness(
        paths: tuple[SectionPath, ...],
        boundaries: tuple[SectionBoundary, ...],
        unit: LengthUnit,
    ) -> tuple[SectionThicknessSample, ...]:
        exterior = next(
            (item for item in boundaries if item.role is SectionBoundaryRole.EXTERIOR), None
        )
        interior = next(
            (item for item in boundaries if item.role is SectionBoundaryRole.INTERIOR), None
        )
        if exterior is None or interior is None:
            return ()
        outer_points = paths[exterior.path_index].points_2d
        inner_path = paths[interior.path_index]
        samples = []
        coordinate = 0.0
        for index, point in enumerate(inner_path.points_2d):
            if index:
                coordinate += _distance_2d(inner_path.points_2d[index - 1], point)
            distance = min(_distance_2d(point, outer) for outer in outer_points)
            status = (
                ThicknessSampleStatus.FRACTURE_CONTAMINATED
                if inner_path.status is SectionPathStatus.FRACTURE_CONTAMINATED
                else ThicknessSampleStatus.OBSERVED
            )
            samples.append(
                SectionThicknessSample(
                    coordinate,
                    distance
                    if status is ThicknessSampleStatus.OBSERVED and distance > 0.0
                    else None,
                    unit,
                    status if distance > 0.0 else ThicknessSampleStatus.AMBIGUOUS,
                )
            )
        return tuple(samples)

    def _candidate(
        self,
        definition: SectionDefinition,
        paths: tuple[SectionPath, ...],
        boundaries: tuple[SectionBoundary, ...],
        thickness: tuple[SectionThicknessSample, ...],
        residuals: list[float],
        coplanar_count: int,
    ) -> SectionCandidate:
        total_length = sum(item.length for item in paths)
        continuity = (
            sum(item.length for item in paths if item.status is SectionPathStatus.CONTINUOUS)
            / total_length
            if total_length
            else 0.0
        )
        rms = sqrt(sum(item * item for item in residuals) / len(residuals)) if residuals else 0.0
        radius_consistency = _radius_consistency(paths, definition)
        reasons = []
        if not paths:
            reasons.append("no_intersection")
        if coplanar_count:
            reasons.append("coplanar_triangles_ignored")
        if any(item.status is SectionPathStatus.AMBIGUOUS for item in paths):
            reasons.append("branched_intersection")
        if any(item.status is SectionPathStatus.GAP for item in paths):
            reasons.append("open_gap")
        if any(item.status is SectionPathStatus.FRACTURE_CONTAMINATED for item in paths):
            reasons.append("fracture_contamination")
        status = (
            SectionCandidateStatus.INVALID
            if not paths
            else SectionCandidateStatus.DEGENERATE
            if coplanar_count or reasons
            else SectionCandidateStatus.VALID
        )
        now = self._clock()
        provenance = Provenance(
            "section-extraction.triangle-plane",
            self.backend_id,
            parent_ids=(definition.revision_id,),
            implementation_version=self.backend_version,
            parameters=definition.parameters,
            uncertainty=Uncertainty(confidence=continuity, standard_deviation=rms),
            created_at=now,
        )
        return SectionCandidate(
            self._id_factory(),
            definition.revision_id,
            paths,
            boundaries,
            thickness,
            total_length,
            continuity,
            continuity,
            radius_consistency,
            rms,
            Uncertainty(confidence=continuity, standard_deviation=rms),
            status,
            tuple(sorted(set(reasons))),
            provenance,
        )


class ProfileSeriesService:
    def __init__(
        self,
        family_service: SectionFamilyService,
        extractor: BaselineSectionExtractionService,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._family_service = family_service
        self._extractor = extractor
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def run(
        self,
        family: SectionFamilyDefinition,
        source: SectionExtractionInput,
    ) -> tuple[ProfileSeries, tuple[SectionExtractionResult, ...]]:
        definitions = self._family_service.expand(family)
        results = tuple(self._extractor.extract(item, source) for item in definitions)
        entries = tuple(
            ProfileSeriesEntry(
                index,
                definition.revision_id,
                definition.angle_radians,
                result.id,
                result.candidate.id,
                result.candidate.status,
            )
            for index, (definition, result) in enumerate(
                zip(definitions, results, strict=True), start=1
            )
        )
        now = self._clock()
        provenance = Provenance(
            "section-family.profile-series",
            "reconstellate-section-extraction",
            parent_ids=(family.id, *(result.id for result in results)),
            implementation_version="1.0",
            created_at=now,
        )
        return ProfileSeries(self._id_factory(), family.id, entries, provenance, now), results


class SectionProfileConversionService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def convert(
        self,
        definition: SectionDefinition,
        result: SectionExtractionResult,
        alignment: AlignmentContextProjection,
        *,
        path_index: int,
    ) -> tuple[ObservedProfileV2, SectionProfileEvidence]:
        if result.definition_revision_id != definition.revision_id:
            raise ValueError("Section result and definition revisions differ")
        if alignment.id != definition.alignment_projection_id:
            raise ValueError("Section conversion requires the definition alignment")
        if result.candidate.status is SectionCandidateStatus.INVALID:
            raise ValueError("Invalid section candidate cannot become an observed profile")
        if path_index < 0 or path_index >= len(result.candidate.paths):
            raise ValueError("Selected section path does not exist")
        path = result.candidate.paths[path_index]
        points = path.points_2d
        if path.closed and points[0] == points[-1]:
            points = points[:-1]
        profile_id = self._id_factory()
        evidence_id = self._id_factory()
        observed_id = self._id_factory()
        now = self._clock()
        profile = Profile2D(
            profile_id,
            Curve2D(points, closed=path.closed),
            definition.length_unit,
            definition.section_frame_id,
        )
        evidence_provenance = Provenance(
            "section-profile.evidence",
            "reconstellate-section-extraction",
            parent_ids=(
                definition.source_revision_id,
                definition.revision_id,
                result.candidate.id,
                alignment.id,
            ),
            implementation_version="1.0",
            uncertainty=result.candidate.uncertainty,
            created_at=now,
        )
        evidence = SectionProfileEvidence(
            evidence_id,
            definition.source_entity_id,
            definition.source_revision_id,
            definition.id,
            definition.revision_id,
            definition.source_frame_id,
            definition.section_frame_id,
            alignment.transform.id,
            evidence_provenance,
        )
        observed_provenance = Provenance(
            "section-profile.observe",
            "reconstellate-section-extraction",
            parent_ids=(profile.id, evidence.id, result.candidate.id),
            implementation_version="1.0",
            uncertainty=result.candidate.uncertainty,
            created_at=now,
        )
        observed = ObservedProfileV2(
            observed_id,
            profile,
            EvidenceRef(EvidenceKind.SECTION_PROFILE, evidence.id),
            observed_provenance,
        )
        return observed, evidence


class _Segment:
    __slots__ = ("first", "second", "triangle_index", "fracture")

    def __init__(
        self,
        first: Point3D,
        second: Point3D,
        triangle_index: int,
        fracture: bool,
    ) -> None:
        self.first = first
        self.second = second
        self.triangle_index = triangle_index
        self.fracture = fracture


def _intersect_triangle(
    points: tuple[Point3D, Point3D, Point3D],
    plane: SectionPlane3D,
    tolerance: float,
) -> tuple[Point3D, ...] | None:
    distances = tuple(dot(subtract(point, plane.origin), plane.normal) for point in points)
    if all(abs(value) <= tolerance for value in distances):
        return ()
    if all(value > tolerance for value in distances) or all(
        value < -tolerance for value in distances
    ):
        return None
    intersections = []
    for first_index, second_index in ((0, 1), (1, 2), (2, 0)):
        first, second = points[first_index], points[second_index]
        first_distance, second_distance = distances[first_index], distances[second_index]
        if abs(first_distance) <= tolerance:
            intersections.append(first)
        if first_distance * second_distance < -(tolerance * tolerance):
            ratio = first_distance / (first_distance - second_distance)
            intersections.append(add(first, scale(subtract(second, first), ratio)))
    unique = _unique_points(intersections, tolerance)
    if len(unique) < 2:
        return None
    if len(unique) > 2:
        return max(
            ((first, second) for first in unique for second in unique if first != second),
            key=lambda pair: norm(subtract(pair[0], pair[1])),
        )
    return unique[0], unique[1]


def _unique_points(points: list[Point3D], tolerance: float) -> tuple[Point3D, ...]:
    unique = []
    for point in points:
        if not any(norm(subtract(point, existing)) <= tolerance for existing in unique):
            unique.append(point)
    return tuple(unique)


def _build_paths(
    segments: list[_Segment], definition: SectionDefinition
) -> tuple[SectionPath, ...]:
    if not segments:
        return ()
    nodes: list[Point3D] = []

    def node_index(point: Point3D) -> int:
        for index, existing in enumerate(nodes):
            if norm(subtract(point, existing)) <= definition.intersection_tolerance:
                return index
        nodes.append(point)
        return len(nodes) - 1

    edges = []
    adjacency: dict[int, list[int]] = defaultdict(list)
    for segment in segments:
        first, second = node_index(segment.first), node_index(segment.second)
        edge_index = len(edges)
        edges.append((first, second, segment))
        adjacency[first].append(edge_index)
        adjacency[second].append(edge_index)
    unused = set(range(len(edges)))
    first_axis, second_axis = _plane_basis(definition.plane.normal)
    paths = []
    while unused:
        component = _edge_component(min(unused), edges, adjacency)
        component &= unused
        component_nodes = {value for edge in component for value in edges[edge][:2]}
        branching = any(
            sum(edge in component for edge in adjacency[node]) > 2 for node in component_nodes
        )
        endpoints = sorted(
            node
            for node in component_nodes
            if sum(edge in component for edge in adjacency[node]) == 1
        )
        start = endpoints[0] if endpoints else min(component_nodes)
        ordered_nodes = [start]
        ordered_edges = []
        current = start
        while True:
            options = sorted(
                edge for edge in adjacency[current] if edge in component and edge in unused
            )
            if not options:
                break
            edge_index = options[0]
            unused.remove(edge_index)
            ordered_edges.append(edge_index)
            first, second, _ = edges[edge_index]
            current = second if first == current else first
            ordered_nodes.append(current)
            if current == start:
                break
        points = tuple(nodes[index] for index in ordered_nodes)
        closed = ordered_nodes[-1] == start
        length = sum(
            norm(subtract(points[index], points[index - 1])) for index in range(1, len(points))
        )
        fracture = any(edges[index][2].fracture for index in ordered_edges)
        status = (
            SectionPathStatus.AMBIGUOUS
            if branching or component - set(ordered_edges)
            else SectionPathStatus.FRACTURE_CONTAMINATED
            if fracture
            else SectionPathStatus.CONTINUOUS
            if closed
            else SectionPathStatus.GAP
        )
        projected = tuple(
            Point2D(
                dot(subtract(point, definition.plane.origin), first_axis),
                dot(subtract(point, definition.plane.origin), second_axis),
            )
            for point in points
        )
        paths.append(
            SectionPath(
                points,
                projected,
                closed,
                length,
                status,
                tuple(sorted(edges[index][2].triangle_index for index in ordered_edges)),
            )
        )
    return tuple(sorted(paths, key=lambda item: (-item.length, item.triangle_indices)))


def _edge_component(
    start: int,
    edges: list[tuple[int, int, _Segment]],
    adjacency: dict[int, list[int]],
) -> set[int]:
    found = set()
    queue = deque((start,))
    while queue:
        edge_index = queue.popleft()
        if edge_index in found:
            continue
        found.add(edge_index)
        first, second, _ = edges[edge_index]
        queue.extend(adjacency[first])
        queue.extend(adjacency[second])
    return found


def _plane_basis(normal: Point3D) -> tuple[Point3D, Point3D]:
    trial = Point3D(1.0, 0.0, 0.0) if abs(normal.x) < 0.9 else Point3D(0.0, 1.0, 0.0)
    first = normalize(cross(normal, trial))
    return first, normalize(cross(normal, first))


def _radius_consistency(
    paths: tuple[SectionPath, ...], definition: SectionDefinition
) -> float | None:
    if definition.axis_origin is None or definition.axis_direction is None:
        return None
    radii = tuple(
        norm(
            cross(
                subtract(point, definition.axis_origin),
                definition.axis_direction,
            )
        )
        for path in paths
        for point in path.points_3d
    )
    if not radii:
        return None
    average = sum(radii) / len(radii)
    if average <= 1e-15:
        return 0.0
    deviation = sqrt(sum((value - average) ** 2 for value in radii) / len(radii))
    return max(0.0, min(1.0, 1.0 - deviation / average))


def _distance_2d(first: Point2D, second: Point2D) -> float:
    return sqrt((first.x - second.x) ** 2 + (first.y - second.y) ** 2)


def _rotate_around_axis(vector: Point3D, axis: Point3D, angle: float) -> Point3D:
    return add(
        add(scale(vector, cos(angle)), scale(cross(axis, vector), sin(angle))),
        scale(axis, dot(axis, vector) * (1.0 - cos(angle))),
    )
