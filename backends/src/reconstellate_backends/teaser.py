"""TEASER++ registration adapter with an optional native Python driver."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from importlib import import_module
from math import sqrt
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
    apply_rotation,
    quaternion_from_rotation_matrix,
)


@dataclass(frozen=True, slots=True)
class TeaserConfig:
    noise_bound: float
    cbar2: float = 1.0
    rotation_gnc_factor: float = 1.4
    rotation_max_iterations: int = 100
    rotation_cost_threshold: float = 1e-12

    def __post_init__(self) -> None:
        if self.noise_bound <= 0.0:
            raise ValueError("TEASER++ noise bound must be positive")
        if self.cbar2 <= 0.0:
            raise ValueError("TEASER++ cbar2 must be positive")
        if self.rotation_max_iterations < 1:
            raise ValueError("TEASER++ rotation iterations must be positive")


@dataclass(frozen=True, slots=True)
class TeaserSolution:
    rotation: RotationMatrix3D
    translation: Point3D
    inlier_count: int


class CorrespondenceProvider(Protocol):
    def correspondences(
        self, request: RegistrationRequest
    ) -> tuple[tuple[Point3D, ...], tuple[Point3D, ...]]: ...


class TeaserSolverPort(Protocol):
    def solve(
        self,
        source: Sequence[Point3D],
        target: Sequence[Point3D],
        config: TeaserConfig,
    ) -> TeaserSolution: ...


class TeaserPythonSolver:
    """Lazy bridge to the optional `teaserpp_python` native binding."""

    def solve(
        self,
        source: Sequence[Point3D],
        target: Sequence[Point3D],
        config: TeaserConfig,
    ) -> TeaserSolution:
        try:
            numpy = import_module("numpy")
            teaser = import_module("teaserpp_python")
        except ModuleNotFoundError as error:
            raise BackendUnavailableError(
                "TEASER++ requires optional numpy and teaserpp_python installations"
            ) from error

        source_array = numpy.asarray(
            [
                [point.x for point in source],
                [point.y for point in source],
                [point.z for point in source],
            ],
            dtype=float,
        )
        target_array = numpy.asarray(
            [
                [point.x for point in target],
                [point.y for point in target],
                [point.z for point in target],
            ],
            dtype=float,
        )
        params = teaser.RobustRegistrationSolver.Params()
        params.noise_bound = config.noise_bound
        params.cbar2 = config.cbar2
        params.estimate_scaling = False
        params.rotation_estimation_algorithm = (
            teaser.RobustRegistrationSolver.ROTATION_ESTIMATION_ALGORITHM.GNC_TLS
        )
        params.rotation_gnc_factor = config.rotation_gnc_factor
        params.rotation_max_iterations = config.rotation_max_iterations
        params.rotation_cost_threshold = config.rotation_cost_threshold
        solver = teaser.RobustRegistrationSolver(params)
        solver.solve(source_array, target_array)
        solution: Any = solver.getSolution()
        rotation: RotationMatrix3D = tuple(
            tuple(float(solution.rotation[row, column]) for column in range(3)) for row in range(3)
        )  # type: ignore[assignment]
        translation = Point3D(*(float(solution.translation[index]) for index in range(3)))
        return TeaserSolution(
            rotation=rotation,
            translation=translation,
            inlier_count=len(solver.getTranslationInliers()),
        )


class TeaserRegistrationBackend:
    """Adapter from stable registration contracts to corresponding 3D points."""

    identity = BackendIdentity(id="teaser-plusplus", version="prototype-v1")

    def __init__(
        self,
        correspondences: CorrespondenceProvider,
        config: TeaserConfig,
        solver: TeaserSolverPort | None = None,
    ) -> None:
        self._correspondences = correspondences
        self._config = config
        self._solver = solver or TeaserPythonSolver()

    def register(self, request: RegistrationRequest) -> tuple[RegistrationCandidate, ...]:
        source, target = self._correspondences.correspondences(request)
        if len(source) != len(target):
            raise ValueError("Source and target correspondence counts must match")
        if len(source) < 3:
            raise ValueError("Rigid registration requires at least three correspondences")
        solution = self._solver.solve(source, target, self._config)
        quaternion = quaternion_from_rotation_matrix(solution.rotation)
        transform = Transform3D(
            id=EntityId.new(),
            source_frame_id=request.moving_frame_id,
            target_frame_id=request.fixed_frame_id,
            translation=solution.translation,
            rotation=quaternion,
        )
        residual = _root_mean_square_residual(source, target, solution)
        confidence = min(max(solution.inlier_count / len(source), 0.0), 1.0)
        provenance = Provenance(
            method_id="robust-global-registration",
            implementation_id=self.identity.id,
            implementation_version=self.identity.version,
            parent_ids=(request.moving_object_id, request.fixed_object_id),
            parameters=(
                Parameter("noise_bound", self._config.noise_bound),
                Parameter("cbar2", self._config.cbar2),
                Parameter("estimate_scaling", False),
            ),
            uncertainty=Uncertainty(confidence=confidence),
            external_reference="https://github.com/MIT-SPARK/TEASER-plusplus",
        )
        return (
            RegistrationCandidate(
                transform=transform,
                residual=residual,
                confidence=confidence,
                provenance=provenance,
            ),
        )


def _root_mean_square_residual(
    source: Sequence[Point3D], target: Sequence[Point3D], solution: TeaserSolution
) -> float:
    squared_distances = []
    for source_point, target_point in zip(source, target, strict=True):
        rotated = apply_rotation(solution.rotation, source_point)
        dx = rotated.x + solution.translation.x - target_point.x
        dy = rotated.y + solution.translation.y - target_point.y
        dz = rotated.z + solution.translation.z - target_point.z
        squared_distances.append(dx * dx + dy * dy + dz * dz)
    return sqrt(sum(squared_distances) / len(squared_distances))
