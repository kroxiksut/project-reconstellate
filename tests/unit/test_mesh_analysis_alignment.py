from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from math import cos, pi, sin

import pytest
from reconstellate_core.alignment import (
    AlignmentCommand,
    AlignmentContextKind,
    AlignmentPrimitive3D,
    AlignmentPrimitiveKind,
    CameraAlignmentCommand,
    ConstraintCheckStatus,
)
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.geometry3d_ops import apply_transform
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_analysis import (
    OrientationCandidateKind,
    OrientationUseAuthorization,
    OrientationUseMode,
)
from reconstellate_core.mesh_workspace import (
    MeshFormat,
    MeshGeometry,
    MeshObject,
    MeshUnitStatus,
    bounds_for_points,
)
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.sources import SourceFingerprint
from reconstellate_core.units import LengthUnit
from reconstellate_services.alignment import AlignmentService
from reconstellate_services.mesh_analysis import (
    BaselineOrientationAnalysisService,
    MeshFeatureExtractionService,
    OrientationUsageGate,
    ThreePointCircleService,
)

NOW = datetime(2026, 10, 4, 23, 0, tzinfo=UTC)


def entity(value: str) -> EntityId:
    return EntityId(value)


def id_factory():
    identifiers = iter(entity(f"generated-{index}") for index in range(100))
    return lambda: next(identifiers)


def square_geometry() -> MeshGeometry:
    vertices = (
        Point3D(-1.0, -1.0, 0.0),
        Point3D(1.0, -1.0, 0.0),
        Point3D(1.0, 1.0, 0.0),
        Point3D(-1.0, 1.0, 0.0),
    )
    return MeshGeometry(vertices, ((0, 1, 2), (0, 2, 3)), bounds_for_points(vertices))


def mesh_object(geometry: MeshGeometry, *, resolved_units: bool = True) -> MeshObject:
    source_id = entity("source")
    return MeshObject(
        id=entity("mesh"),
        source_id=source_id,
        source_fingerprint=SourceFingerprint("0" * 64, 100, NOW),
        mesh_format=MeshFormat.OBJ,
        coordinate_frame_id=entity("mesh-frame"),
        length_unit=LengthUnit.MILLIMETRE if resolved_units else None,
        unit_status=(MeshUnitStatus.USER_DECLARED if resolved_units else MeshUnitStatus.UNRESOLVED),
        vertex_count=len(geometry.vertices),
        triangle_count=len(geometry.triangles),
        bounds=geometry.bounds,
        provenance=Provenance("mesh.import", "test", parent_ids=(source_id,), created_at=NOW),
        created_at=NOW,
    )


def primitive(
    name: str,
    kind: AlignmentPrimitiveKind,
    frame: str,
    anchor: Point3D,
    primary: Point3D | None = None,
    secondary: Point3D | None = None,
    radius: float | None = None,
) -> AlignmentPrimitive3D:
    return AlignmentPrimitive3D(
        entity(name), kind, entity(frame), anchor, primary, secondary, radius, ()
    )


def alignment_command(
    source: AlignmentPrimitive3D, target: AlignmentPrimitive3D
) -> AlignmentCommand:
    command_id = entity("command")
    object_id = entity("object")
    revision_id = entity("revision")
    return AlignmentCommand(
        command_id,
        object_id,
        revision_id,
        source,
        target,
        Provenance(
            "mesh.alignment.command",
            "test",
            parent_ids=(object_id, revision_id, source.id, target.id),
            created_at=NOW,
        ),
        NOW,
    )


def test_feature_extraction_produces_reusable_topology_and_geometry_features() -> None:
    geometry = square_geometry()
    features = MeshFeatureExtractionService(clock=lambda: NOW).extract(
        mesh_object(geometry), geometry
    )

    assert features.components[0].triangle_indices == (0, 1)
    assert features.boundaries[0].closed
    assert set(features.boundaries[0].vertex_indices) == {0, 1, 2, 3}
    assert len(features.triangle_normals) == 2
    assert len(features.vertex_normals) == 4
    assert len(features.local_curvature) == 4
    assert features.planar_regions[0].support == pytest.approx(1.0)
    assert features.planar_regions[0].root_mean_square_residual == pytest.approx(0.0)
    assert features.circular_patches[0].radius == pytest.approx(2.0**0.5)
    assert features.provenance.parent_ids == (entity("mesh"),)


def test_feature_extraction_keeps_disconnected_components_separate() -> None:
    vertices = (
        Point3D(0.0, 0.0, 0.0),
        Point3D(1.0, 0.0, 0.0),
        Point3D(0.0, 1.0, 0.0),
        Point3D(3.0, 0.0, 0.0),
        Point3D(4.0, 0.0, 0.0),
        Point3D(3.0, 1.0, 0.0),
    )
    geometry = MeshGeometry(vertices, ((0, 1, 2), (3, 4, 5)), bounds_for_points(vertices))
    features = MeshFeatureExtractionService(clock=lambda: NOW).extract(
        mesh_object(geometry), geometry
    )

    assert tuple(item.triangle_indices for item in features.components) == ((0,), (1,))
    assert len(features.boundaries) == 2


