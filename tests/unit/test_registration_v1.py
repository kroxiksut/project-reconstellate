from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from math import cos, sin

import pytest
from reconstellate_backends.errors import BackendUnavailableError
from reconstellate_backends.open3d_icp import (
    IcpSolution,
    Open3DIcpConfig,
    Open3DIcpRegistrationBackend,
    Open3DPythonIcpSolver,
)
from reconstellate_backends.rigid3d import (
    apply_transform,
    homogeneous_matrix_from_transform,
    quaternion_from_rotation_matrix,
    rotation_matrix_from_quaternion,
)
from reconstellate_backends.teaser import (
    TeaserConfig,
    TeaserRegistrationBackend,
    TeaserSolution,
)
from reconstellate_contracts.backends import RegistrationBackend, RegistrationRequest
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.registration import RegistrationSeed
from reconstellate_services.registration import (
    RegistrationComparisonService,
    RegistrationSeedService,
)

NOW = datetime(2026, 10, 4, 21, 0, tzinfo=UTC)
MOVING_OBJECT = EntityId("moving-object")
FIXED_OBJECT = EntityId("fixed-object")
MOVING_FRAME = EntityId("moving-frame")
FIXED_FRAME = EntityId("fixed-frame")


def transform(
    transform_id: str = "transform",
    translation: Point3D = Point3D(1.0, 2.0, 3.0),
    rotation: Quaternion = Quaternion.identity(),
) -> Transform3D:
    return Transform3D(
        EntityId(transform_id),
        MOVING_FRAME,
        FIXED_FRAME,
        translation,
        rotation,
    )


def seed() -> RegistrationSeed:
    preview_id = EntityId("alignment-preview")
    evidence_id = EntityId("picked-points")
    initial = transform("seed-transform")
    return RegistrationSeed(
        id=EntityId("seed"),
        moving_object_id=MOVING_OBJECT,
        fixed_object_id=FIXED_OBJECT,
        preview_id=preview_id,
        transform=initial,
        evidence_ids=(evidence_id,),
        provenance=Provenance(
            method_id="registration.seed.from-alignment-preview",
            implementation_id="reconstellate-registration",
            implementation_version="1.0",
            parent_ids=(
                MOVING_OBJECT,
                FIXED_OBJECT,
                preview_id,
                initial.id,
                evidence_id,
            ),
            created_at=NOW,
        ),
        created_at=NOW,
    )


