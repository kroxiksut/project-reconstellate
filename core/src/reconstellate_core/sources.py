"""Versioned references to source assets kept outside project packages."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from re import fullmatch

from reconstellate_core.identifiers import EntityId

EXTERNAL_SOURCE_SCHEMA_VERSION = 1


class SourceAvailability(StrEnum):
    AVAILABLE = "available"
    MISSING = "missing"
    CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class SourceFingerprint:
    sha256: str
    byte_size: int
    modified_at: datetime

    def __post_init__(self) -> None:
        if fullmatch(r"[0-9a-f]{64}", self.sha256) is None:
            raise ValueError("Source SHA-256 must be a lowercase 64-character hex digest")
        if self.byte_size < 0:
            raise ValueError("Source byte size must be non-negative")
        if self.modified_at.tzinfo is None or self.modified_at.utcoffset() is None:
            raise ValueError("Source modified time must be timezone-aware")

    def matches_content(self, other: SourceFingerprint) -> bool:
        """Compare durable content identity without treating mtime as file identity."""

        return self.sha256 == other.sha256 and self.byte_size == other.byte_size


@dataclass(frozen=True, slots=True)
class ExternalSource:
    """A non-destructive reference to a PDF, raster, mesh, or another source file."""

    id: EntityId
    path: str
    fingerprint: SourceFingerprint
    media_type: str
    availability: SourceAvailability
    source_uri: str | None = None
    prior_paths: tuple[str, ...] = ()
    schema_version: int = EXTERNAL_SOURCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != EXTERNAL_SOURCE_SCHEMA_VERSION:
            raise ValueError(f"Unsupported external-source schema version: {self.schema_version}")
        if not self.path or self.path.isspace():
            raise ValueError("External source path must not be empty")
        if not self.media_type or self.media_type.isspace():
            raise ValueError("External source media type must not be empty")
        if self.source_uri is not None and not self.source_uri:
            raise ValueError("External source URI must not be empty when present")
        if self.path in self.prior_paths:
            raise ValueError("Current source path must not also appear in prior paths")
        if len(self.prior_paths) != len(set(self.prior_paths)):
            raise ValueError("Prior source paths must be unique")
