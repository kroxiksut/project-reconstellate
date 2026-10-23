"""Application workflows for non-destructive mesh import, viewing and transform edits."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from reconstellate_contracts.backends import MeshIOBackend, MeshLoadRequest, MeshLoadResult
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import (
    ManualMeshTransformRevision,
    ManualTransformEditKind,
    MeshFormat,
    MeshGeometry,
    MeshObject,
    MeshViewerScene,
    OrientationConstraintDisplay,
)
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.sources import ExternalSource, SourceAvailability
from reconstellate_core.units import LengthUnit

from reconstellate_services.repositories import ExternalSourceRepository
from reconstellate_services.source_workspace import SourceInspector


class MeshViewerAdapter(Protocol):
    def show(self, scene: MeshViewerScene) -> None: ...


class MeshWorkspaceService:
    def __init__(
        self,
        sources: ExternalSourceRepository,
        adapters: Mapping[MeshFormat, MeshIOBackend],
        inspector: SourceInspector | None = None,
    ) -> None:
        self._sources = sources
        self._adapters = dict(adapters)
        self._inspector = inspector or SourceInspector()

    def import_mesh(
        self,
        source_id: EntityId,
        *,
        declared_unit: LengthUnit | None,
        parameters: tuple[Parameter, ...] = (),
    ) -> MeshLoadResult:
        source = self._source(source_id)
        checked = self._inspector.check(source)
        self._sources.save(checked)
        if checked.availability is not SourceAvailability.AVAILABLE:
            raise ValueError("Mesh import requires an available content-identical source")
        mesh_format = self._format(Path(checked.path))
        adapter = self._adapters.get(mesh_format)
        if adapter is None:
            raise ValueError(f"No mesh IO adapter for format: {mesh_format.value}")
        return adapter.load(
            MeshLoadRequest(
                source_id=checked.id,
                source_path=checked.path,
                source_fingerprint=checked.fingerprint,
                mesh_format=mesh_format,
                declared_unit=declared_unit,
                parameters=tuple(sorted(parameters, key=lambda item: item.name)),
            )
        )

    def build_viewer_scene(
        self,
        mesh_object: MeshObject,
        geometry: MeshGeometry,
        transform: Transform3D,
        constraints: tuple[OrientationConstraintDisplay, ...] = (),
    ) -> MeshViewerScene:
        source = self._source(mesh_object.source_id)
        checked = self._inspector.check(source)
        self._sources.save(checked)
        available = (
            checked.availability is SourceAvailability.AVAILABLE
            and checked.fingerprint.matches_content(mesh_object.source_fingerprint)
        )
        availability = checked.availability
        if availability is SourceAvailability.AVAILABLE and not available:
            availability = SourceAvailability.CHANGED
        return MeshViewerScene(
            mesh_object=mesh_object,
            geometry=geometry if available else None,
            transform=transform,
            source_availability=availability,
            constraints=tuple(sorted(constraints, key=lambda item: str(item.constraint.id))),
        )

    @staticmethod
    def present(scene: MeshViewerScene, viewer: MeshViewerAdapter) -> None:
        viewer.show(scene)

    def _source(self, source_id: EntityId) -> ExternalSource:
        source = self._sources.get(source_id)
        if source is None:
            raise LookupError(f"External mesh source not found: {source_id}")
        return source

    @staticmethod
    def _format(path: Path) -> MeshFormat:
        try:
            return MeshFormat(path.suffix.casefold().lstrip("."))
        except ValueError as error:
            raise ValueError(f"Unsupported mesh extension: {path.suffix}") from error


class ManualMeshTransformService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def numeric_absolute(
        self,
        mesh_object: MeshObject,
        current: Transform3D,
        *,
        translation: Point3D,
        rotation: Quaternion,
        manual_history_id: EntityId,
    ) -> ManualMeshTransformRevision:
        return self._revision(
            mesh_object,
            current,
            Transform3D(
                self._id_factory(),
                current.source_frame_id,
                current.target_frame_id,
                translation,
                rotation,
            ),
            ManualTransformEditKind.NUMERIC_ABSOLUTE,
            manual_history_id,
            (),
        )

    def gizmo_delta(
        self,
        mesh_object: MeshObject,
        current: Transform3D,
        *,
        translation_delta_in_target: Point3D,
        rotation_delta_in_target: Quaternion,
        manual_history_id: EntityId,
    ) -> ManualMeshTransformRevision:
        rotation = _multiply_quaternions(rotation_delta_in_target, current.rotation)
        translation = Point3D(
            current.translation.x + translation_delta_in_target.x,
            current.translation.y + translation_delta_in_target.y,
            current.translation.z + translation_delta_in_target.z,
        )
        return self._revision(
            mesh_object,
            current,
            Transform3D(
                self._id_factory(),
                current.source_frame_id,
                current.target_frame_id,
                translation,
                rotation,
            ),
            ManualTransformEditKind.GIZMO_DELTA,
            manual_history_id,
            (Parameter("delta_space", "target_frame_object_origin"),),
        )

    def _revision(
        self,
        mesh_object: MeshObject,
        current: Transform3D,
        result: Transform3D,
        kind: ManualTransformEditKind,
        manual_history_id: EntityId,
        parameters: tuple[Parameter, ...],
    ) -> ManualMeshTransformRevision:
        if current.source_frame_id != mesh_object.coordinate_frame_id:
            raise ValueError("Manual edit transform must originate in mesh coordinate frame")
        now = self._clock()
        provenance = Provenance(
            method_id=f"mesh.transform.{kind.value}",
            implementation_id="reconstellate-mesh-workspace",
            implementation_version="1.0",
            parent_ids=(mesh_object.id, current.id),
            parameters=parameters,
            created_at=now,
            manual_history_id=manual_history_id,
        )
        return ManualMeshTransformRevision(
            id=self._id_factory(),
            mesh_object_id=mesh_object.id,
            predecessor_transform_id=current.id,
            transform=result,
            kind=kind,
            provenance=provenance,
            created_at=now,
        )


def _multiply_quaternions(first: Quaternion, second: Quaternion) -> Quaternion:
    values = (
        first.w * second.w - first.x * second.x - first.y * second.y - first.z * second.z,
        first.w * second.x + first.x * second.w + first.y * second.z - first.z * second.y,
        first.w * second.y - first.x * second.z + first.y * second.w + first.z * second.x,
        first.w * second.z + first.x * second.y - first.y * second.x + first.z * second.w,
    )
    return Quaternion(*values)
