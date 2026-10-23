from __future__ import annotations

from collections.abc import Sequence

from reconstellate_backends.teaser import (
    TeaserConfig,
    TeaserRegistrationBackend,
    TeaserSolution,
)
from reconstellate_contracts.backends import RegistrationBackend, RegistrationRequest
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId


class FixedCorrespondences:
    def correspondences(
        self, request: RegistrationRequest
    ) -> tuple[tuple[Point3D, ...], tuple[Point3D, ...]]:
        del request
        source = (
            Point3D(0.0, 0.0, 0.0),
            Point3D(1.0, 0.0, 0.0),
            Point3D(0.0, 1.0, 0.0),
        )
        target = tuple(Point3D(point.x + 1.0, point.y + 2.0, point.z + 3.0) for point in source)
        return source, target


class FixedSolver:
    def solve(
        self,
        source: Sequence[Point3D],
        target: Sequence[Point3D],
        config: TeaserConfig,
    ) -> TeaserSolution:
        assert len(source) == len(target) == 3
        assert config.noise_bound == 0.01
        return TeaserSolution(
            rotation=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            translation=Point3D(1.0, 2.0, 3.0),
            inlier_count=3,
        )


def test_teaser_adapter_implements_stable_registration_contract() -> None:
    backend = TeaserRegistrationBackend(
        FixedCorrespondences(), TeaserConfig(noise_bound=0.01), FixedSolver()
    )
    typed_backend: RegistrationBackend = backend
    moving_frame = EntityId("moving-frame")
    fixed_frame = EntityId("fixed-frame")

    candidate = typed_backend.register(
        RegistrationRequest(
            moving_object_id=EntityId("moving-object"),
            fixed_object_id=EntityId("fixed-object"),
            moving_frame_id=moving_frame,
            fixed_frame_id=fixed_frame,
        )
    )[0]

    assert candidate.transform.source_frame_id == moving_frame
    assert candidate.transform.target_frame_id == fixed_frame
    assert candidate.transform.rotation.w == 1.0
    assert candidate.residual == 0.0
    assert candidate.confidence == 1.0
