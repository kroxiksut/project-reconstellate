from __future__ import annotations

import hashlib
import struct
from datetime import UTC, datetime
from pathlib import Path

import pytest
from reconstellate_backends.mesh_io import BuiltInMeshIOBackend, MeshDecodeError
from reconstellate_contracts.backends import MeshLoadRequest
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import (
    ConstraintDisplayStatus,
    ManualTransformEditKind,
    MeshFormat,
    MeshUnitStatus,
    OrientationConstraint,
    OrientationConstraintDisplay,
    OrientationConstraintKind,
)
from reconstellate_core.provenance import Provenance
from reconstellate_core.sources import ExternalSource, SourceAvailability
from reconstellate_core.units import LengthUnit
from reconstellate_services.mesh_workspace import (
    ManualMeshTransformService,
    MeshWorkspaceService,
)
from reconstellate_services.source_workspace import SourceInspector

NOW = datetime(2026, 10, 4, 22, 0, tzinfo=UTC)


class SourceRepository:
    def __init__(self, source: ExternalSource) -> None:
        self.source = source

    def save(self, source: ExternalSource) -> None:
        self.source = source

    def get(self, source_id: EntityId) -> ExternalSource | None:
        return self.source if source_id == self.source.id else None

    def list_ids(self) -> tuple[EntityId, ...]:
        return (self.source.id,)


class RecordingViewer:
    def __init__(self) -> None:
        self.scenes = []

    def show(self, scene) -> None:
        self.scenes.append(scene)


def id_factory():
    identifiers = iter(EntityId(f"generated-{index}") for index in range(100))
    return lambda: next(identifiers)


def binary_ply() -> bytes:
    header = (
        "ply\n"
        "format binary_little_endian 1.0\n"
        "element vertex 3\n"
        "property float x\nproperty float y\nproperty float z\n"
        "property uchar red\nproperty uchar green\nproperty uchar blue\n"
        "element face 1\n"
        "property list uchar int vertex_indices\n"
        "end_header\n"
    ).encode("ascii")
    vertices = b"".join(
        struct.pack("<fffBBB", *point, 255, 0, 0)
        for point in ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    )
    return header + vertices + struct.pack("<Biii", 3, 0, 1, 2)


