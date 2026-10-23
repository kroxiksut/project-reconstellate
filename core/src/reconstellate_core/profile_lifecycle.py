"""Immutable profile acceptance and manual-edit contracts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from reconstellate_core.geometry2d import Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance

PROFILE_LIFECYCLE_SCHEMA_VERSION = 1


class EvidenceKind(StrEnum):
    RASTER_PROFILE = "raster_profile"
    SECTION_PROFILE = "section_profile"
    IMPORTED_PROFILE = "imported_profile"
    MANUAL_PROFILE = "manual_profile"


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    kind: EvidenceKind
    evidence_id: EntityId


class ManualEditOperationKind(StrEnum):
    REPLACE_POINT = "replace_point"
    INSERT_POINT = "insert_point"
    REMOVE_POINT = "remove_point"


@dataclass(frozen=True, slots=True)
class ManualEditOperation:
    sequence: int
    kind: ManualEditOperationKind
    index: int
    before: Point2D | None
    after: Point2D | None

    def __post_init__(self) -> None:
        if self.sequence < 1 or self.index < 0:
            raise ValueError("Manual edit sequence must be positive and index non-negative")
        if self.kind is ManualEditOperationKind.REPLACE_POINT and (
            self.before is None or self.after is None
        ):
            raise ValueError("Replace point operation requires before and after points")
        if self.kind is ManualEditOperationKind.INSERT_POINT and (
            self.before is not None or self.after is None
        ):
            raise ValueError("Insert point operation requires only an after point")
        if self.kind is ManualEditOperationKind.REMOVE_POINT and (
            self.before is None or self.after is not None
        ):
            raise ValueError("Remove point operation requires only a before point")


@dataclass(frozen=True, slots=True)
class ManualEditHistory:
    id: EntityId
    parent_entity_id: EntityId
    operations: tuple[ManualEditOperation, ...]
    provenance: Provenance
    schema_version: int = PROFILE_LIFECYCLE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_LIFECYCLE_SCHEMA_VERSION:
            raise ValueError(f"Unsupported profile lifecycle schema version: {self.schema_version}")
        if not self.operations:
            raise ValueError("ManualEditHistory requires at least one operation")
        sequences = tuple(operation.sequence for operation in self.operations)
        if sequences != tuple(range(1, len(self.operations) + 1)):
            raise ValueError("Manual edit operation sequences must be contiguous")


@dataclass(frozen=True, slots=True)
class ObservedProfileV2:
    id: EntityId
    profile: Profile2D
    evidence: EvidenceRef
    provenance: Provenance
    schema_version: int = PROFILE_LIFECYCLE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_LIFECYCLE_SCHEMA_VERSION:
            raise ValueError(f"Unsupported profile lifecycle schema version: {self.schema_version}")
        if self.id == self.profile.id:
            raise ValueError("Observed profile and Profile2D ids must be distinct")


@dataclass(frozen=True, slots=True)
class ReferenceProfileV2:
    id: EntityId
    observed_profile_id: EntityId | None
    profile: Profile2D | None
    provenance: Provenance
    schema_version: int = PROFILE_LIFECYCLE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_LIFECYCLE_SCHEMA_VERSION:
            raise ValueError(f"Unsupported profile lifecycle schema version: {self.schema_version}")
        if (self.observed_profile_id is None) == (self.profile is None):
            raise ValueError("ReferenceProfileV2 requires exactly one profile origin")
        if self.profile is not None and self.id == self.profile.id:
            raise ValueError("Reference profile and Profile2D ids must be distinct")
