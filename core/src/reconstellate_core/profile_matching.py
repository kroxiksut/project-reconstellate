"""Candidate-retrieval contracts for profile matching."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.archaeology_context import (
    ChronologicalInterval,
    GeographicRadiusFilter,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import ReferenceProfileSourceKind
from reconstellate_core.profile_descriptors import ContextConstraintMode
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty

PROFILE_RETRIEVAL_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class ComponentWeight:
    name: str
    value: float

    def __post_init__(self) -> None:
        if self.name not in {"geometry", "culture", "chronology", "geography"}:
            raise ValueError(f"Unsupported retrieval score component: {self.name}")
        if not isfinite(self.value) or self.value < 0.0:
            raise ValueError("Retrieval component weight must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class ReferenceSearchContext:
    id: EntityId
    selected_context_revision_ids: tuple[EntityId, ...]
    culture_concept_ids: tuple[EntityId, ...]
    chronological_interval: ChronologicalInterval | None
    geographic_radius: GeographicRadiusFilter | None
    mode: ContextConstraintMode
    weights: tuple[ComponentWeight, ...]
    created_at: datetime
    schema_version: int = PROFILE_RETRIEVAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ReferenceSearchContext")
        for label, values in (
            ("selected context revisions", self.selected_context_revision_ids),
            ("culture concepts", self.culture_concept_ids),
        ):
            if values != tuple(sorted(set(values), key=str)):
                raise ValueError(f"Search {label} must be unique and deterministic")
        names = tuple(weight.name for weight in self.weights)
        if names != tuple(sorted(names)) or len(names) != len(set(names)):
            raise ValueError("Search weights must have unique deterministic names")
        weight_map = {weight.name: weight.value for weight in self.weights}
        if weight_map.get("geometry", 0.0) <= 0.0:
            raise ValueError("Reference search requires a positive geometry weight")
        _validate_time(self.created_at, "Reference search context")


@dataclass(frozen=True, slots=True)
class ReferenceCorpusScope:
    source_kinds: tuple[ReferenceProfileSourceKind, ...] = ()
    source_namespaces: tuple[str, ...] = ()
    required_tags: tuple[str, ...] = ()
    subject_ids: tuple[EntityId, ...] = ()

    def __post_init__(self) -> None:
        if self.source_kinds != tuple(sorted(set(self.source_kinds), key=str)):
            raise ValueError("Corpus source kinds must be unique and deterministic")
        if self.source_namespaces != tuple(sorted(set(self.source_namespaces))):
            raise ValueError("Corpus source namespaces must be unique and deterministic")
        if any(not value.strip() or value != value.strip() for value in self.source_namespaces):
            raise ValueError("Corpus source namespaces must be non-empty and trimmed")
        if self.required_tags != tuple(sorted(set(self.required_tags))):
            raise ValueError("Corpus tags must be unique and deterministic")
        if any(not tag or tag != tag.casefold() for tag in self.required_tags):
            raise ValueError("Corpus tags must be non-empty and case-normalised")
        if self.subject_ids != tuple(sorted(set(self.subject_ids), key=str)):
            raise ValueError("Corpus subject ids must be unique and deterministic")


@dataclass(frozen=True, slots=True)
class ProfileRetrievalRequest:
    id: EntityId
    target_profile_id: EntityId
    target_profile_revision_id: EntityId
    target_descriptor_id: EntityId
    descriptor_name: str
    descriptor_version: str
    corpus_scope: ReferenceCorpusScope
    search_context: ReferenceSearchContext
    backend_id: str
    backend_version: str
    parameters: tuple[Parameter, ...]
    idempotency_key: str
    actor_id: str
    created_at: datetime
    schema_version: int = PROFILE_RETRIEVAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfileRetrievalRequest")
        if self.target_profile_id != self.target_profile_revision_id:
            raise ValueError("Baseline retrieval requires an immutable target profile revision")
        for label, value in (
            ("descriptor name", self.descriptor_name),
            ("descriptor version", self.descriptor_version),
            ("backend id", self.backend_id),
            ("backend version", self.backend_version),
            ("idempotency key", self.idempotency_key),
            ("actor id", self.actor_id),
        ):
            _validate_text(value, f"Retrieval {label}")
        parameter_names = tuple(parameter.name for parameter in self.parameters)
        if parameter_names != tuple(sorted(parameter_names)) or len(parameter_names) != len(
            set(parameter_names)
        ):
            raise ValueError("Retrieval parameters must have unique deterministic names")
        _validate_time(self.created_at, "Profile retrieval request")


class RetrievalAttemptStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED_WITH_CANDIDATES = "completed_with_candidates"
    COMPLETED_NO_CANDIDATES = "completed_no_candidates"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"

    @property
    def terminal(self) -> bool:
        return self not in {self.QUEUED, self.RUNNING}


@dataclass(frozen=True, slots=True)
class ProfileRetrievalAttempt:
    id: EntityId
    revision_id: EntityId
    revision: int
    request_id: EntityId
    status: RetrievalAttemptStatus
    candidate_ids: tuple[EntityId, ...]
    started_at: datetime
    updated_at: datetime
    correlation_id: str
    error_code: str | None = None
    diagnostics: str | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = PROFILE_RETRIEVAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfileRetrievalAttempt")
        if self.revision < 1 or (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Retrieval attempt revision chain is inconsistent")
        if len(self.candidate_ids) != len(set(self.candidate_ids)):
            raise ValueError("Retrieval candidate ids must be unique")
        if self.status is RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES:
            if not self.candidate_ids:
                raise ValueError("Completed-with-candidates attempt requires candidates")
        elif self.candidate_ids:
            raise ValueError("Only completed-with-candidates attempt may expose candidates")
        if self.status is RetrievalAttemptStatus.FAILED:
            _validate_text(self.error_code or "", "Retrieval error code")
            _validate_text(self.diagnostics or "", "Retrieval diagnostics")
        elif self.error_code is not None or self.diagnostics is not None:
            raise ValueError("Only a failed retrieval attempt may carry error diagnostics")
        _validate_text(self.correlation_id, "Retrieval correlation id")
        _validate_time(self.started_at, "Retrieval attempt start")
        _validate_time(self.updated_at, "Retrieval attempt update")
        if self.updated_at < self.started_at:
            raise ValueError("Retrieval attempt update cannot precede its start")


@dataclass(frozen=True, slots=True)
class RetrievalScoreComponent:
    name: str
    score: float | None
    weight: float
    explanation: str

    def __post_init__(self) -> None:
        if self.name not in {"geometry", "culture", "chronology", "geography"}:
            raise ValueError(f"Unsupported retrieval score component: {self.name}")
        if self.score is not None and (not isfinite(self.score) or not 0.0 <= self.score <= 1.0):
            raise ValueError("Retrieval component score must be between 0 and 1")
        if not isfinite(self.weight) or self.weight < 0.0:
            raise ValueError("Retrieval component weight must be finite and non-negative")
        _validate_text(self.explanation, "Retrieval score explanation")


@dataclass(frozen=True, slots=True)
class ProfileRetrievalCandidate:
    id: EntityId
    attempt_id: EntityId
    rank: int
    reference_profile_id: EntityId
    reference_revision_id: EntityId
    target_descriptor_id: EntityId
    reference_descriptor_id: EntityId
    components: tuple[RetrievalScoreComponent, ...]
    overall_score: float
    provenance: Provenance
    uncertainty: Uncertainty | None = None
    schema_version: int = PROFILE_RETRIEVAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfileRetrievalCandidate")
        if self.rank < 1:
            raise ValueError("Retrieval candidate rank must be positive")
        names = tuple(component.name for component in self.components)
        if names != tuple(sorted(names)) or len(names) != len(set(names)):
            raise ValueError("Retrieval score components must be unique and deterministic")
        if not isfinite(self.overall_score) or not 0.0 <= self.overall_score <= 1.0:
            raise ValueError("Retrieval overall score must be between 0 and 1")
        required_parents = {
            self.attempt_id,
            self.reference_revision_id,
            self.target_descriptor_id,
            self.reference_descriptor_id,
        }
        if not required_parents.issubset(self.provenance.parent_ids):
            raise ValueError("Retrieval candidate provenance is missing frozen parents")
        if self.provenance.implementation_version is None:
            raise ValueError("Retrieval candidate requires backend version provenance")


def _validate_schema(version: int, label: str) -> None:
    if version != PROFILE_RETRIEVAL_SCHEMA_VERSION:
        raise ValueError(f"Unsupported {label} schema version: {version}")


def _validate_text(value: str, label: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be non-empty and trimmed")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
