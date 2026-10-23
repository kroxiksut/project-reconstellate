"""Versioned interchange contracts for vector sources and external records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from reconstellate_core.geometry2d import Point2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import (
    ExternalRecordChangeProposal,
    ExternalRecordLink,
    ExternalRecordSnapshot,
)
from reconstellate_core.provenance import Parameter, Provenance

IMPORT_EXPORT_SCHEMA_VERSION = 1


class VectorSourceFormat(StrEnum):
    SVG = "svg"
    DXF = "dxf"
    CDR = "cdr"


class ImportCapabilityStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    RESEARCH_ONLY = "research_only"


@dataclass(frozen=True, slots=True)
class VectorImportCapability:
    source_format: VectorSourceFormat
    backend_id: str
    backend_version: str
    status: ImportCapabilityStatus
    supported_primitives: tuple[str, ...]
    reason: str | None = None

    def __post_init__(self) -> None:
        if any(not value.strip() for value in (self.backend_id, self.backend_version)):
            raise ValueError("Vector import capability requires backend identity")
        if self.supported_primitives != tuple(sorted(set(self.supported_primitives))):
            raise ValueError("Supported vector primitives must be deterministic")
        if self.status is not ImportCapabilityStatus.AVAILABLE and not self.reason:
            raise ValueError("Unavailable vector capability requires a reason")


@dataclass(frozen=True, slots=True)
class VectorImportRequest:
    id: EntityId
    source_id: EntityId
    source_revision_id: EntityId
    source_format: VectorSourceFormat
    backend_id: str
    backend_version: str
    parameters: tuple[Parameter, ...]
    created_at: datetime
    schema_version: int = IMPORT_EXPORT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != IMPORT_EXPORT_SCHEMA_VERSION:
            raise ValueError("Unsupported vector-import request schema version")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(set(names))):
            raise ValueError("Vector-import parameters must be deterministic")
        _validate_time(self.created_at, "Vector import request")


class VectorPrimitiveKind(StrEnum):
    PATH = "path"
    POLYLINE = "polyline"
    CIRCLE = "circle"
    TEXT = "text"


@dataclass(frozen=True, slots=True)
class ImportedVectorPrimitive:
    id: EntityId
    kind: VectorPrimitiveKind
    points: tuple[Point2D, ...]
    closed: bool
    source_element_id: str

    def __post_init__(self) -> None:
        if (
            not self.source_element_id.strip()
            or self.source_element_id != self.source_element_id.strip()
        ):
            raise ValueError("Imported vector primitive requires a source element id")
        if self.kind is not VectorPrimitiveKind.TEXT and len(self.points) < 2:
            raise ValueError("Imported vector geometry requires at least two points")


@dataclass(frozen=True, slots=True)
class VectorImportPreview:
    request_id: EntityId
    primitives: tuple[ImportedVectorPrimitive, ...]
    content_hash: str
    diagnostics: tuple[str, ...]
    created_at: datetime
    schema_version: int = IMPORT_EXPORT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != IMPORT_EXPORT_SCHEMA_VERSION:
            raise ValueError("Unsupported vector-import preview schema version")
        ids = tuple(item.id for item in self.primitives)
        if not self.primitives or len(ids) != len(set(ids)):
            raise ValueError("Vector preview requires unique primitives")
        _validate_hash(self.content_hash, "Vector preview")
        if self.diagnostics != tuple(sorted(set(self.diagnostics))):
            raise ValueError("Vector preview diagnostics must be deterministic")
        _validate_time(self.created_at, "Vector import preview")


@dataclass(frozen=True, slots=True)
class VectorImportResult:
    id: EntityId
    request_id: EntityId
    preview_hash: str
    selected_primitive_ids: tuple[EntityId, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = IMPORT_EXPORT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != IMPORT_EXPORT_SCHEMA_VERSION:
            raise ValueError("Unsupported vector-import result schema version")
        if not self.selected_primitive_ids or self.selected_primitive_ids != tuple(
            sorted(set(self.selected_primitive_ids), key=str)
        ):
            raise ValueError("Vector import selection must be non-empty and deterministic")
        _validate_hash(self.preview_hash, "Vector import result")
        required = {self.request_id, *self.selected_primitive_ids}
        if not required.issubset(self.provenance.parent_ids):
            raise ValueError("Vector import provenance is incomplete")
        _validate_time(self.created_at, "Vector import result")


class AdapterVerificationStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    INVALID_CONFIGURATION = "invalid_configuration"


@dataclass(frozen=True, slots=True)
class ExternalAdapterVerification:
    adapter_id: str
    adapter_version: str
    mapping_profile_id: str
    mapping_profile_version: str
    status: AdapterVerificationStatus
    diagnostics: tuple[str, ...]
    checked_at: datetime

    def __post_init__(self) -> None:
        values = (
            self.adapter_id,
            self.adapter_version,
            self.mapping_profile_id,
            self.mapping_profile_version,
        )
        if any(not value.strip() for value in values):
            raise ValueError("External adapter verification requires identity")
        if self.diagnostics != tuple(sorted(set(self.diagnostics))):
            raise ValueError("Adapter diagnostics must be deterministic")
        _validate_time(self.checked_at, "Adapter verification")


@dataclass(frozen=True, slots=True)
class ExternalRecordLocator:
    system_id: str
    system_name: str
    record_id: str
    persistent_uri: str | None = None

    def __post_init__(self) -> None:
        for value in (self.system_id, self.system_name, self.record_id):
            if not value.strip() or value != value.strip():
                raise ValueError("External record locator values must be non-empty and trimmed")


@dataclass(frozen=True, slots=True)
class MappedExternalField:
    key: str
    value: str
    source_path: str
    language: str | None = None

    def __post_init__(self) -> None:
        for value in (self.key, self.value, self.source_path):
            if not value.strip() or value != value.strip():
                raise ValueError("Mapped external fields must be non-empty and trimmed")


@dataclass(frozen=True, slots=True)
class ExternalRecordPreview:
    locator: ExternalRecordLocator
    display_label: str
    fields: tuple[MappedExternalField, ...]
    content_hash: str
    mapping_profile_id: str
    mapping_profile_version: str
    retrieved_at: datetime

    def __post_init__(self) -> None:
        keys = tuple(item.key for item in self.fields)
        if not self.fields or keys != tuple(sorted(set(keys))):
            raise ValueError("External preview fields must be non-empty and deterministic")
        _validate_hash(self.content_hash, "External record preview")
        _validate_time(self.retrieved_at, "External record preview")


@dataclass(frozen=True, slots=True)
class LinkedExternalRecord:
    link: ExternalRecordLink
    snapshot: ExternalRecordSnapshot


@dataclass(frozen=True, slots=True)
class ExternalRecheckResult:
    snapshot: ExternalRecordSnapshot
    proposal: ExternalRecordChangeProposal | None


def _validate_hash(value: str, label: str) -> None:
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise ValueError(f"{label} requires a lowercase SHA-256")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