def test_three_point_circle_seed_validates_span_and_conditioning() -> None:
    service = ThreePointCircleService(clock=lambda: NOW, id_factory=id_factory())
    points = (
        Point3D(1.0, 0.0, 0.0),
        Point3D(0.0, 1.0, 0.0),
        Point3D(-1.0, 0.0, 0.0),
    )
    evidence = (entity("point-1"), entity("point-2"), entity("point-3"))
    seed = service.create_seed(entity("mesh"), points, evidence)

    assert seed.center == Point3D(0.0, 0.0, 0.0)
    assert seed.radius == pytest.approx(1.0)
    assert seed.arc_span_radians == pytest.approx(pi)
    assert set(seed.provenance.parent_ids) == {entity("mesh"), *evidence}
    with pytest.raises(ValueError, match="collinear"):
        service.create_seed(
            entity("mesh"),
            (
                Point3D(0.0, 0.0, 0.0),
                Point3D(1.0, 0.0, 0.0),
                Point3D(2.0, 0.0, 0.0),
            ),
            evidence,
        )
    with pytest.raises(ValueError, match="arc span"):
        service.create_seed(entity("mesh"), points, evidence, minimum_arc_span_radians=3.2)


def test_circle_refinement_preserves_seed_lineage_and_reports_outlier_support() -> None:
    service = ThreePointCircleService(clock=lambda: NOW, id_factory=id_factory())
    evidence = (entity("point-1"), entity("point-2"), entity("point-3"))
    seed = service.create_seed(
        entity("mesh"),
        (
            Point3D(1.0, 0.0, 0.0),
            Point3D(0.0, 1.0, 0.0),
            Point3D(-1.0, 0.0, 0.0),
        ),
        evidence,
    )
    samples = tuple(
        Point3D(cos(index * pi / 4.0), sin(index * pi / 4.0), 0.0) for index in range(8)
    ) + (Point3D(4.0, 4.0, 0.0),)

    result = service.refine(seed, samples, inlier_tolerance=0.05)

    assert result.seed_id == seed.id
    assert result.radius == pytest.approx(1.0)
    assert result.support == pytest.approx(8.0 / 9.0)
    assert result.provenance.parent_ids == (seed.id,)


def test_orientation_analysis_is_versioned_multi_candidate_and_not_auto_accepted() -> None:
    geometry = square_geometry()
    mesh = mesh_object(geometry)
    features = MeshFeatureExtractionService(clock=lambda: NOW).extract(mesh, geometry)
    service = BaselineOrientationAnalysisService(clock=lambda: NOW, id_factory=id_factory())
    request = service.create_request(mesh, (Parameter("minimum_support", 0.1),))
    result = service.analyse(request, features)

    assert request.source_fingerprint == mesh.source_fingerprint
    assert request.coordinate_frame_id == mesh.coordinate_frame_id
    assert request.backend_id == result.backend_id
    assert tuple(item.rank for item in result.candidates) == tuple(
        range(1, len(result.candidates) + 1)
    )
    assert {
        OrientationCandidateKind.SUPPORT_PLANE,
        OrientationCandidateKind.BOUNDARY_PLANE,
        OrientationCandidateKind.AXIS,
        OrientationCandidateKind.NORMAL,
    } <= {item.kind for item in result.candidates}
    assert all(item.rejection_reason is None for item in result.candidates)


def test_orientation_request_rejects_unresolved_units() -> None:
    geometry = square_geometry()
    with pytest.raises(ValueError, match="resolved physical"):
        BaselineOrientationAnalysisService().create_request(
            mesh_object(geometry, resolved_units=False)
        )


def test_profile_extraction_gate_rejects_import_pose_but_allows_explicit_modes() -> None:
    mesh_id = entity("mesh")
    import_pose = OrientationUseAuthorization(mesh_id, OrientationUseMode.IMPORT_POSE, None, None)
    accepted = OrientationUseAuthorization(
        mesh_id, OrientationUseMode.ACCEPTED_HYPOTHESIS, entity("candidate"), None
    )
    sweep = OrientationUseAuthorization(
        mesh_id, OrientationUseMode.RESEARCH_SWEEP, None, entity("parameters")
    )

    with pytest.raises(ValueError, match="accepted orientation"):
        OrientationUsageGate.require_profile_extraction(import_pose)
    OrientationUsageGate.require_profile_extraction(accepted)
    OrientationUsageGate.require_profile_extraction(sweep)


def test_alignment_point_to_origin_is_an_exact_non_destructive_preview() -> None:
    source = primitive(
        "source-point",
        AlignmentPrimitiveKind.POINT,
        "source-frame",
        Point3D(1.0, 2.0, 3.0),
    )
    target = primitive(
        "target-point",
        AlignmentPrimitiveKind.POINT,
        "target-frame",
        Point3D(0.0, 0.0, 0.0),
    )
    preview = AlignmentService(clock=lambda: NOW, id_factory=id_factory()).preview(
        alignment_command(source, target)
    )

    assert apply_transform(preview.transform, source.anchor) == target.anchor
    assert preview.checks[0].status is ConstraintCheckStatus.SATISFIED
    assert source.anchor == Point3D(1.0, 2.0, 3.0)


