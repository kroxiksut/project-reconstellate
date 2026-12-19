"""Subject, descriptor and reference-corpus query application services."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from math import asin, cos, radians, sin, sqrt
from typing import Protocol

from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    ContextStatus,
)
from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import (
    LibraryOwnerKind,
    ProfileSubjectAssignmentRevision,
    ReferenceProfileRecord,
    SubjectRefRevision,
)
from reconstellate_core.profile_descriptors import (
    ContextCompatibility,
    ContextConstraintMode,
    DescriptorValue,
    ProfileFeatureDescriptor,
    ReferenceCandidateProjection,
    ReferenceCorpusQuery,
)
from reconstellate_core.provenance import Provenance

from reconstellate_services.repositories import (
    LibrarySubjectRepository,
    ProfileDescriptorRepository,
    ReferenceCorpusRepository,
)


class LibrarySubjectService:
    def __init__(
        self,
        repository: LibrarySubjectRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create(
        self,
        display_name: str,
        *,
        subject_kind: str | None = None,
        note: str | None = None,
    ) -> SubjectRefRevision:
        subject = SubjectRefRevision(
            subject_id=self._id_factory(),
            revision_id=self._id_factory(),
            revision=1,
            display_name=display_name.strip(),
            subject_kind=None if subject_kind is None else subject_kind.strip(),
            note=None if note is None else note.strip(),
            created_at=self._clock(),
        )
        self._repository.append_subject_revision(subject, None)
        return subject

    def revise(
        self,
        subject_id: EntityId,
        *,
        display_name: str,
        subject_kind: str | None,
        note: str | None,
    ) -> SubjectRefRevision:
        current = self._repository.get_subject(subject_id)
        if current is None:
            raise ValueError("Library subject does not exist")
        revised = replace(
            current,
            revision_id=self._id_factory(),
            revision=current.revision + 1,
            supersedes_revision_id=current.revision_id,
            display_name=display_name.strip(),
            subject_kind=None if subject_kind is None else subject_kind.strip(),
            note=None if note is None else note.strip(),
            created_at=self._clock(),
        )
        self._repository.append_subject_revision(revised, current.revision_id)
        return revised

    def set_profile_subject(
        self,
        profile_id: EntityId,
        profile_kind: LibraryOwnerKind,
        subject_id: EntityId | None,
    ) -> ProfileSubjectAssignmentRevision | None:
        current = self._repository.get_profile_subject_assignment(profile_id)
        if subject_id is None and current is None:
            return None
        if current is not None and (
            (subject_id is None and not current.active)
            or (subject_id == current.subject_id and current.active)
        ):
            return current
        if subject_id is None:
            assert current is not None
            assignment_subject_id = current.subject_id
        else:
            assignment_subject_id = subject_id
        assignment = ProfileSubjectAssignmentRevision(
            assignment_id=self._id_factory() if current is None else current.assignment_id,
            revision_id=self._id_factory(),
            revision=1 if current is None else current.revision + 1,
            profile_id=profile_id,
            profile_kind=profile_kind,
            subject_id=assignment_subject_id,
            active=subject_id is not None,
            created_at=self._clock(),
            supersedes_revision_id=None if current is None else current.revision_id,
        )
        self._repository.append_profile_subject_assignment(
            assignment,
            None if current is None else current.revision_id,
        )
        return assignment


class ProfileDescriptorBackend(Protocol):
    """A descriptor method: exact profile geometry in, finite named values out."""

    descriptor_name: str
    descriptor_version: str
    implementation_id: str

    def describe(self, profile: Profile2D) -> tuple[DescriptorValue, ...]: ...


class ProfileDescriptorService:
    """Persist backend-produced indexes without implementing a descriptor algorithm."""

    def __init__(
        self,
        repository: ProfileDescriptorRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def register(
        self,
        profile_id: EntityId,
        profile_kind: LibraryOwnerKind,
        *,
        descriptor_name: str,
        descriptor_version: str,
        values: tuple[DescriptorValue, ...],
        provenance: Provenance,
    ) -> ProfileFeatureDescriptor:
        descriptor = ProfileFeatureDescriptor(
            id=self._id_factory(),
            profile_id=profile_id,
            profile_kind=profile_kind,
            profile_revision_id=profile_id,
            descriptor_name=descriptor_name.strip(),
            descriptor_version=descriptor_version.strip(),
            values=tuple(sorted(values, key=lambda item: item.name)),
            provenance=provenance,
        )
        self._repository.save_profile_descriptor(descriptor)
        return descriptor

    def latest(
        self,
        profile_id: EntityId,
        *,
        descriptor_name: str,
        descriptor_version: str,
    ) -> ProfileFeatureDescriptor | None:
        """The newest index one descriptor method has produced for an immutable profile."""

        return max(
            (
                descriptor
                for descriptor in self._repository.list_profile_descriptors(profile_id)
                if descriptor.descriptor_name == descriptor_name
                and descriptor.descriptor_version == descriptor_version
            ),
            key=lambda item: (item.provenance.created_at, str(item.id)),
            default=None,
        )

    def build(
        self,
        profile_id: EntityId,
        geometry: Profile2D,
        profile_kind: LibraryOwnerKind,
        backend: ProfileDescriptorBackend,
    ) -> ProfileFeatureDescriptor:
        """Index one immutable profile revision; the index never replaces its geometry."""

        return self.register(
            profile_id,
            profile_kind,
            descriptor_name=backend.descriptor_name,
            descriptor_version=backend.descriptor_version,
            values=backend.describe(geometry),
            provenance=Provenance(
                method_id=f"descriptor.{backend.descriptor_name}",
                implementation_id=backend.implementation_id,
                implementation_version=backend.descriptor_version,
                parent_ids=(profile_id, geometry.id),
                created_at=self._clock(),
            ),
        )

    def ensure(
        self,
        profile_id: EntityId,
        geometry: Profile2D,
        profile_kind: LibraryOwnerKind,
        backend: ProfileDescriptorBackend,
    ) -> ProfileFeatureDescriptor:
        """Return the profile's current index for a backend, building it only once."""

        existing = self.latest(
            profile_id,
            descriptor_name=backend.descriptor_name,
            descriptor_version=backend.descriptor_version,
        )
        if existing is not None:
            return existing
        return self.build(profile_id, geometry, profile_kind, backend)