def binary_stl() -> bytes:
    normal = (0.0, 0.0, 0.0)
    vertices = (0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    return b"mesh".ljust(80, b"\0") + struct.pack("<I12fH", 1, *normal, *vertices, 0)


def write_mesh(path: Path, payload: bytes) -> tuple[ExternalSource, SourceRepository]:
    path.write_bytes(payload)
    source = SourceInspector().inspect(path)
    return source, SourceRepository(source)


def backend() -> BuiltInMeshIOBackend:
    return BuiltInMeshIOBackend(clock=lambda: NOW, id_factory=id_factory())


@pytest.mark.parametrize(
    ("suffix", "payload", "mesh_format", "expected_triangles"),
    (
        (
            ".obj",
            b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n",
            MeshFormat.OBJ,
            2,
        ),
        (".ply", binary_ply(), MeshFormat.PLY, 1),
        (".stl", binary_stl(), MeshFormat.STL, 1),
    ),
)
def test_builtin_readers_decode_obj_binary_ply_and_binary_stl(
    tmp_path: Path,
    suffix: str,
    payload: bytes,
    mesh_format: MeshFormat,
    expected_triangles: int,
) -> None:
    path = tmp_path / f"mesh{suffix}"
    source, repository = write_mesh(path, payload)
    workspace = MeshWorkspaceService(repository, {mesh_format: backend()})
    result = workspace.import_mesh(source.id, declared_unit=LengthUnit.MILLIMETRE)

    assert result.mesh_object.source_id == source.id
    assert result.mesh_object.source_fingerprint == source.fingerprint
    assert result.mesh_object.mesh_format is mesh_format
    assert result.mesh_object.unit_status is MeshUnitStatus.USER_DECLARED
    assert result.mesh_object.length_unit is LengthUnit.MILLIMETRE
    assert len(result.geometry.triangles) == expected_triangles
    assert path.read_bytes() == payload


def test_mesh_units_remain_unresolved_instead_of_being_guessed(tmp_path: Path) -> None:
    path = tmp_path / "unknown-scale.obj"
    source, repository = write_mesh(path, b"v 0 0 0\nv 2 0 0\nv 0 3 0\nf 1 2 3\n")
    result = MeshWorkspaceService(repository, {MeshFormat.OBJ: backend()}).import_mesh(
        source.id,
        declared_unit=None,
    )
    assert result.mesh_object.unit_status is MeshUnitStatus.UNRESOLVED
    assert result.mesh_object.length_unit is None
    assert result.geometry.bounds.maximum == Point3D(2.0, 3.0, 0.0)


def test_mesh_import_rejects_changed_source_before_decode(tmp_path: Path) -> None:
    path = tmp_path / "changed.obj"
    source, repository = write_mesh(path, b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    path.write_bytes(b"v 0 0 0\nv 2 0 0\nv 0 2 0\nf 1 2 3\n")
    with pytest.raises(ValueError, match="content-identical"):
        MeshWorkspaceService(repository, {MeshFormat.OBJ: backend()}).import_mesh(
            source.id, declared_unit=None
        )
    assert repository.source.availability is SourceAvailability.CHANGED


def test_mesh_backend_rechecks_fingerprint_at_decode_boundary(tmp_path: Path) -> None:
    path = tmp_path / "race.obj"
    source, _ = write_mesh(path, b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    path.write_bytes(b"different")
    with pytest.raises(MeshDecodeError, match="fingerprint"):
        backend().load(
            MeshLoadRequest(
                source.id,
                str(path),
                source.fingerprint,
                MeshFormat.OBJ,
                None,
            )
        )


def imported_obj(tmp_path: Path):
    path = tmp_path / "viewer.obj"
    source, repository = write_mesh(path, b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    workspace = MeshWorkspaceService(repository, {MeshFormat.OBJ: backend()})
    result = workspace.import_mesh(source.id, declared_unit=LengthUnit.CENTIMETRE)
    world = EntityId("world-frame")
    transform = Transform3D(
        EntityId("view-transform"),
        result.mesh_object.coordinate_frame_id,
        world,
        Point3D(0.0, 0.0, 0.0),
        Quaternion.identity(),
    )
    return path, repository, workspace, result, transform


def test_viewer_projection_displays_constraints_and_source_availability(tmp_path: Path) -> None:
    path, _, workspace, result, transform = imported_obj(tmp_path)
    evidence_id = EntityId("plane-pick")
    constraint = OrientationConstraint(
        id=EntityId("constraint"),
        mesh_object_id=result.mesh_object.id,
        kind=OrientationConstraintKind.SUPPORT_PLANE,
        anchor=Point3D(0.0, 0.0, 0.0),
        direction=Point3D(0.0, 0.0, 1.0),
        tolerance=0.1,
        evidence_id=evidence_id,
        provenance=Provenance(
            "orientation.constraint.manual",
            "test",
            parent_ids=(result.mesh_object.id, evidence_id),
            created_at=NOW,
        ),
    )
    display = OrientationConstraintDisplay(
        constraint, ConstraintDisplayStatus.PROPOSED, "Support plane candidate"
    )
    scene = workspace.build_viewer_scene(result.mesh_object, result.geometry, transform, (display,))
    viewer = RecordingViewer()
    workspace.present(scene, viewer)
    assert viewer.scenes == [scene]
    assert scene.source_availability is SourceAvailability.AVAILABLE
    assert scene.constraints[0].constraint.kind is OrientationConstraintKind.SUPPORT_PLANE

    path.unlink()
    missing = workspace.build_viewer_scene(
        result.mesh_object, result.geometry, transform, (display,)
    )
    assert missing.source_availability is SourceAvailability.MISSING
    assert missing.geometry is None


def test_manual_numeric_and_gizmo_edits_are_non_destructive(tmp_path: Path) -> None:
    path, _, _, result, current = imported_obj(tmp_path)
    original_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    service = ManualMeshTransformService(clock=lambda: NOW, id_factory=id_factory())
    numeric = service.numeric_absolute(
        result.mesh_object,
        current,
        translation=Point3D(1.0, 2.0, 3.0),
        rotation=Quaternion.identity(),
        manual_history_id=EntityId("manual-history"),
    )
    gizmo = service.gizmo_delta(
        result.mesh_object,
        numeric.transform,
        translation_delta_in_target=Point3D(0.5, -0.5, 1.0),
        rotation_delta_in_target=Quaternion.identity(),
        manual_history_id=EntityId("manual-history"),
    )

    assert numeric.kind is ManualTransformEditKind.NUMERIC_ABSOLUTE
    assert numeric.predecessor_transform_id == current.id
    assert gizmo.kind is ManualTransformEditKind.GIZMO_DELTA
    assert gizmo.predecessor_transform_id == numeric.transform.id
    assert gizmo.transform.translation == Point3D(1.5, 1.5, 4.0)
    assert current.translation == Point3D(0.0, 0.0, 0.0)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == original_hash


def test_orientation_constraints_reject_non_unit_direction(tmp_path: Path) -> None:
    _, _, _, result, _ = imported_obj(tmp_path)
    evidence_id = EntityId("axis-pick")
    provenance = Provenance(
        "orientation.constraint.manual",
        "test",
        parent_ids=(result.mesh_object.id, evidence_id),
        created_at=NOW,
    )
    with pytest.raises(ValueError, match="unit vector"):
        OrientationConstraint(
            EntityId("bad-axis"),
            result.mesh_object.id,
            OrientationConstraintKind.AXIS,
            Point3D(0.0, 0.0, 0.0),
            Point3D(0.0, 0.0, 2.0),
            0.1,
            evidence_id,
            provenance,
        )
