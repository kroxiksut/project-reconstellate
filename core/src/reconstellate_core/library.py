"""Versioned local profile-library contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from reconstellate_core.archaeology_context import (
    ChronologicalInterval,
    GeographicRadiusFilter,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.units import LengthUnit

LIBRARY_PROFILE_METADATA_SCHEMA_VERSION = 1
PROFILE_COLLECTION_SCHEMA_VERSION = 1
PROFILE_COLLECTION_MEMBERSHIP_SCHEMA_VERSION = 1
PROFILE_LIBRARY_QUERY_SCHEMA_VERSION = 1


class LibraryProfileKind(StrEnum):
    ACCEPTED_OBSERVED = "accepted_observed"
    REFERENCE = "reference"


class LibraryReviewStatus(StrEnum):
    ACCEPTED = "accepted"


def _validate_revision(
    revision: int,
    supersedes_revision_id: EntityId | None,
    label: str,
) -> None:
    if revision < 1:
        raise ValueError(f"{label} revision must be positive")
    if revision == 1 and supersedes_revision_id is not None:
        raise ValueError(f"Initial {label} revision must not supersede another revision")
    if revision > 1 and supersedes_revision_id is None:
        raise ValueError(f"Later {label} revisions must identify their predecessor")


def _validate_timestamp(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")


def _validate_optional_text(value: str | None, label: str) -> None:
    if value is not None and (not value.strip() or value != value.strip()):
        raise ValueError(f"{label} must be non-empty and trimmed")


@dataclass(frozen=True, slots=True)
class LibraryProfileMetadata:
    """Revisioned catalogue metadata for one accepted or reference profile entity."""

    profile_id: EntityId
    revision_id: EntityId
    revision: int
    kind: LibraryProfileKind
    display_name: str
    evidence_id: EntityId
    source_id: EntityId
    review_decision_id: EntityId
    unit: LengthUnit
    coordinate_frame_id: EntityId
    tags: tuple[str, ...]
    created_at: datetime
    notes: str | None = None
    supersedes_revision_id: EntityId | None = None
    review_status: LibraryReviewStatus = LibraryReviewStatus.ACCEPTED
    schema_version: int = LIBRARY_PROFILE_METADATA_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != LIBRARY_PROFILE_METADATA_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported LibraryProfileMetadata schema version: {self.schema_version}"
            )
        _validate_revision(self.revision, self.supersedes_revision_id, "profile metadata")
        _validate_timestamp(self.created_at, "Profile metadata")
        if not self.display_name.strip() or self.display_name != self.display_name.strip():
            raise ValueError("Profile display name must be non-empty and trimmed")
        _validate_optional_text(self.notes, "Profile notes")
        if self.kind is not LibraryProfileKind.ACCEPTED_OBSERVED:
            raise ValueError("Reference-profile metadata requires the future import workflow")
        normalised = tuple(tag.strip().casefold() for tag in self.tags)
        if any(not tag for tag in normalised):
            raise ValueError("Profile tags must be non-empty")
        if normalised != self.tags:
            raise ValueError("Profile tags must be trimmed and case-normalised")
        if len(set(self.tags)) != len(self.tags):
            raise ValueError("Profile tags must be unique")
        if tuple(sorted(self.tags)) != self.tags:
            raise ValueError("Profile tags must use deterministic order")


@dataclass(frozen=True, slots=True)
class ProfileCollectionRevision:
    collection_id: EntityId
    revision_id: EntityId
    revision: int
    name: str
    created_at: datetime
    description: str | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = PROFILE_COLLECTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_COLLECTION_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported ProfileCollectionRevision schema version: {self.schema_version}"
            )
        _validate_revision(self.revision, self.supersedes_revision_id, "collection")
        _validate_timestamp(self.created_at, "Collection")
        if not self.name.strip() or self.name != self.name.strip():
            raise ValueError("Collection name must be non-empty and trimmed")
        _validate_optional_text(self.description, "Collection description")


@dataclass(frozen=True, slots=True)
class ProfileCollectionMembershipRevision:
    membership_id: EntityId
    revision_id: EntityId
    revision: int
    collection_id: EntityId
    profile_id: EntityId
    active: bool
    created_at: datetime
    supersedes_revision_id: EntityId | None = None
    schema_version: int = PROFILE_COLLECTION_MEMBERSHIP_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_COLLECTION_MEMBERSHIP_SCHEMA_VERSION:
            raise ValueError(
                "Unsupported ProfileCollectionMembershipRevision schema version: "
                f"{self.schema_version}"
            )
        _validate_revision(self.revision, self.supersedes_revision_id, "membership")
        _validate_timestamp(self.created_at, "Collection membership")
        if self.collection_id == self.profile_id:
            raise ValueError("Collection and profile identities must be distinct")


@dataclass(frozen=True, slots=True)
class ProfileLibraryQuery:
    collection_ids: frozenset[EntityId] = frozenset()
    source_ids: frozenset[EntityId] = frozenset()
    units: frozenset[LengthUnit] = frozenset()
    required_tags: frozenset[str] = frozenset()
    culture_concept_ids: frozenset[EntityId] = frozenset()
    chronological_overlap: ChronologicalInterval | None = None
    geographic_radius: GeographicRadiusFilter | None = None
    text: str | None = None
    schema_version: int = PROFILE_LIBRARY_QUERY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_LIBRARY_QUERY_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported ProfileLibraryQuery schema version: {self.schema_version}"
            )
        normalised_tags = frozenset(tag.strip().casefold() for tag in self.required_tags)
        if any(not tag for tag in normalised_tags) or normalised_tags != self.required_tags:
            raise ValueError("Query tags must be non-empty, trimmed and case-normalised")
        if self.text is not None and (not self.text.strip() or self.text != self.text.strip()):
            raise ValueError("Query text must be non-empty and trimmed")
