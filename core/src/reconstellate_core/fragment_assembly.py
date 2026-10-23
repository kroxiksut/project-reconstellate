"""Versioned contracts for direct-contact fragment assemblies and joins."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import MeshGeometry
from reconstellate_core.provenance import Provenance, Uncertainty

FRAGMENT_ASSEMBLY_SCHEMA_VERSION = 1


class AssemblyMemberKind(StrEnum):
    MESH_OBJECT = "mesh_object"
    NESTED_ASSEMBLY = "nested_assembly"


class FragmentAssemblyStatus(StrEnum):
    DRAFT = "draft"
    REVIEWED = "reviewed"


@dataclass(frozen=True, slots=True)
class AssemblyMember:
    entity_id: EntityId
    revision_id: EntityId
    kind: AssemblyMemberKind
    transform: Transform3D

    def __post_init__(self) -> None:
        if self.entity_id == self.revision_id:
            raise ValueError("Assembly member entity and revision ids must differ")


@dataclass(frozen=True, slots=True)
class FragmentAssembly:
    id: EntityId
    revision_id: EntityId
    revision: int
    supersedes_revision_id: EntityId | None
    coordinate_frame_id: EntityId
    members: tuple[AssemblyMember, ...]
    join_ids: tuple[EntityId, ...]
    status: FragmentAssemblyStatus
    provenance: Provenance
    created_at: datetime
    schema_version: int = FRAGMENT_ASSEMBLY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != FRAGMENT_ASSEMBLY_SCHEMA_VERSION:
            raise ValueError("Unsupported fragment-assembly schema version")
        if self.id == self.revision_id or self.revision < 1:
            raise ValueError("Assembly requires distinct identity and positive revision")
        if (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Assembly revision chain is inconsistent")
        if len(self.members) < 2:
            raise ValueError("Assembly requires at least two members")
        member_ids = tuple(item.entity_id for item in self.members)
        if member_ids != tuple(sorted(set(member_ids), key=str)):
            raise ValueError("Assembly members must be unique and deterministic")
        if self.id in member_ids:
            raise ValueError("Assembly cannot directly contain itself")
        if any(item.transform.target_frame_id != self.coordinate_frame_id for item in self.members):
            raise ValueError("Member transforms must target the assembly frame")
        if self.join_ids != tuple(sorted(set(self.join_ids), key=str)):
            raise ValueError("Assembly joins must be unique and deterministic")
        required = {item.revision_id for item in self.members}
        required.update(item.transform.id for item in self.members)
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Assembly provenance must include member revisions and transforms")
        _validate_time(self.created_at, "Assembly")


class CorrespondenceKind(StrEnum):
    POINT = "point"
    REGION = "region"
    BOUNDARY = "boundary"


@dataclass(frozen=True, slots=True)
class JoinCorrespondence:
    id: EntityId
    kind: CorrespondenceKind
    first_participant_id: EntityId
    second_participant_id: EntityId
    first_anchor: Point3D | None
    second_anchor: Point3D | None
    first_region_id: EntityId | None
    second_region_id: EntityId | None
    evidence_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        if self.first_participant_id == self.second_participant_id:
            raise ValueError("Join correspondence requires two participants")
        point_payload = self.first_anchor is not None and self.second_anchor is not None
        region_payload = self.first_region_id is not None and self.second_region_id is not None
        if self.kind is CorrespondenceKind.POINT:
            if not point_payload or region_payload:
                raise ValueError("Point correspondence requires only two anchors")
        elif not region_payload or point_payload:
            raise ValueError("Region/boundary correspondence requires only two region ids")
        if self.evidence_ids != tuple(sorted(set(self.evidence_ids), key=str)):
            raise ValueError("Correspondence evidence must be unique and deterministic")


class FragmentJoinStatus(StrEnum):
    CANDIDATE = "candidate"
    PROBABLE = "probable"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class JoinDecisionSource(StrEnum):
    AUTOMATED = "automated"
    RESEARCHER = "researcher"


@dataclass(frozen=True, slots=True)
class FragmentJoin:
    id: EntityId
    revision_id: EntityId
    revision: int
    supersedes_revision_id: EntityId | None
    first_participant_id: EntityId
    second_participant_id: EntityId
    correspondences: tuple[JoinCorrespondence, ...]
    proposed_transform: Transform3D
    method_id: str
    backend_id: str
    backend_version: str
    score: float | None
    uncertainty: Uncertainty
    status: FragmentJoinStatus
    decision_source: JoinDecisionSource
    provenance: Provenance
    created_at: datetime
    schema_version: int = FRAGMENT_ASSEMBLY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != FRAGMENT_ASSEMBLY_SCHEMA_VERSION:
            raise ValueError("Unsupported fragment-join schema version")
        if self.id == self.revision_id or self.revision < 1:
            raise ValueError("Join requires distinct identity and positive revision")
        if (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Join revision chain is inconsistent")
        if self.first_participant_id == self.second_participant_id:
            raise ValueError("Fragment join requires two participants")
        if (
            not self.method_id.strip()
            or not self.backend_id.strip()
            or not self.backend_version.strip()
        ):
            raise ValueError("Fragment join requires method and backend identity")
        if self.score is not None and (not isfinite(self.score) or not 0.0 <= self.score <= 1.0):
            raise ValueError("Join score must be within [0, 1]")
        if (
            self.status is FragmentJoinStatus.CONFIRMED
            and self.decision_source is not JoinDecisionSource.RESEARCHER
        ):
            raise ValueError("Automated join cannot become confirmed")
        correspondence_ids = tuple(item.id for item in self.correspondences)
        if correspondence_ids != tuple(sorted(set(correspondence_ids), key=str)):
            raise ValueError("Join correspondences must be unique and deterministic")
        participants = {self.first_participant_id, self.second_participant_id}
        if any(
            {item.first_participant_id, item.second_participant_id} != participants
            for item in self.correspondences
        ):
            raise ValueError("Join correspondence participants do not match the join")
        required = {
            self.first_participant_id,
            self.second_participant_id,
            self.proposed_transform.id,
        }
        required.update(correspondence_ids)
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Join provenance is incomplete")
        _validate_time(self.created_at, "Fragment join")


@dataclass(frozen=True, slots=True)
class AssemblyGeometrySnapshot:
    member_entity_id: EntityId
    member_revision_id: EntityId
    geometry: MeshGeometry
    transform: Transform3D


@dataclass(frozen=True, slots=True)
class DerivedMergedMesh:
    id: EntityId
    assembly_revision_id: EntityId
    geometry: MeshGeometry
    provenance: Provenance
    created_at: datetime

    def __post_init__(self) -> None:
        if self.assembly_revision_id not in self.provenance.parent_ids:
            raise ValueError("Merged mesh provenance must include assembly revision")
        _validate_time(self.created_at, "Merged mesh")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
