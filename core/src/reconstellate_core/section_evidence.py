"""Typed evidence contracts for profiles extracted from three-dimensional sections."""

from __future__ import annotations

from dataclasses import dataclass

from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance

SECTION_PROFILE_EVIDENCE_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class SectionProfileEvidence:
    """Immutable references required to reproduce one 3D section profile."""

    id: EntityId
    source_entity_id: EntityId
    source_revision_id: EntityId
    section_definition_id: EntityId
    section_definition_revision_id: EntityId
    source_frame_id: EntityId
    profile_frame_id: EntityId
    coordinate_transform_id: EntityId
    provenance: Provenance
    schema_version: int = SECTION_PROFILE_EVIDENCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SECTION_PROFILE_EVIDENCE_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported SectionProfileEvidence schema version: {self.schema_version}"
            )
        if self.source_entity_id == self.source_revision_id:
            raise ValueError("Section source entity and revision ids must be distinct")
        if self.section_definition_id == self.section_definition_revision_id:
            raise ValueError("Section definition and revision ids must be distinct")
        if self.source_frame_id == self.profile_frame_id:
            raise ValueError("Section source and profile frame ids must be distinct")