@pytest.mark.parametrize(
    "source_kind",
    (
        AlignmentPrimitiveKind.LINE_AXIS,
        AlignmentPrimitiveKind.PLANE_NORMAL,
        AlignmentPrimitiveKind.SURFACE_REGION,
    ),
)
def test_directional_alignment_maps_axis_normal_plane_and_surface(
    source_kind: AlignmentPrimitiveKind,
) -> None:
    source = primitive(
        "source",
        source_kind,
        "source-frame",
        Point3D(0.0, 0.0, 0.0),
        Point3D(1.0, 0.0, 0.0),
    )
    target = primitive(
        "target",
        AlignmentPrimitiveKind.LINE_AXIS,
        "target-frame",
        Point3D(1.0, 2.0, 3.0),
        Point3D(0.0, 0.0, 1.0),
    )
    preview = AlignmentService(clock=lambda: NOW, id_factory=id_factory()).preview(
        alignment_command(source, target)
    )

    assert all(item.status is ConstraintCheckStatus.SATISFIED for item in preview.checks)
    if source_kind is AlignmentPrimitiveKind.LINE_AXIS:
        assert len(preview.alternatives) == 1
        assert preview.diagnostics[0].code == "axis_direction_ambiguous"
    else:
        assert preview.alternatives == ()


def test_three_points_and_coordinate_frames_produce_exact_frame_alignment() -> None:
    service = AlignmentService(clock=lambda: NOW, id_factory=id_factory())
    source = service.primitive_from_three_points(
        entity("three-points"),
        entity("source-frame"),
        (
            Point3D(0.0, 0.0, 0.0),
            Point3D(1.0, 0.0, 0.0),
            Point3D(0.0, 1.0, 0.0),
        ),
        (entity("a"), entity("b"), entity("c")),
    )
    target = primitive(
        "target-frame-primitive",
        AlignmentPrimitiveKind.COORDINATE_FRAME,
        "target-frame",
        Point3D(4.0, 5.0, 6.0),
        Point3D(0.0, 1.0, 0.0),
        Point3D(0.0, 0.0, 1.0),
    )
    preview = service.preview(alignment_command(source, target))

    assert all(item.status is ConstraintCheckStatus.SATISFIED for item in preview.checks)
    assert apply_transform(preview.transform, source.anchor) == target.anchor


def test_circle_center_normal_to_frame_reports_unconstrained_twist() -> None:
    source = primitive(
        "circle",
        AlignmentPrimitiveKind.CIRCLE,
        "source-frame",
        Point3D(1.0, 0.0, 0.0),
        Point3D(0.0, 1.0, 0.0),
        radius=2.0,
    )
    target = primitive(
        "frame",
        AlignmentPrimitiveKind.PRINCIPAL_FRAME_BOUNDS,
        "target-frame",
        Point3D(0.0, 0.0, 0.0),
        Point3D(1.0, 0.0, 0.0),
        Point3D(0.0, 1.0, 0.0),
    )
    preview = AlignmentService(clock=lambda: NOW, id_factory=id_factory()).preview(
        alignment_command(source, target)
    )

    assert preview.diagnostics[0].code == "circle_twist_unconstrained"
    assert all(item.status is ConstraintCheckStatus.SATISFIED for item in preview.checks)


def test_camera_alignment_is_separate_from_geometry_transform_history() -> None:
    command_value = CameraAlignmentCommand(
        entity("camera-command"),
        entity("viewport"),
        Point3D(0.0, 0.0, -1.0),
        Point3D(0.0, 1.0, 0.0),
    )
    result = AlignmentService.align_camera(command_value)

    assert result.command_id == command_value.id
    assert result.viewport_id == command_value.viewport_id
    assert not hasattr(result, "transform")


def test_apply_and_all_context_adapters_preserve_preview_and_source() -> None:
    service = AlignmentService(clock=lambda: NOW, id_factory=id_factory())
    source = primitive(
        "source",
        AlignmentPrimitiveKind.POINT,
        "source-frame",
        Point3D(1.0, 0.0, 0.0),
    )
    target = primitive(
        "target",
        AlignmentPrimitiveKind.POINT,
        "target-frame",
        Point3D(0.0, 0.0, 0.0),
    )
    preview = service.preview(alignment_command(source, target))

    applied = service.apply(preview, entity("manual-history"))
    projections = tuple(
        service.adapt_context(preview, kind, entity(f"context-{kind.value}"))
        for kind in AlignmentContextKind
    )

    assert applied.preview_id == preview.id
    assert applied.transform.id != preview.transform.id
    assert applied.provenance.manual_history_id == entity("manual-history")
    assert {item.context_kind for item in projections} == set(AlignmentContextKind)
    assert all(item.transform == preview.transform for item in projections)
    with pytest.raises(FrozenInstanceError):
        source.anchor = Point3D(0.0, 0.0, 0.0)  # type: ignore[misc]