class FixedClouds:
    def point_clouds(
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


class FixedIcpSolver:
    def solve(
        self,
        source: Sequence[Point3D],
        target: Sequence[Point3D],
        initial_transform: Transform3D,
        config: Open3DIcpConfig,
    ) -> IcpSolution:
        assert len(source) == len(target) == 3
        assert initial_transform.id == EntityId("seed-transform")
        assert config.max_correspondence_distance == 5.0
        return IcpSolution(
            rotation=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            translation=Point3D(1.0, 2.0, 3.0),
            fitness=0.75,
            inlier_rmse=0.125,
            correspondence_count=3,
            runtime_version="0.20.0-test",
        )


class FixedCorrespondences:
    def correspondences(
        self, request: RegistrationRequest
    ) -> tuple[tuple[Point3D, ...], tuple[Point3D, ...]]:
        return FixedClouds().point_clouds(request)


class FixedTeaserSolver:
    def solve(
        self,
        source: Sequence[Point3D],
        target: Sequence[Point3D],
        config: TeaserConfig,
    ) -> TeaserSolution:
        assert len(source) == len(target) == 3
        assert config.noise_bound == 0.1
        return TeaserSolution(
            rotation=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            translation=Point3D(1.0, 2.0, 3.0),
            inlier_count=3,
        )


def test_registration_request_is_versioned_and_validates_frames_and_parameters() -> None:
    initial = transform()
    request = RegistrationRequest(
        MOVING_OBJECT,
        FIXED_OBJECT,
        MOVING_FRAME,
        FIXED_FRAME,
        initial,
        (Parameter("a", 1), Parameter("b", 2)),
    )
    assert request.contract_version == 1

    with pytest.raises(ValueError, match="connect declared frames"):
        RegistrationRequest(
            MOVING_OBJECT,
            FIXED_OBJECT,
            MOVING_FRAME,
            FIXED_FRAME,
            Transform3D(
                EntityId("bad"),
                FIXED_FRAME,
                MOVING_FRAME,
                Point3D(0.0, 0.0, 0.0),
                Quaternion.identity(),
            ),
        )
    with pytest.raises(ValueError, match="unique and deterministic"):
        RegistrationRequest(
            MOVING_OBJECT,
            FIXED_OBJECT,
            MOVING_FRAME,
            FIXED_FRAME,
            parameters=(Parameter("b", 1), Parameter("a", 2)),
        )


def test_manual_alignment_seed_becomes_immutable_registration_request() -> None:
    source_seed = seed()
    request = RegistrationSeedService().create_request(
        source_seed,
        parameters=(Parameter("z", 2), Parameter("a", 1)),
    )
    assert request.initial_transform is source_seed.transform
    assert request.parameters == (Parameter("a", 1), Parameter("z", 2))
    assert source_seed.transform == transform("seed-transform")


def test_registration_seed_requires_complete_manual_evidence_lineage() -> None:
    valid = seed()
    with pytest.raises(ValueError, match="include preview"):
        RegistrationSeed(
            id=valid.id,
            moving_object_id=valid.moving_object_id,
            fixed_object_id=valid.fixed_object_id,
            preview_id=valid.preview_id,
            transform=valid.transform,
            evidence_ids=valid.evidence_ids,
            provenance=Provenance("seed", "test", created_at=NOW),
            created_at=NOW,
        )


def test_open3d_icp_adapter_preserves_seed_and_reports_quality() -> None:
    request = RegistrationSeedService().create_request(seed())
    backend = Open3DIcpRegistrationBackend(
        FixedClouds(),
        Open3DIcpConfig(max_correspondence_distance=5.0),
        FixedIcpSolver(),
    )
    typed_backend: RegistrationBackend = backend
    candidate = typed_backend.register(request)[0]

    assert candidate.transform.translation == Point3D(1.0, 2.0, 3.0)
    assert candidate.transform.source_frame_id == MOVING_FRAME
    assert candidate.transform.target_frame_id == FIXED_FRAME
    assert candidate.residual == 0.125
    assert candidate.confidence == 0.75
    assert request.initial_transform is not None
    assert request.initial_transform.id in candidate.provenance.parent_ids
    assert Parameter("runtime_version", "0.20.0-test") in candidate.provenance.parameters


def test_icp_requires_explicit_seed_by_default_and_sufficient_points() -> None:
    backend = Open3DIcpRegistrationBackend(FixedClouds(), Open3DIcpConfig(1.0), FixedIcpSolver())
    request = RegistrationRequest(MOVING_OBJECT, FIXED_OBJECT, MOVING_FRAME, FIXED_FRAME)
    with pytest.raises(ValueError, match="explicit initial transform"):
        backend.register(request)

    class TooSmall:
        def point_clouds(self, request: RegistrationRequest):
            del request
            return (Point3D(0.0, 0.0, 0.0),), (Point3D(0.0, 0.0, 0.0),)

    with pytest.raises(ValueError, match="at least three"):
        Open3DIcpRegistrationBackend(TooSmall(), Open3DIcpConfig(1.0), FixedIcpSolver()).register(
            RegistrationSeedService().create_request(seed())
        )


def test_optional_open3d_driver_fails_cleanly_when_dependency_is_absent(monkeypatch) -> None:
    def missing(name: str):
        raise ModuleNotFoundError(name)

    monkeypatch.setattr("reconstellate_backends.open3d_icp.import_module", missing)
    source, target = FixedClouds().point_clouds(RegistrationSeedService().create_request(seed()))
    with pytest.raises(BackendUnavailableError, match="optional numpy and open3d"):
        Open3DPythonIcpSolver().solve(source, target, seed().transform, Open3DIcpConfig(1.0))


def test_icp_configuration_and_solution_reject_invalid_quality() -> None:
    with pytest.raises(ValueError, match="positive"):
        Open3DIcpConfig(0.0)
    with pytest.raises(ValueError, match="within"):
        IcpSolution(
            ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            Point3D(0.0, 0.0, 0.0),
            1.1,
            0.0,
            0,
            "test",
        )


def test_shared_rigid_math_round_trips_rotation_and_transform() -> None:
    angle = 0.4
    quaternion = Quaternion(cos(angle / 2.0), 0.0, 0.0, sin(angle / 2.0))
    source = transform("rotated", Point3D(2.0, -1.0, 3.0), quaternion)
    matrix = rotation_matrix_from_quaternion(quaternion)
    restored = quaternion_from_rotation_matrix(matrix)
    point = apply_transform(source, Point3D(1.0, 0.0, 0.0))

    assert abs(restored.w * quaternion.w + restored.z * quaternion.z) == pytest.approx(1.0)
    assert point.x == pytest.approx(2.0 + cos(angle))
    assert point.y == pytest.approx(-1.0 + sin(angle))
    homogeneous = homogeneous_matrix_from_transform(source)
    assert homogeneous[0][3] == 2.0
    assert homogeneous[3] == (0.0, 0.0, 0.0, 1.0)


def test_controlled_fixture_compares_teaser_and_icp_without_silent_ranking() -> None:
    request = RegistrationSeedService().create_request(seed())
    icp = Open3DIcpRegistrationBackend(FixedClouds(), Open3DIcpConfig(5.0), FixedIcpSolver())
    teaser = TeaserRegistrationBackend(
        FixedCorrespondences(), TeaserConfig(0.1), FixedTeaserSolver()
    )
    comparisons = RegistrationComparisonService().compare(
        EntityId("controlled-translation"),
        transform("ground-truth"),
        (
            (teaser.identity, teaser.register(request)[0]),
            (icp.identity, icp.register(request)[0]),
        ),
    )

    assert tuple(item.backend_id for item in comparisons) == ("open3d-icp", "teaser-plusplus")
    assert all(item.translation_error == 0.0 for item in comparisons)
    assert all(item.rotation_error_radians == 0.0 for item in comparisons)
    assert comparisons[0].reported_residual == 0.125
    assert comparisons[1].reported_residual == 0.0


def test_controlled_comparison_rejects_duplicate_backends_and_wrong_frames() -> None:
    request = RegistrationSeedService().create_request(seed())
    backend = Open3DIcpRegistrationBackend(FixedClouds(), Open3DIcpConfig(5.0), FixedIcpSolver())
    candidate = backend.register(request)[0]
    service = RegistrationComparisonService()
    with pytest.raises(ValueError, match="unique"):
        service.compare(
            EntityId("case"),
            transform("truth"),
            ((backend.identity, candidate), (backend.identity, candidate)),
        )

    wrong_truth = Transform3D(
        EntityId("wrong"),
        EntityId("other-moving"),
        FIXED_FRAME,
        Point3D(1.0, 2.0, 3.0),
        Quaternion.identity(),
    )
    with pytest.raises(ValueError, match="expected frames"):
        service.compare(EntityId("case"), wrong_truth, ((backend.identity, candidate),))
