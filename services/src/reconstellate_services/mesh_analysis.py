"""Dependency-free mesh features, circle fitting and orientation baseline services."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable
from datetime import UTC, datetime
from math import atan2, cos, pi, sin, sqrt
from statistics import median

from reconstellate_core.geometry3d import Point3D
from reconstellate_core.geometry3d_ops import (
    add,
    angle_between,
    cross,
    dot,
    norm,
    normalize,
    scale,
    subtract,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_analysis import (
    BoundaryPath3D,
    CircleRefinementResult,
    CircularPatchCandidate,
    ConnectedMeshComponent,
    IndexedDirection3D,
    LocalCurvatureSample,
    MeshFeatureSet,
    OrientationAnalysisRequest,
    OrientationAnalysisResult,
    OrientationCandidate,
    OrientationCandidateKind,
    OrientationCandidateStatus,
    OrientationUseAuthorization,
    OrientationUseMode,
    PlanarRegionCandidate,
    PrincipalFrame3D,
    ThreePointCircleSeed,
)
from reconstellate_core.mesh_workspace import MeshGeometry, MeshObject
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty


class MeshFeatureExtractionService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))

    def extract(
        self,
        mesh_object: MeshObject,
        geometry: MeshGeometry,
        *,
        planar_angle_tolerance_radians: float = 0.08726646259971647,
        circular_residual_ratio: float = 0.02,
    ) -> MeshFeatureSet:
        if (
            geometry.bounds != mesh_object.bounds
            or len(geometry.vertices) != mesh_object.vertex_count
            or len(geometry.triangles) != mesh_object.triangle_count
        ):
            raise ValueError("Feature geometry does not match mesh object snapshot")
        if not 0.0 < planar_angle_tolerance_radians < pi / 2.0:
            raise ValueError("Planar angle tolerance must be within (0, π/2)")
        if not 0.0 < circular_residual_ratio < 1.0:
            raise ValueError("Circular residual ratio must be within (0, 1)")

        triangle_normals, raw_normals = _triangle_normals(geometry)
        edge_map = _edge_map(geometry)
        adjacency = _triangle_adjacency(edge_map, len(geometry.triangles))
        components = _connected_components(adjacency)
        boundaries = _boundary_paths(edge_map)
        vertex_normals = _vertex_normals(geometry, raw_normals)
        principal_frame = _principal_frame(geometry.vertices)
        curvature = _local_curvature(geometry, triangle_normals)
        planar_regions = _planar_regions(
            geometry,
            triangle_normals,
            adjacency,
            planar_angle_tolerance_radians,
        )
        circular_patches = _circular_patches(
            geometry,
            boundaries,
            circular_residual_ratio,
        )
        provenance = Provenance(
            method_id="mesh.features.baseline",
            implementation_id="reconstellate-mesh-analysis",
            implementation_version="1.0",
            parent_ids=(mesh_object.id,),
            parameters=(
                Parameter("circular_residual_ratio", circular_residual_ratio),
                Parameter("planar_angle_tolerance_radians", planar_angle_tolerance_radians),
            ),
            created_at=self._clock(),
        )
        return MeshFeatureSet(
            mesh_object_id=mesh_object.id,
            components=components,
            boundaries=boundaries,
            triangle_normals=triangle_normals,
            vertex_normals=vertex_normals,
            principal_frame=principal_frame,
            local_curvature=curvature,
            planar_regions=planar_regions,
            circular_patches=circular_patches,
            provenance=provenance,
        )


class ThreePointCircleService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_seed(
        self,
        mesh_object_id: EntityId,
        points: tuple[Point3D, Point3D, Point3D],
        evidence_ids: tuple[EntityId, EntityId, EntityId],
        *,
        minimum_arc_span_radians: float = 0.08726646259971647,
        minimum_conditioning: float = 1e-3,
    ) -> ThreePointCircleSeed:
        center, normal, radius, span, conditioning = _circle_from_three_points(points)
        if conditioning < minimum_conditioning:
            raise ValueError("Three-point circle seed is near-collinear or ill-conditioned")
        if span < minimum_arc_span_radians:
            raise ValueError("Three-point circle seed arc span is too short")
        now = self._clock()
        provenance = Provenance(
            method_id="mesh.circle.three-point-seed",
            implementation_id="reconstellate-mesh-analysis",
            implementation_version="1.0",
            parent_ids=(mesh_object_id, *evidence_ids),
            parameters=(
                Parameter("minimum_arc_span_radians", minimum_arc_span_radians),
                Parameter("minimum_conditioning", minimum_conditioning),
            ),
            created_at=now,
        )
        return ThreePointCircleSeed(
            id=self._id_factory(),
            mesh_object_id=mesh_object_id,
            points=points,
            evidence_ids=evidence_ids,
            center=center,
            normal=normal,
            radius=radius,
            arc_span_radians=span,
            conditioning=conditioning,
            provenance=provenance,
        )

    def refine(
        self,
        seed: ThreePointCircleSeed,
        samples: tuple[Point3D, ...],
        *,
        inlier_tolerance: float,
    ) -> CircleRefinementResult:
        if len(samples) < 3:
            raise ValueError("Circle refinement requires at least three samples")
        if inlier_tolerance <= 0.0:
            raise ValueError("Circle refinement tolerance must be positive")
        fitted = _robust_circle_fit(seed, samples)
        center, radius, residuals = fitted
        rms = sqrt(sum(value * value for value in residuals) / len(residuals))
        support = sum(value <= inlier_tolerance for value in residuals) / len(residuals)
        now = self._clock()
        provenance = Provenance(
            method_id="mesh.circle.robust-refine",
            implementation_id="reconstellate-mesh-analysis",
            implementation_version="1.0",
            parent_ids=(seed.id,),
            parameters=(
                Parameter("inlier_tolerance", inlier_tolerance),
                Parameter("sample_count", len(samples)),
            ),
            uncertainty=Uncertainty(confidence=support, standard_deviation=rms),
            created_at=now,
        )
        return CircleRefinementResult(
            id=self._id_factory(),
            seed_id=seed.id,
            center=center,
            normal=seed.normal,
            radius=radius,
            root_mean_square_residual=rms,
            support=support,
            provenance=provenance,
        )


class BaselineOrientationAnalysisService:
    backend_id = "reconstellate-orientation-baseline"
    backend_version = "1.0"

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_request(
        self,
        mesh_object: MeshObject,
        parameters: tuple[Parameter, ...] = (),
    ) -> OrientationAnalysisRequest:
        if mesh_object.length_unit is None:
            raise ValueError("Orientation analysis requires resolved physical mesh units")
        return OrientationAnalysisRequest(
            id=self._id_factory(),
            mesh_object_id=mesh_object.id,
            source_fingerprint=mesh_object.source_fingerprint,
            coordinate_frame_id=mesh_object.coordinate_frame_id,
            length_unit=mesh_object.length_unit,
            backend_id=self.backend_id,
            backend_version=self.backend_version,
            parameters=tuple(sorted(parameters, key=lambda item: item.name)),
            created_at=self._clock(),
        )

    def analyse(
        self,
        request: OrientationAnalysisRequest,
        features: MeshFeatureSet,
    ) -> OrientationAnalysisResult:
        if request.mesh_object_id != features.mesh_object_id:
            raise ValueError("Orientation request and feature set reference different meshes")
        raw: list[tuple[OrientationCandidateKind, Point3D, Point3D, float, float]] = []
        raw.extend(
            (
                (
                    OrientationCandidateKind.AXIS,
                    features.principal_frame.origin,
                    features.principal_frame.first_axis,
                    0.0,
                    1.0,
                ),
                (
                    OrientationCandidateKind.NORMAL,
                    features.principal_frame.origin,
                    features.principal_frame.third_axis,
                    0.0,
                    1.0,
                ),
            )
        )
        for region in features.planar_regions:
            raw.append(
                (
                    OrientationCandidateKind.SUPPORT_PLANE,
                    region.origin,
                    region.normal,
                    region.root_mean_square_residual,
                    region.support,
                )
            )
        for patch in features.circular_patches:
            raw.extend(
                (
                    (
                        OrientationCandidateKind.BOUNDARY_PLANE,
                        patch.center,
                        patch.normal,
                        patch.root_mean_square_residual,
                        patch.support,
                    ),
                    (
                        OrientationCandidateKind.AXIS,
                        patch.center,
                        patch.normal,
                        patch.root_mean_square_residual,
                        patch.support,
                    ),
                )
            )
        raw.sort(key=lambda item: (-item[4], item[3], item[0].value))
        now = self._clock()
        candidates = []
        for index, (kind, anchor, direction, residual, support) in enumerate(raw, start=1):
            same_kind = [item for item in raw if item[0] is kind]
            ambiguous = len(same_kind) > 1 and abs(same_kind[0][4] - same_kind[1][4]) <= 0.05
            status = (
                OrientationCandidateStatus.LOW_SUPPORT
                if support < 0.1
                else OrientationCandidateStatus.AMBIGUOUS
                if ambiguous
                else OrientationCandidateStatus.VALID
            )
            provenance = Provenance(
                method_id=f"mesh.orientation.{kind.value}",
                implementation_id=self.backend_id,
                implementation_version=self.backend_version,
                parent_ids=(request.id, features.mesh_object_id),
                parameters=request.parameters,
                uncertainty=Uncertainty(confidence=support, standard_deviation=residual),
                created_at=now,
            )
            candidates.append(
                OrientationCandidate(
                    id=self._id_factory(),
                    rank=index,
                    kind=kind,
                    anchor=anchor,
                    direction=direction,
                    residual=residual,
                    support=support,
                    status=status,
                    uncertainty=Uncertainty(
                        confidence=support,
                        standard_deviation=residual,
                    ),
                    rejection_reason=None,
                    provenance=provenance,
                )
            )
        return OrientationAnalysisResult(
            id=self._id_factory(),
            request_id=request.id,
            backend_id=self.backend_id,
            backend_version=self.backend_version,
            candidates=tuple(candidates),
            created_at=now,
        )


class OrientationUsageGate:
    @staticmethod
    def require_profile_extraction(authorization: OrientationUseAuthorization) -> None:
        if authorization.mode is OrientationUseMode.IMPORT_POSE:
            raise ValueError(
                "Profile extraction requires accepted orientation or explicit research sweep"
            )


def _triangle_normals(
    geometry: MeshGeometry,
) -> tuple[tuple[IndexedDirection3D, ...], tuple[Point3D, ...]]:
    unit_normals = []
    raw_normals = []
    for index, triangle in enumerate(geometry.triangles):
        first, second, third = (geometry.vertices[item] for item in triangle)
        raw = cross(subtract(second, first), subtract(third, first))
        if norm(raw) <= 1e-15:
            raise ValueError(f"Mesh contains degenerate triangle: {index}")
        raw_normals.append(raw)
        unit_normals.append(IndexedDirection3D(index, normalize(raw)))
    return tuple(unit_normals), tuple(raw_normals)


def _edge_map(geometry: MeshGeometry) -> dict[tuple[int, int], list[int]]:
    result: dict[tuple[int, int], list[int]] = defaultdict(list)
    for triangle_index, triangle in enumerate(geometry.triangles):
        for first, second in (
            (triangle[0], triangle[1]),
            (triangle[1], triangle[2]),
            (triangle[2], triangle[0]),
        ):
            result[_edge(first, second)].append(triangle_index)
    return result


def _edge(first: int, second: int) -> tuple[int, int]:
    return (first, second) if first < second else (second, first)


def _triangle_adjacency(
    edge_map: dict[tuple[int, int], list[int]], triangle_count: int
) -> tuple[tuple[int, ...], ...]:
    neighbours = [set() for _ in range(triangle_count)]
    for owners in edge_map.values():
        for first in owners:
            neighbours[first].update(second for second in owners if second != first)
    return tuple(tuple(sorted(items)) for items in neighbours)


def _connected_components(
    adjacency: tuple[tuple[int, ...], ...],
) -> tuple[ConnectedMeshComponent, ...]:
    pending = set(range(len(adjacency)))
    components = []
    while pending:
        start = min(pending)
        queue = deque((start,))
        found = set()
        while queue:
            item = queue.popleft()
            if item in found:
                continue
            found.add(item)
            pending.discard(item)
            queue.extend(adjacency[item])
        components.append(ConnectedMeshComponent(tuple(sorted(found))))
    return tuple(sorted(components, key=lambda item: item.triangle_indices[0]))


def _boundary_paths(
    edge_map: dict[tuple[int, int], list[int]],
) -> tuple[BoundaryPath3D, ...]:
    boundary_edges = {edge for edge, owners in edge_map.items() if len(owners) == 1}
    neighbours: dict[int, set[int]] = defaultdict(set)
    for first, second in boundary_edges:
        neighbours[first].add(second)
        neighbours[second].add(first)
    paths = []
    while boundary_edges:
        candidates = sorted(
            vertex
            for vertex, adjacent in neighbours.items()
            if len(adjacent) != 2
            and any(_edge(vertex, item) in boundary_edges for item in adjacent)
        )
        start = candidates[0] if candidates else min(min(edge) for edge in boundary_edges)
        path = [start]
        previous: int | None = None
        current = start
        closed = False
        while True:
            options = sorted(
                item
                for item in neighbours[current]
                if item != previous and _edge(current, item) in boundary_edges
            )
            if not options:
                break
            following = options[0]
            boundary_edges.remove(_edge(current, following))
            if following == start:
                closed = True
                break
            path.append(following)
            previous, current = current, following
        paths.append(BoundaryPath3D(tuple(path), closed))
    return tuple(sorted(paths, key=lambda item: item.vertex_indices))


def _vertex_normals(
    geometry: MeshGeometry, raw_normals: tuple[Point3D, ...]
) -> tuple[IndexedDirection3D, ...]:
    sums = [Point3D(0.0, 0.0, 0.0) for _ in geometry.vertices]
    for triangle_index, triangle in enumerate(geometry.triangles):
        for vertex_index in triangle:
            sums[vertex_index] = add(sums[vertex_index], raw_normals[triangle_index])
    try:
        return tuple(
            IndexedDirection3D(index, normalize(value)) for index, value in enumerate(sums)
        )
    except ValueError as error:
        raise ValueError("Mesh contains unused or zero-area vertex normals") from error


def _principal_frame(vertices: tuple[Point3D, ...]) -> PrincipalFrame3D:
    origin = scale(
        Point3D(
            sum(point.x for point in vertices),
            sum(point.y for point in vertices),
            sum(point.z for point in vertices),
        ),
        1.0 / len(vertices),
    )
    centered = tuple(subtract(point, origin) for point in vertices)
    covariance = [
        [
            sum(getattr(point, first) * getattr(point, second) for point in centered)
            / len(centered)
            for second in ("x", "y", "z")
        ]
        for first in ("x", "y", "z")
    ]
    values, vectors = _symmetric_eigen(covariance)
    first = normalize(vectors[0])
    second = normalize(vectors[1])
    third = normalize(cross(first, second))
    return PrincipalFrame3D(origin, first, second, third, values)


def _symmetric_eigen(
    source: list[list[float]],
) -> tuple[tuple[float, float, float], tuple[Point3D, Point3D, Point3D]]:
    matrix = [row[:] for row in source]
    vectors = [[1.0 if row == column else 0.0 for column in range(3)] for row in range(3)]
    for _ in range(40):
        first, second = max(
            ((0, 1), (0, 2), (1, 2)), key=lambda pair: abs(matrix[pair[0]][pair[1]])
        )
        if abs(matrix[first][second]) < 1e-12:
            break
        angle = 0.5 * atan2(
            2.0 * matrix[first][second], matrix[second][second] - matrix[first][first]
        )
        cosine, sine = cos(angle), sin(angle)
        rotation = [[1.0 if row == column else 0.0 for column in range(3)] for row in range(3)]
        rotation[first][first] = rotation[second][second] = cosine
        rotation[first][second] = sine
        rotation[second][first] = -sine
        matrix = _matrix_product(_matrix_product(_transpose(rotation), matrix), rotation)
        vectors = _matrix_product(vectors, rotation)
    pairs = sorted(
        (
            (max(0.0, matrix[index][index]), Point3D(*(vectors[row][index] for row in range(3))))
            for index in range(3)
        ),
        key=lambda item: item[0],
        reverse=True,
    )
    return (
        tuple(item[0] for item in pairs),
        tuple(item[1] for item in pairs),
    )  # type: ignore[return-value]


def _matrix_product(first: list[list[float]], second: list[list[float]]) -> list[list[float]]:
    return [
        [
            sum(first[row][index] * second[index][column] for index in range(3))
            for column in range(3)
        ]
        for row in range(3)
    ]


def _transpose(matrix: list[list[float]]) -> list[list[float]]:
    return [[matrix[column][row] for column in range(3)] for row in range(3)]


def _local_curvature(
    geometry: MeshGeometry, triangle_normals: tuple[IndexedDirection3D, ...]
) -> tuple[LocalCurvatureSample, ...]:
    incident: dict[int, list[Point3D]] = defaultdict(list)
    for triangle_index, triangle in enumerate(geometry.triangles):
        for vertex_index in triangle:
            incident[vertex_index].append(triangle_normals[triangle_index].direction)
    results = []
    for vertex_index in range(len(geometry.vertices)):
        normals = incident[vertex_index]
        reference = normalize(
            Point3D(
                sum(item.x for item in normals),
                sum(item.y for item in normals),
                sum(item.z for item in normals),
            )
        )
        deviation = sum(angle_between(reference, item) for item in normals) / len(normals)
        results.append(LocalCurvatureSample(vertex_index, deviation))
    return tuple(results)


def _planar_regions(
    geometry: MeshGeometry,
    triangle_normals: tuple[IndexedDirection3D, ...],
    adjacency: tuple[tuple[int, ...], ...],
    angle_tolerance: float,
) -> tuple[PlanarRegionCandidate, ...]:
    pending = set(range(len(geometry.triangles)))
    regions = []
    cosine_threshold = cos(angle_tolerance)
    while pending:
        start = min(pending)
        reference = triangle_normals[start].direction
        queue = deque((start,))
        found = set()
        while queue:
            item = queue.popleft()
            if item not in pending:
                continue
            if abs(dot(reference, triangle_normals[item].direction)) < cosine_threshold:
                continue
            pending.remove(item)
            found.add(item)
            queue.extend(adjacency[item])
        vertices = tuple(
            geometry.vertices[index]
            for index in sorted({index for item in found for index in geometry.triangles[item]})
        )
        origin = scale(
            Point3D(
                sum(point.x for point in vertices),
                sum(point.y for point in vertices),
                sum(point.z for point in vertices),
            ),
            1.0 / len(vertices),
        )
        distances = tuple(abs(dot(subtract(point, origin), reference)) for point in vertices)
        residual = sqrt(sum(value * value for value in distances) / len(distances))
        regions.append(
            PlanarRegionCandidate(
                tuple(sorted(found)),
                origin,
                reference,
                residual,
                len(found) / len(geometry.triangles),
            )
        )
    return tuple(sorted(regions, key=lambda item: (-item.support, item.triangle_indices)))


def _circular_patches(
    geometry: MeshGeometry,
    boundaries: tuple[BoundaryPath3D, ...],
    residual_ratio: float,
) -> tuple[CircularPatchCandidate, ...]:
    patches = []
    for boundary_index, boundary in enumerate(boundaries):
        if not boundary.closed or len(boundary.vertex_indices) < 3:
            continue
        points = tuple(geometry.vertices[index] for index in boundary.vertex_indices)
        indexes = (0, len(points) // 3, 2 * len(points) // 3)
        try:
            center, normal, radius, _, _ = _circle_from_three_points(
                tuple(points[index] for index in indexes)  # type: ignore[arg-type]
            )
            seed = _temporary_seed(center, normal, radius, points)
            fitted_center, fitted_radius, residuals = _robust_circle_fit(seed, points)
        except ValueError:
            continue
        rms = sqrt(sum(value * value for value in residuals) / len(residuals))
        if rms <= residual_ratio * fitted_radius:
            patches.append(
                CircularPatchCandidate(
                    boundary_index,
                    fitted_center,
                    normal,
                    fitted_radius,
                    rms,
                    len(points) / len(geometry.vertices),
                )
            )
    return tuple(
        sorted(patches, key=lambda item: (item.root_mean_square_residual, item.boundary_path_index))
    )


def _temporary_seed(
    center: Point3D,
    normal: Point3D,
    radius: float,
    points: tuple[Point3D, ...],
) -> ThreePointCircleSeed:
    evidence = (EntityId("temporary-0"), EntityId("temporary-1"), EntityId("temporary-2"))
    mesh_id = EntityId("temporary-mesh")
    selected = (points[0], points[len(points) // 3], points[2 * len(points) // 3])
    return ThreePointCircleSeed(
        EntityId("temporary-seed"),
        mesh_id,
        selected,
        evidence,
        center,
        normal,
        radius,
        pi,
        1.0,
        Provenance("temporary", "mesh-analysis", parent_ids=(mesh_id, *evidence)),
    )


def _circle_from_three_points(
    points: tuple[Point3D, Point3D, Point3D],
) -> tuple[Point3D, Point3D, float, float, float]:
    first, second, third = points
    first_edge = subtract(second, first)
    second_edge = subtract(third, first)
    normal_raw = cross(first_edge, second_edge)
    normal_length = norm(normal_raw)
    denominator = 2.0 * normal_length * normal_length
    if denominator <= 1e-24:
        raise ValueError("Three-point circle seed is collinear")
    center_offset = scale(
        add(
            scale(cross(second_edge, normal_raw), dot(first_edge, first_edge)),
            scale(cross(normal_raw, first_edge), dot(second_edge, second_edge)),
        ),
        1.0 / denominator,
    )
    center = add(first, center_offset)
    radius = norm(subtract(first, center))
    directions = tuple(normalize(subtract(point, center)) for point in points)
    span = max(
        angle_between(directions[first_index], directions[second_index])
        for first_index, second_index in ((0, 1), (0, 2), (1, 2))
    )
    conditioning = normal_length / (norm(first_edge) * norm(second_edge))
    return center, normalize(normal_raw), radius, span, conditioning


def _robust_circle_fit(
    seed: ThreePointCircleSeed, samples: tuple[Point3D, ...]
) -> tuple[Point3D, float, tuple[float, ...]]:
    first_axis = normalize(subtract(seed.points[0], seed.center))
    second_axis = normalize(cross(seed.normal, first_axis))
    projected = tuple(
        (
            dot(subtract(point, seed.center), first_axis),
            dot(subtract(point, seed.center), second_axis),
            dot(subtract(point, seed.center), seed.normal),
        )
        for point in samples
    )
    seed_residuals = _circle_residuals(projected, 0.0, 0.0, seed.radius)
    midpoint = median(seed_residuals)
    mad = median(tuple(abs(value - midpoint) for value in seed_residuals))
    limit = midpoint + 3.0 * max(mad, 1e-12)
    inliers = tuple(
        point
        for point, residual in zip(projected, seed_residuals, strict=True)
        if residual <= limit
    )
    fit_samples = inliers if len(inliers) >= 3 else projected
    center_x, center_y, radius = _fit_circle_2d(fit_samples)
    residuals = _circle_residuals(projected, center_x, center_y, radius)
    center = add(seed.center, add(scale(first_axis, center_x), scale(second_axis, center_y)))
    return center, radius, residuals


def _fit_circle_2d(points: tuple[tuple[float, float, float], ...]) -> tuple[float, float, float]:
    matrix = [[0.0, 0.0, 0.0] for _ in range(3)]
    vector = [0.0, 0.0, 0.0]
    for x_value, y_value, _ in points:
        row = (x_value, y_value, 1.0)
        target = -(x_value * x_value + y_value * y_value)
        for row_index in range(3):
            vector[row_index] += row[row_index] * target
            for column_index in range(3):
                matrix[row_index][column_index] += row[row_index] * row[column_index]
    first, second, constant = _solve_3x3(matrix, vector)
    center_x, center_y = -first / 2.0, -second / 2.0
    radius_squared = center_x * center_x + center_y * center_y - constant
    if radius_squared <= 0.0:
        raise ValueError("Circle fit produced non-positive radius")
    return center_x, center_y, sqrt(radius_squared)


def _solve_3x3(matrix: list[list[float]], vector: list[float]) -> tuple[float, float, float]:
    augmented = [matrix[index][:] + [vector[index]] for index in range(3)]
    for column in range(3):
        pivot = max(range(column, 3), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) < 1e-12:
            raise ValueError("Circle fit is singular")
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        divisor = augmented[column][column]
        augmented[column] = [value / divisor for value in augmented[column]]
        for row in range(3):
            if row == column:
                continue
            factor = augmented[row][column]
            augmented[row] = [
                value - factor * pivot_value
                for value, pivot_value in zip(augmented[row], augmented[column], strict=True)
            ]
    return tuple(augmented[index][3] for index in range(3))  # type: ignore[return-value]


def _circle_residuals(
    points: tuple[tuple[float, float, float], ...],
    center_x: float,
    center_y: float,
    radius: float,
) -> tuple[float, ...]:
    return tuple(
        sqrt(
            (sqrt((x_value - center_x) ** 2 + (y_value - center_y) ** 2) - radius) ** 2 + z_value**2
        )
        for x_value, y_value, z_value in points
    )
