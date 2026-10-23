"""Registration seeds and controlled comparison result contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite

from reconstellate_core.geometry3d import Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance

REGISTRATION_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class RegistrationSeed:
    id: EntityId
    moving_object_id: EntityId
    fixed_object_id: EntityId
    preview_id: EntityId
    transform: Transform3D
    evidence_ids: tuple[EntityId, ...]
    provenance: Provenance
    created_at: datetime
    schema_version: int = REGISTRATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != REGISTRATION_SCHEMA_VERSION:
            raise ValueError("Unsupported registration-seed schema version")
        if self.moving_object_id == self.fixed_object_id:
            raise ValueError("Registration seed requires distinct objects")
        if self.transform.source_frame_id == self.transform.target_frame_id:
            raise ValueError("Registration seed requires distinct coordinate frames")
        if self.evidence_ids != tuple(sorted(set(self.evidence_ids), key=str)):
            raise ValueError("Registration seed evidence must be unique and deterministic")
        required_parents = {
            self.moving_object_id,
            self.fixed_object_id,
            self.preview_id,
            self.transform.id,
            *self.evidence_ids,
        }
        if not required_parents.issubset(self.provenance.parent_ids):
            raise ValueError(
                "Registration seed provenance must include preview, transform and evidence"
            )
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("Registration seed timestamp must be timezone-aware")


@dataclass(frozen=True, slots=True)
class RegistrationBackendComparison:
    case_id: EntityId
    backend_id: str
    backend_version: str
    transform_id: EntityId
    translation_error: float
    rotation_error_radians: float
    reported_residual: float
    reported_confidence: float

    def __post_init__(self) -> None:
        if not self.backend_id.strip() or not self.backend_version.strip():
            raise ValueError("Registration comparison requires backend identity")
        errors = (self.translation_error, self.rotation_error_radians, self.reported_residual)
        if any(not isfinite(value) or value < 0.0 for value in errors):
            raise ValueError("Registration comparison errors must be finite and non-negative")
        if not isfinite(self.reported_confidence) or not 0.0 <= self.reported_confidence <= 1.0:
            raise ValueError("Registration comparison confidence must be within [0, 1]")