class ReferenceCorpusService:
    """Project reference records into deterministic matching candidates."""

    def __init__(self, repository: ReferenceCorpusRepository) -> None:
        self._repository = repository

    def query(
        self,
        query: ReferenceCorpusQuery = ReferenceCorpusQuery(),
    ) -> tuple[ReferenceCandidateProjection, ...]:
        candidates = []
        for record in self._repository.list_reference_profiles():
            if query.source_kinds and record.source_kind not in query.source_kinds:
                continue
            if query.source_namespaces and record.source_namespace not in query.source_namespaces:
                continue
            if query.required_tags and not query.required_tags.issubset(record.tags):
                continue
            if query.text is not None:
                haystack = " ".join(
                    (record.display_name, record.source_citation, *record.tags)
                ).casefold()
                if query.text.casefold() not in haystack:
                    continue
            assignment = self._repository.get_profile_subject_assignment(record.id)
            subject = None
            if assignment is not None and assignment.active:
                subject = self._repository.get_subject(assignment.subject_id)
            if query.subject_ids and (
                subject is None or subject.subject_id not in query.subject_ids
            ):
                continue
            descriptor = self._select_descriptor(record.id, query)
            if query.descriptor_name is not None and descriptor is None:
                continue
            contexts = self._repository.list_context_hypotheses(record.id)
            compatibility = self._compatibility(contexts, query)
            if (
                query.context_mode is ContextConstraintMode.STRICT
                and not compatibility.satisfies_all
            ):
                continue
            candidates.append(
                ReferenceCandidateProjection(
                    record=record,
                    geometry=self._geometry(record),
                    descriptor=descriptor,
                    contexts=contexts,
                    subject=subject,
                    context_compatibility=compatibility,
                )
            )
        return tuple(
            sorted(
                candidates,
                key=lambda item: (item.record.display_name.casefold(), str(item.record.id)),
            )
        )

    def _geometry(self, record):
        if record.reference.profile is not None:
            return record.reference.profile
        assert record.reference.observed_profile_id is not None
        observed = self._repository.get_observed_profile(record.reference.observed_profile_id)
        if observed is None:
            raise ValueError("Reference record links to a missing observed profile")
        return observed.profile

    def _select_descriptor(
        self,
        profile_id: EntityId,
        query: ReferenceCorpusQuery,
    ) -> ProfileFeatureDescriptor | None:
        descriptors = self._repository.list_profile_descriptors(profile_id)
        if query.descriptor_name is not None:
            descriptors = tuple(
                descriptor
                for descriptor in descriptors
                if descriptor.descriptor_name == query.descriptor_name
                and descriptor.descriptor_version == query.descriptor_version
            )
        return max(
            descriptors,
            key=lambda item: (item.provenance.created_at, str(item.id)),
            default=None,
        )

    @classmethod
    def _compatibility(
        cls,
        contexts: tuple[ArchaeologicalContextHypothesis, ...],
        query: ReferenceCorpusQuery,
    ) -> ContextCompatibility:
        active = tuple(
            context for context in contexts if context.status is not ContextStatus.REJECTED
        )
        culture = None
        if query.culture_concept_ids:
            culture = any(
                not query.culture_concept_ids.isdisjoint(context.culture_concept_ids)
                for context in active
            )
        chronology = None
        if query.chronological_overlap is not None:
            requested = query.chronological_overlap
            chronology = any(
                context.chronology is not None
                and context.chronology.end_year >= requested.start_year
                and context.chronology.start_year <= requested.end_year
                for context in active
            )
        geography = None
        if query.geographic_radius is not None:
            geography = any(cls._place_matches(context, query) for context in active)
        has_constraints = any(value is not None for value in (culture, chronology, geography))
        coherent = None
        if has_constraints:
            coherent = any(cls._context_matches(context, query) for context in active)
        return ContextCompatibility(culture, chronology, geography, coherent)

    @classmethod
    def _context_matches(
        cls,
        context: ArchaeologicalContextHypothesis,
        query: ReferenceCorpusQuery,
    ) -> bool:
        if query.culture_concept_ids and query.culture_concept_ids.isdisjoint(
            context.culture_concept_ids
        ):
            return False
        if query.chronological_overlap is not None:
            requested = query.chronological_overlap
            if context.chronology is None or (
                context.chronology.end_year < requested.start_year
                or context.chronology.start_year > requested.end_year
            ):
                return False
        return query.geographic_radius is None or cls._place_matches(context, query)

    @staticmethod
    def _place_matches(
        context: ArchaeologicalContextHypothesis,
        query: ReferenceCorpusQuery,
    ) -> bool:
        requested = query.geographic_radius
        assert requested is not None
        place = context.place
        if (
            place is None
            or place.latitude is None
            or place.longitude is None
            or place.crs != requested.crs
        ):
            return False
        lat_delta = radians(place.latitude - requested.latitude)
        lon_delta = radians(place.longitude - requested.longitude)
        haversine = sin(lat_delta / 2.0) ** 2 + (
            cos(radians(requested.latitude))
            * cos(radians(place.latitude))
            * sin(lon_delta / 2.0) ** 2
        )
        distance = 2.0 * 6371.0088 * asin(sqrt(haversine))
        return distance <= requested.radius_km + (place.spatial_uncertainty_km or 0.0)


