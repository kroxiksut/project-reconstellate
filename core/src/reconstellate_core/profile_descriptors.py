"""Derived profile descriptors and reference-corpus query projections."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite

from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    ChronologicalInterval,
    GeographicRadiusFilter,
)
from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import (
    LibraryOwnerKind,
    ReferenceProfileRecord,
    ReferenceProfileSourceKind,
    SubjectRefRevision,
)
from reconstellate_core.provenance import Provenance

PROFILE_DESCRIPTOR_SCHEMA_VERSION = 1
REFERENCE_CORPUS_QUERY_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class DescriptorValue:
    name: str
    value: float

    def __post_init__(self) -> None:
        if not self.name.strip() or self.name != self.name.strip():
            raise ValueError("Descriptor value name must be non-empty and trimmed")
        if not isfinite(self.value):
            raise ValueError("Descriptor values must be finite")


@dataclass(frozen=True, slots=True)
class ProfileFeatureDescriptor:
    id: EntityId
    profile_id: EntityId
    profile_kind: LibraryOwnerKind
    profile_revision_id: EntityId
    descriptor_name: str
    descriptor_version: str
    values: tuple[DescriptorValue, ...]
    provenance: Provenance
    schema_version: int = PROFILE_DESCRIPTOR_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_DESCRIPTOR_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported ProfileFeatureDescriptor schema version: {self.schema_version}"
            )
        if self.profile_kind is LibraryOwnerKind.SUBJECT:
            raise ValueError("A descriptor owner must be a profile")
        for label, value in (
            ("name", self.descriptor_name),
            ("version", self.descriptor_version),
        ):
            if not value.strip() or value != value.strip():
                raise ValueError(f"Descriptor {label} must be non-empty and trimmed")
        if not self.values:
            raise ValueError("Profile descriptor requires at least one value")
        names = tuple(item.name for item in self.values)
        if names != tuple(sorted(names)) or len(names) != len(set(names)):
            raise ValueError("Descriptor values must have unique deterministic name order")
        if self.profile_revision_id not in self.provenance.parent_ids:
            raise ValueError("Descriptor provenance must include the exact profile revision")
        if self.provenance.implementation_version is None:
            raise ValueError("Descriptor provenance requires an implementation version")


class ContextConstraintMode(StrEnum):
    SOFT = "soft"
    STRICT = "strict"


@dataclass(frozen=True, slots=True)
class ReferenceCorpusQuery:
    source_kinds: frozenset[ReferenceProfileSourceKind] = frozenset()
    source_namespaces: frozenset[str] = frozenset()
    required_tags: frozenset[str] = frozenset()
    subject_ids: frozenset[EntityId] = frozenset()
    culture_concept_ids: frozenset[EntityId] = frozenset()
    chronological_overlap: ChronologicalInterval | None = None
    geographic_radius: GeographicRadiusFilter | None = None
    descriptor_name: str | None = None
    descriptor_version: str | None = None
    context_mode: ContextConstraintMode = ContextConstraintMode.SOFT
    text: str | None = None
    schema_version: int = REFERENCE_CORPUS_QUERY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != REFERENCE_CORPUS_QUERY_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported ReferenceCorpusQuery schema version: {self.schema_version}"
            )
        if (self.descriptor_name is None) != (self.descriptor_version is None):
            raise ValueError("Descriptor name and version must be selected together")
        for label, value in (
            ("descriptor name", self.descriptor_name),
            ("descriptor version", self.descriptor_version),
            ("text", self.text),
        ):
            if value is not None and (not value.strip() or value != value.strip()):
                raise ValueError(f"Reference query {label} must be non-empty and trimmed")
        if any(not value.strip() or value != value.strip() for value in self.source_namespaces):
            raise ValueError("Reference query source namespaces must be trimmed")
        normalised_tags = frozenset(tag.strip().casefold() for tag in self.required_tags)
        if normalised_tags != self.required_tags or any(not tag for tag in normalised_tags):
            raise ValueError("Reference query tags must be normalised")


@dataclass(frozen=True, slots=True)
class ContextCompatibility:
    culture: bool | None
    chronology: bool | None
    geography: bool | None
    coherent: bool | None

    @property
    def satisfies_all(self) -> bool:
        return self.coherent is not False


@dataclass(frozen=True, slots=True)
class ReferenceCandidateProjection:
    record: ReferenceProfileRecord
    geometry: Profile2D
    descriptor: ProfileFeatureDescriptor | None
    contexts: tuple[ArchaeologicalContextHypothesis, ...]
    subject: SubjectRefRevision | None
    context_compatibility: ContextCompatibility
