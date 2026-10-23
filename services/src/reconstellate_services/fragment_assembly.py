"""Application services for manual direct-contact assemblies and joins."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime

from reconstellate_core.fragment_assembly import (
    AssemblyGeometrySnapshot,
    AssemblyMember,
    AssemblyMemberKind,
    DerivedMergedMesh,
    FragmentAssembly,
    FragmentAssemblyStatus,
    FragmentJoin,
    FragmentJoinStatus,
    JoinCorrespondence,
    JoinDecisionSource,
)
from reconstellate_core.geometry3d import Transform3D
from reconstellate_core.geometry3d_ops import apply_transform
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import MeshGeometry, bounds_for_points
from reconstellate_core.provenance import Provenance, Uncertainty


class FragmentAssemblyService:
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
        coordinate_frame_id: EntityId,
        members: tuple[AssemblyMember, ...],
        *,
        joins: tuple[FragmentJoin, ...] = (),
        known_assemblies: Mapping[EntityId, FragmentAssembly] | None = None,
    ) -> FragmentAssembly:
        assembly_id = self._id_factory()
        self._validate_nested_graph(assembly_id, members, known_assemblies or {})
        return self._build(
            assembly_id,
            1,
            None,
            coordinate_frame_id,
            members,
            tuple(item.id for item in joins),
            FragmentAssemblyStatus.DRAFT,
            "fragment-assembly.create",
        )

    def update_member_transform(
        self,
        assembly: FragmentAssembly,
        member_entity_id: EntityId,
        transform: Transform3D,
        manual_history_id: EntityId,
    ) -> FragmentAssembly:
        existing = next(
            (item for item in assembly.members if item.entity_id == member_entity_id), None
        )
        if existing is None:
            raise ValueError("Assembly member does not exist")
        if (
            transform.source_frame_id != existing.transform.source_frame_id
            or transform.target_frame_id != assembly.coordinate_frame_id
        ):
            raise ValueError("Replacement transform uses incompatible frames")
        members = tuple(
            replace(item, transform=transform) if item.entity_id == member_entity_id else item
            for item in assembly.members
        )
        return self._build(
            assembly.id,
            assembly.revision + 1,
            assembly.revision_id,
            assembly.coordinate_frame_id,
            members,
            assembly.join_ids,
            FragmentAssemblyStatus.DRAFT,
            "fragment-assembly.manual-transform",
            manual_history_id=manual_history_id,
        )

    def review(self, assembly: FragmentAssembly, manual_history_id: EntityId) -> FragmentAssembly:
        return self._build(
            assembly.id,
            assembly.revision + 1,
            assembly.revision_id,
            assembly.coordinate_frame_id,
            assembly.members,
            assembly.join_ids,
            FragmentAssemblyStatus.REVIEWED,
            "fragment-assembly.review",
            manual_history_id=manual_history_id,
        )

    def _build(
        self,
        assembly_id: EntityId,
        revision: int,
        predecessor: EntityId | None,
        coordinate_frame_id: EntityId,
        members: tuple[AssemblyMember, ...],
        join_ids: tuple[EntityId, ...],
        status: FragmentAssemblyStatus,
        method_id: str,
        *,
        manual_history_id: EntityId | None = None,
    ) -> FragmentAssembly:
        ordered_members = tuple(sorted(members, key=lambda item: str(item.entity_id)))
        parent_ids = tuple(
            sorted(
                {
                    *(item.revision_id for item in ordered_members),
                    *(item.transform.id for item in ordered_members),
                    *join_ids,
                    *((predecessor,) if predecessor is not None else ()),
                },
                key=str,
            )
        )
        now = self._clock()
        return FragmentAssembly(
            assembly_id,
            self._id_factory(),
            revision,
            predecessor,
            coordinate_frame_id,
            ordered_members,
            tuple(sorted(set(join_ids), key=str)),
            status,
            Provenance(
                method_id,
                "reconstellate-fragment-assembly",
                parent_ids=parent_ids,
                implementation_version="1.0",
                created_at=now,
                manual_history_id=manual_history_id,
            ),
            now,
        )

    @staticmethod
    def _validate_nested_graph(
        prospective_id: EntityId,
        members: tuple[AssemblyMember, ...],
        known: Mapping[EntityId, FragmentAssembly],
    ) -> None:
        def visit(assembly_id: EntityId, path: set[EntityId]) -> None:
            if assembly_id == prospective_id or assembly_id in path:
                raise ValueError("Nested assembly membership contains a cycle")
            assembly = known.get(assembly_id)
            if assembly is None:
                raise ValueError("Nested assembly revision is not available")
            nested_path = {*path, assembly_id}
            for member in assembly.members:
                if member.kind is AssemblyMemberKind.NESTED_ASSEMBLY:
                    visit(member.entity_id, nested_path)

        for member in members:
            if member.kind is AssemblyMemberKind.NESTED_ASSEMBLY:
                visit(member.entity_id, set())


class FragmentJoinService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_candidate(
        self,
        first_participant_id: EntityId,
        second_participant_id: EntityId,
        proposed_transform: Transform3D,
        correspondences: tuple[JoinCorrespondence, ...],
        *,
        method_id: str,
        backend_id: str,
        backend_version: str,
        score: float | None,
        uncertainty: Uncertainty,
    ) -> FragmentJoin:
        return self._build(
            self._id_factory(),
            1,
            None,
            first_participant_id,
            second_participant_id,
            proposed_transform,
            correspondences,
            method_id,
            backend_id,
            backend_version,
            score,
            uncertainty,
            FragmentJoinStatus.CANDIDATE,
            JoinDecisionSource.AUTOMATED,
            None,
        )

    def decide(
        self,
        join: FragmentJoin,
        status: FragmentJoinStatus,
        manual_history_id: EntityId,
    ) -> FragmentJoin:
        if status is FragmentJoinStatus.CANDIDATE:
            raise ValueError("A decision cannot reset a join to candidate")
        return self._build(
            join.id,
            join.revision + 1,
            join.revision_id,
            join.first_participant_id,
            join.second_participant_id,
            join.proposed_transform,
            join.correspondences,
            join.method_id,
            join.backend_id,
            join.backend_version,
            join.score,
            join.uncertainty,
            status,
            JoinDecisionSource.RESEARCHER,
            manual_history_id,
        )

    def _build(
        self,
        join_id: EntityId,
        revision: int,
        predecessor: EntityId | None,
        first: EntityId,
        second: EntityId,
        transform: Transform3D,
        correspondences: tuple[JoinCorrespondence, ...],
        method_id: str,
        backend_id: str,
        backend_version: str,
        score: float | None,
        uncertainty: Uncertainty,
        status: FragmentJoinStatus,
        decision_source: JoinDecisionSource,
        manual_history_id: EntityId | None,
    ) -> FragmentJoin:
        ordered = tuple(sorted(correspondences, key=lambda item: str(item.id)))
        parents = tuple(
            sorted(
                {
                    first,
                    second,
                    transform.id,
                    *(item.id for item in ordered),
                    *((predecessor,) if predecessor is not None else ()),
                },
                key=str,
            )
        )
        now = self._clock()
        return FragmentJoin(
            join_id,
            self._id_factory(),
            revision,
            predecessor,
            first,
            second,
            ordered,
            transform,
            method_id,
            backend_id,
            backend_version,
            score,
            uncertainty,
            status,
            decision_source,
            Provenance(
                "fragment-join.decision" if predecessor else "fragment-join.candidate",
                "reconstellate-fragment-assembly",
                parent_ids=parents,
                implementation_version="1.0",
                created_at=now,
                manual_history_id=manual_history_id,
                uncertainty=uncertainty,
            ),
            now,
        )


class MergedMeshExportService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def export(
        self,
        assembly: FragmentAssembly,
        snapshots: tuple[AssemblyGeometrySnapshot, ...],
    ) -> DerivedMergedMesh:
        by_member = {item.member_entity_id: item for item in snapshots}
        if set(by_member) != {item.entity_id for item in assembly.members}:
            raise ValueError("Merged export requires one exact snapshot per assembly member")
        vertices = []
        triangles = []
        for member in assembly.members:
            snapshot = by_member[member.entity_id]
            if (
                snapshot.member_revision_id != member.revision_id
                or snapshot.transform != member.transform
            ):
                raise ValueError("Merged export snapshot does not match assembly revision")
            offset = len(vertices)
            vertices.extend(
                apply_transform(member.transform, point) for point in snapshot.geometry.vertices
            )
            triangles.extend(
                tuple(index + offset for index in triangle)
                for triangle in snapshot.geometry.triangles
            )
        points = tuple(vertices)
        geometry = MeshGeometry(points, tuple(triangles), bounds_for_points(points))
        now = self._clock()
        provenance = Provenance(
            "fragment-assembly.export-merged-mesh",
            "reconstellate-fragment-assembly",
            parent_ids=(assembly.revision_id,),
            implementation_version="1.0",
            created_at=now,
        )
        return DerivedMergedMesh(
            self._id_factory(), assembly.revision_id, geometry, provenance, now
        )
