"""Application services for immutable registration seeds and controlled comparisons."""

from __future__ import annotations

from math import acos, sqrt

from reconstellate_contracts.backends import (
    BackendIdentity,
    RegistrationCandidate,
    RegistrationRequest,
)
from reconstellate_core.geometry3d import Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter
from reconstellate_core.registration import RegistrationBackendComparison, RegistrationSeed


class RegistrationSeedService:
    def create_request(
        self,
        seed: RegistrationSeed,
        *,
        parameters: tuple[Parameter, ...] = (),
    ) -> RegistrationRequest:
        return RegistrationRequest(
            moving_object_id=seed.moving_object_id,
            fixed_object_id=seed.fixed_object_id,
            moving_frame_id=seed.transform.source_frame_id,
            fixed_frame_id=seed.transform.target_frame_id,
            initial_transform=seed.transform,
            parameters=tuple(sorted(parameters, key=lambda item: item.name)),
        )


class RegistrationComparisonService:
    def compare(
        self,
        case_id: EntityId,
        expected: Transform3D,
        candidates: tuple[tuple[BackendIdentity, RegistrationCandidate], ...],
    ) -> tuple[RegistrationBackendComparison, ...]:
        if not candidates:
            raise ValueError("Controlled comparison requires at least one backend result")
        identities = tuple(item[0].id for item in candidates)
        if len(identities) != len(set(identities)):
            raise ValueError("Controlled comparison backend ids must be unique")
        results = []
        for identity, candidate in candidates:
            transform = candidate.transform
            if (
                transform.source_frame_id != expected.source_frame_id
                or transform.target_frame_id != expected.target_frame_id
            ):
                raise ValueError("Controlled comparison transforms must use expected frames")
            results.append(
                RegistrationBackendComparison(
                    case_id=case_id,
                    backend_id=identity.id,
                    backend_version=identity.version,
                    transform_id=transform.id,
                    translation_error=self._translation_error(expected, transform),
                    rotation_error_radians=self._rotation_error(expected, transform),
                    reported_residual=candidate.residual,
                    reported_confidence=candidate.confidence,
                )
            )
        return tuple(sorted(results, key=lambda item: item.backend_id))

    @staticmethod
    def _translation_error(expected: Transform3D, actual: Transform3D) -> float:
        return sqrt(
            (expected.translation.x - actual.translation.x) ** 2
            + (expected.translation.y - actual.translation.y) ** 2
            + (expected.translation.z - actual.translation.z) ** 2
        )

    @staticmethod
    def _rotation_error(expected: Transform3D, actual: Transform3D) -> float:
        first = expected.rotation
        second = actual.rotation
        dot = abs(first.w * second.w + first.x * second.x + first.y * second.y + first.z * second.z)
        return 2.0 * acos(min(1.0, max(-1.0, dot)))
