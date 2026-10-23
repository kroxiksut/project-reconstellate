"""Versioned external-record and reference-profile library contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_lifecycle import ReferenceProfileV2

LIBRARY_SOURCE_SCHEMA_VERSION = 1


class LibraryOwnerKind(StrEnum):
    ACCEPTED_PROFILE = "accepted_profile"
    REFERENCE_PROFILE = "reference_profile"
    SUBJECT = "subject"


class ExternalRecordLinkRole(StrEnum):
    DESCRIBES_OBJECT = "describes_object"
    FIND_CONTEXT = "find_context"
    REPOSITORY_RECORD = "repository_record"
    PUBLICATION_RECORD = "publication_record"


@dataclass(frozen=True, slots=True)
class ExternalRecordLink:
    id: EntityId
    owner_id: EntityId
    owner_kind: LibraryOwnerKind
    role: ExternalRecordLinkRole
    system_id: str
    system_name: str
    record_id: str
    persistent_uri: str | None
    record_type: str | None
    created_method: str
    created_at: datetime
    schema_version: int = LIBRARY_SOURCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ExternalRecordLink")
        for label, value in (
            ("system id", self.system_id),
            ("system name", self.system_name),
            ("record id", self.record_id),
            ("creation method", self.created_method),
        ):
            _validate_text(value, f"External record {label}")
        _validate_optional_text(self.persistent_uri, "External record URI")
        _validate_optional_text(self.record_type, "External record type")
        _validate_time(self.created_at, "External record link")


@dataclass(frozen=True, slots=True)
class AttributedField:
    key: str
    value: str
    language: str | None = None

    def __post_init__(self) -> None:
        _validate_text(self.key, "Attributed field key")
        _validate_text(self.value, "Attributed field value")
        _validate_optional_text(self.language, "Attributed field language")


@dataclass(frozen=True, slots=True)
class ExternalRecordSnapshot:
    id: EntityId
    link_id: EntityId
    fields: tuple[AttributedField, ...]
    content_hash: str
    retrieved_at: datetime
    display_label: str | None = None
    external_version: str | None = None
    external_fingerprint: str | None = None
    mapping_profile_id: str | None = None
    mapping_profile_version: str | None = None
    schema_version: int = LIBRARY_SOURCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ExternalRecordSnapshot")
        keys = tuple(field.key for field in self.fields)
        if keys != tuple(sorted(keys)) or len(keys) != len(set(keys)):
            raise ValueError("Attributed fields must have unique deterministic key order")
        _validate_hash(self.content_hash, "External record snapshot")
        _validate_time(self.retrieved_at, "External record snapshot")
        for label, value in (
            ("display label", self.display_label),
            ("external version", self.external_version),
            ("external fingerprint", self.external_fingerprint),
        ):
            _validate_optional_text(value, f"Snapshot {label}")
        if (self.mapping_profile_id is None) != (self.mapping_profile_version is None):
            raise ValueError("Mapping profile id and version must be supplied together")
        _validate_optional_text(self.mapping_profile_id, "Mapping profile id")
        _validate_optional_text(self.mapping_profile_version, "Mapping profile version")


@dataclass(frozen=True, slots=True)
class ExternalRecordChangeProposal:
    id: EntityId
    link_id: EntityId
    previous_snapshot_id: EntityId
    proposed_snapshot_id: EntityId
    changed_field_keys: tuple[str, ...]
    created_at: datetime
    schema_version: int = LIBRARY_SOURCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ExternalRecordChangeProposal")
        if self.previous_snapshot_id == self.proposed_snapshot_id:
            raise ValueError("Change proposal requires different snapshots")
        if not self.changed_field_keys:
            raise ValueError("Change proposal requires changed fields")
        if self.changed_field_keys != tuple(sorted(set(self.changed_field_keys))):
            raise ValueError("Changed field keys must be unique and deterministically sorted")
        _validate_time(self.created_at, "External record change proposal")


class ChangeDecisionOutcome(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class ExternalRecordChangeDecision:
    id: EntityId
    proposal_id: EntityId
    outcome: ChangeDecisionOutcome
    decided_at: datetime
    note: str | None = None
    schema_version: int = LIBRARY_SOURCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ExternalRecordChangeDecision")
        _validate_time(self.decided_at, "External record change decision")
        _validate_optional_text(self.note, "Change decision note")


@dataclass(frozen=True, slots=True)
class ExternalAttributedAssertion:
    id: EntityId
    owner_id: EntityId
    snapshot_id: EntityId
    fields: tuple[AttributedField, ...]
    created_at: datetime
    schema_version: int = LIBRARY_SOURCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ExternalAttributedAssertion")
        if not self.fields:
            raise ValueError("Attributed assertion requires at least one selected field")
        keys = tuple(field.key for field in self.fields)
        if keys != tuple(sorted(keys)) or len(keys) != len(set(keys)):
            raise ValueError("Assertion fields must have unique deterministic key order")
        _validate_time(self.created_at, "External attributed assertion")


class ReferenceProfileSourceKind(StrEnum):
    PUBLICATION = "publication"
    REFERENCE_OBJECT = "reference_object"
    REFERENCE_CORPUS = "reference_corpus"


@dataclass(frozen=True, slots=True)
class SubjectRefRevision:
    subject_id: EntityId
    revision_id: EntityId
    revision: int
    display_name: str
    created_at: datetime
    subject_kind: str | None = None
    note: str | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = LIBRARY_SOURCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "SubjectRefRevision")
        if self.revision < 1:
            raise ValueError("Subject revision must be positive")
        if (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Subject predecessor is inconsistent with its revision")
        _validate_text(self.display_name, "Subject display name")
        _validate_optional_text(self.subject_kind, "Subject kind")
        _validate_optional_text(self.note, "Subject note")
        _validate_time(self.created_at, "Subject revision")


@dataclass(frozen=True, slots=True)
class ProfileSubjectAssignmentRevision:
    assignment_id: EntityId
    revision_id: EntityId
    revision: int
    profile_id: EntityId
    profile_kind: LibraryOwnerKind
    subject_id: EntityId
    active: bool
    created_at: datetime
    supersedes_revision_id: EntityId | None = None
    schema_version: int = LIBRARY_SOURCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfileSubjectAssignmentRevision")
        if self.profile_kind is LibraryOwnerKind.SUBJECT:
            raise ValueError("A subject assignment owner must be a profile")
        if self.revision < 1:
            raise ValueError("Subject assignment revision must be positive")
        if (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Assignment predecessor is inconsistent with its revision")
        _validate_time(self.created_at, "Subject assignment revision")


@dataclass(frozen=True, slots=True)
class ReferenceProfileRecord:
    id: EntityId
    reference: ReferenceProfileV2
    display_name: str
    source_kind: ReferenceProfileSourceKind
    source_namespace: str
    source_record_id: str
    source_citation: str
    origin_fingerprint: str
    licence_statement: str
    importer_id: str
    importer_version: str
    tags: tuple[str, ...]
    created_at: datetime
    source_uri: str | None = None
    schema_version: int = LIBRARY_SOURCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ReferenceProfileRecord")
        if self.id != self.reference.id:
            raise ValueError("Reference record and reference profile ids must agree")
        for label, value in (
            ("display name", self.display_name),
            ("source namespace", self.source_namespace),
            ("source record id", self.source_record_id),
            ("source citation", self.source_citation),
            ("licence statement", self.licence_statement),
            ("importer id", self.importer_id),
            ("importer version", self.importer_version),
        ):
            _validate_text(value, f"Reference profile {label}")
        _validate_hash(self.origin_fingerprint, "Reference profile origin")
        _validate_optional_text(self.source_uri, "Reference profile source URI")
        normalised = tuple(tag.strip().casefold() for tag in self.tags)
        if normalised != self.tags or self.tags != tuple(sorted(set(self.tags))):
            raise ValueError("Reference profile tags must be normalised and deterministic")
        _validate_time(self.created_at, "Reference profile record")


def _validate_schema(version: int, label: str) -> None:
    if version != LIBRARY_SOURCE_SCHEMA_VERSION:
        raise ValueError(f"Unsupported {label} schema version: {version}")


def _validate_text(value: str, label: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be non-empty and trimmed")


def _validate_optional_text(value: str | None, label: str) -> None:
    if value is not None:
        _validate_text(value, label)


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")


def _validate_hash(value: str, label: str) -> None:
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise ValueError(f"{label} fingerprint must be lowercase SHA-256")
