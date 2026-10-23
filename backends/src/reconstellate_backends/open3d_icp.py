"""Open3D point-to-point ICP adapter with a lazy optional native driver."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from importlib import import_module
from math import isfinite
from typing import Any, Protocol

from reconstellate_contracts.backends import (
    BackendIdentity,
    RegistrationCandidate,
    RegistrationRequest,
)
from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty

from reconstellate_backends.errors import BackendUnavailableError
from reconstellate_backends.rigid3d import (
    RotationMatrix3D,
    homogeneous_matrix_from_transform,
    quaternion_from_rotation_matrix,
)


@dataclass(frozen=True, slots=True)
class Open3DIcpConfig:
    max_correspondence_distance: float
    max_iterations: int = 30
    relative_fitness: float = 1e-6
    relative_rmse: float = 1e-6
    require_initial_transform: bool = True

    def __post_init__(self) -> None:
        positive_floats = (
            self.max_correspondence_distance,
            self.relative_fitness,
            self.relative_rmse,
        )
        if any(not isfinite(value) or value <= 0.0 for value in positive_floats):
            raise ValueError("Open3D ICP distances and convergence tolerances must be positive")
        if self.max_iterations < 1:
            raise ValueError("Open3D ICP iterations must be positive")


@dataclass(frozen=True, slots=True)
class IcpSolution:
    rotation: RotationMatrix3D
    translation: Point3D
    fitness: float
    inlier_rmse: float
    correspondence_count: int
    runtime_version: str

    def __post_init__(self) -> None:
        if not isfinite(self.fitness) or not 0.0 <= self.fitness <= 1.0:
            raise ValueError("ICP fitness must be within [0, 1]")
        if not isfinite(self.inlier_rmse) or self.inlier_rmse < 0.0:
            raise ValueError("ICP RMSE must be finite and non-negative")
        if self.correspondence_count < 0:
            raise ValueError("ICP correspondence count cannot be negative")
        if not self.runtime_version.strip():
            raise ValueError("ICP solution requires runtime version")


class PointCloudProvider(Protocol):
    def point_clouds(
        self, request: RegistrationRequest
    ) -> tuple[tuple[Point3D, ...], tuple[Point3D, ...]]: ...


class IcpSolverPort(Protocol):
    def solve(
        self,
        source: Sequence[Point3D],
        target: Sequence[Point3D],
        initial_transform: Transform3D,
        config: Open3DIcpConfig,
    ) -> IcpSolution: ...


class Open3DPythonIcpSolver:
    """Lazy bridge to Open3D's legacy point-to-point ICP API."""

    def solve(
        self,
        source: Sequence[Point3D],
        target: Sequence[Point3D],
        initial_transform: Transform3D,
        config: Open3DIcpConfig,
    ) -> IcpSolution:
        try:
            numpy = import_module("numpy")
            open3d = import_module("open3d")
        except ModuleNotFoundError as error:
            raise BackendUnavailableError(
                "Open3D ICP requires optional numpy and open3d installations"
            ) from error

        source_cloud = open3d.geometry.PointCloud()
        target_cloud = open3d.geometry.PointCloud()
        source_cloud.points = open3d.utility.Vector3dVector(
            numpy.asarray([(point.x, point.y, point.z) for point in source], dtype=float)
        )
        target_cloud.points = open3d.utility.Vector3dVector(
            numpy.asarray([(point.x, point.y, point.z) for point in target], dtype=float)
        )
        registration = open3d.pipelines.registration
        criteria = registration.ICPConvergenceCriteria(
            relative_fitness=config.relative_fitness,
            relative_rmse=config.relative_rmse,
            max_iteration=config.max_iterations,
        )
        result: Any = registration.registration_icp(
            source_cloud,
            target_cloud,
            config.max_correspondence_distance,
            numpy.asarray(homogeneous_matrix_from_transform(initial_transform), dtype=float),
            registration.TransformationEstimationPointToPoint(with_scaling=False),
            criteria,
        )
        matrix = result.transformation
        rotation: RotationMatrix3D = tuple(
            tuple(float(matrix[row, column]) for column in range(3)) for row in range(3)
        )  # type: ignore[assignment]
        return IcpSolution(
            rotation=rotation,
            translation=Point3D(*(float(matrix[index, 3]) for index in range(3))),
            fitness=float(result.fitness),
            inlier_rmse=float(result.inlier_rmse),
            correspondence_count=len(result.correspondence_set),
            runtime_version=str(getattr(open3d, "__version__", "unknown")),
        )


class Open3DIcpRegistrationBackend:
    identity = BackendIdentity(id="open3d-icp", version="adapter-v1")

    def __init__(
        self,
        point_clouds: PointCloudProvider,
        config: Open3DIcpConfig,
        solver: IcpSolverPort | None = None,
    ) -> None:
        self._point_clouds = point_clouds
        self._config = config
        self._solver = solver or Open3DPythonIcpSolver()

    def register(self, request: RegistrationRequest) -> tuple[RegistrationCandidate, ...]:
        initial = request.initial_transform
        if initial is None:
            if self._config.require_initial_transform:
                raise ValueError("Open3D ICP refinement requires an explicit initial transform")
            initial = Transform3D.identity(request.moving_frame_id)
            initial = Transform3D(
                id=initial.id,
                source_frame_id=request.moving_frame_id,
                target_frame_id=request.fixed_frame_id,
                translation=initial.translation,
                rotation=initial.rotation,
            )
        source, target = self._point_clouds.point_clouds(request)
        if len(source) < 3 or len(target) < 3:
            raise ValueError("Open3D ICP requires at least three points in each cloud")
        solution = self._solver.solve(source, target, initial, self._config)
        transform = Transform3D(
            id=EntityId.new(),
            source_frame_id=request.moving_frame_id,
            target_frame_id=request.fixed_frame_id,
            translation=solution.translation,
            rotation=quaternion_from_rotation_matrix(solution.rotation),
        )
        parameters = (
            Parameter("estimation_method", "point_to_point"),
            Parameter("max_correspondence_distance", self._config.max_correspondence_distance),
            Parameter("max_iterations", self._config.max_iterations),
            Parameter("relative_fitness", self._config.relative_fitness),
            Parameter("relative_rmse", self._config.relative_rmse),
            Parameter("runtime_version", solution.runtime_version),
        )
        provenance = Provenance(
            method_id="icp-refinement",
            implementation_id=self.identity.id,
            implementation_version=self.identity.version,
            parent_ids=(request.moving_object_id, request.fixed_object_id, initial.id),
            parameters=parameters,
            uncertainty=Uncertainty(confidence=solution.fitness),
            external_reference="https://github.com/isl-org/Open3D",
        )
        return (
            RegistrationCandidate(
                transform=transform,
                residual=solution.inlier_rmse,
                confidence=solution.fitness,
                provenance=provenance,
            ),
        )