@dataclass(frozen=True, slots=True)
class IndexedReference:
    """One reference record of the corpus with its current index, or why it has none."""

    record: ReferenceProfileRecord
    descriptor: ProfileFeatureDescriptor | None
    failure: str | None


class ProfileIndexService:
    """Keep the rebuildable descriptor index of catalogued profiles for one backend.

    A profile id is immutable, so an index built for it never goes stale; the service
    therefore reuses the newest descriptor of its backend and builds one only when it
    is missing. A reference record the backend cannot describe is reported and left
    unindexed: it simply never becomes a candidate.
    """

    def __init__(
        self,
        repository: ReferenceCorpusRepository,
        descriptors: ProfileDescriptorService,
        backend: ProfileDescriptorBackend,
    ) -> None:
        self._repository = repository
        self._descriptors = descriptors
        self._backend = backend

    @property
    def descriptor_name(self) -> str:
        return self._backend.descriptor_name

    @property
    def descriptor_version(self) -> str:
        return self._backend.descriptor_version

    def references(self) -> tuple[ReferenceProfileRecord, ...]:
        """List the reference corpus; nothing is read besides the records themselves."""

        return self._repository.list_reference_profiles()

    def ensure_accepted(self, profile_id: EntityId) -> ProfileFeatureDescriptor:
        """Index one catalogued accepted profile from its stored geometry."""

        if self._repository.get_profile_metadata(profile_id) is None:
            raise ValueError("Target is not a catalogued accepted profile")
        observed = self._repository.get_observed_profile(profile_id)
        if observed is None:
            raise ValueError("Accepted profile geometry is unavailable")
        return self._descriptors.ensure(
            profile_id, observed.profile, LibraryOwnerKind.ACCEPTED_PROFILE, self._backend
        )

    def ensure_references(self) -> tuple[IndexedReference, ...]:
        """Index every reference record the backend can describe; report the others."""

        indexed = []
        for record in self._repository.list_reference_profiles():
            try:
                descriptor = self._descriptors.ensure(
                    record.id,
                    self._geometry(record),
                    LibraryOwnerKind.REFERENCE_PROFILE,
                    self._backend,
                )
            except ValueError as error:
                descriptor = None
                indexed.append(IndexedReference(record, None, str(error)))
                continue
            indexed.append(IndexedReference(record, descriptor, None))
        return tuple(indexed)

    def _geometry(self, record: ReferenceProfileRecord) -> Profile2D:
        if record.reference.profile is not None:
            return record.reference.profile
        assert record.reference.observed_profile_id is not None
        observed = self._repository.get_observed_profile(record.reference.observed_profile_id)
        if observed is None:
            raise ValueError("Reference record links to a missing observed profile")
        return observed.profile
