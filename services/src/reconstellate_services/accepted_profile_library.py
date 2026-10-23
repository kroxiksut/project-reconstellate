"""Application service for the local accepted-profile catalogue."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from math import asin, cos, radians, sin, sqrt

from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    ContextStatus,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import (
    LibraryProfileKind,
    LibraryProfileMetadata,
    ProfileCollectionMembershipRevision,
    ProfileCollectionRevision,
    ProfileLibraryQuery,
)
from reconstellate_core.profile_lifecycle import ObservedProfileV2
from reconstellate_core.review import ProfileReviewDecision, ProfileReviewOutcome

from reconstellate_services.repositories import ProfileLibraryRepository


@dataclass(frozen=True, slots=True)
class ProfileLibraryItem:
    metadata: LibraryProfileMetadata
    observed: ObservedProfileV2
    collection_ids: tuple[EntityId, ...]
    contexts: tuple[ArchaeologicalContextHypothesis, ...] = ()


class AcceptedProfileLibraryService:
    """Manage metadata and collections without copying accepted geometry."""

    def __init__(
        self,
        repository: ProfileLibraryRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def register_accepted(
        self,
        observed: ObservedProfileV2,
        decision: ProfileReviewDecision,
        source_id: EntityId,
        display_name: str,
        *,
        tags: tuple[str, ...] = (),
        notes: str | None = None,
    ) -> LibraryProfileMetadata:
        if self._repository.get_profile_metadata(observed.id) is not None:
            raise ValueError("Accepted profile is already registered in the local library")
        self._validate_acceptance_link(observed, decision)
        metadata = LibraryProfileMetadata(
            profile_id=observed.id,
            revision_id=self._id_factory(),
            revision=1,
            kind=LibraryProfileKind.ACCEPTED_OBSERVED,
            display_name=display_name.strip(),
            evidence_id=observed.evidence.evidence_id,
            source_id=source_id,
            review_decision_id=decision.id,
            unit=observed.profile.unit,
            coordinate_frame_id=observed.profile.coordinate_frame_id,
            tags=self._normalise_tags(tags),
            notes=None if notes is None else notes.strip(),
            created_at=self._clock(),
        )
        self._repository.append_profile_metadata(metadata, None)
        return metadata

    def revise_metadata(
        self,
        profile_id: EntityId,
        *,
        display_name: str,
        tags: tuple[str, ...],
        notes: str | None,
    ) -> LibraryProfileMetadata:
        current = self._require_metadata(profile_id)
        revised = replace(
            current,
            revision_id=self._id_factory(),
            revision=current.revision + 1,
            supersedes_revision_id=current.revision_id,
            display_name=display_name.strip(),
            tags=self._normalise_tags(tags),
            notes=None if notes is None else notes.strip(),
            created_at=self._clock(),
        )
        self._repository.append_profile_metadata(revised, current.revision_id)
        return revised

    def create_collection(
        self,
        name: str,
        description: str | None = None,
    ) -> ProfileCollectionRevision:
        collection = ProfileCollectionRevision(
            collection_id=self._id_factory(),
            revision_id=self._id_factory(),
            revision=1,
            name=name.strip(),
            description=None if description is None else description.strip(),
            created_at=self._clock(),
        )
        self._repository.append_collection_revision(collection, None)
        return collection

    def revise_collection(
        self,
        collection_id: EntityId,
        *,
        name: str,
        description: str | None,
    ) -> ProfileCollectionRevision:
        current = self._repository.get_collection(collection_id)
        if current is None:
            raise ValueError("Profile collection does not exist")
        revised = replace(
            current,
            revision_id=self._id_factory(),
            revision=current.revision + 1,
            supersedes_revision_id=current.revision_id,
            name=name.strip(),
            description=None if description is None else description.strip(),
            created_at=self._clock(),
        )
        self._repository.append_collection_revision(revised, current.revision_id)
        return revised

    def set_membership(
        self,
        collection_id: EntityId,
        profile_id: EntityId,
        *,
        active: bool,
    ) -> ProfileCollectionMembershipRevision:
        if self._repository.get_collection(collection_id) is None:
            raise ValueError("Profile collection does not exist")
        self._require_metadata(profile_id)
        current = self._repository.get_membership(collection_id, profile_id)
        if current is not None and current.active is active:
            return current
        membership = ProfileCollectionMembershipRevision(
            membership_id=self._id_factory() if current is None else current.membership_id,
            revision_id=self._id_factory(),
            revision=1 if current is None else current.revision + 1,
            collection_id=collection_id,
            profile_id=profile_id,
            active=active,
            created_at=self._clock(),
            supersedes_revision_id=None if current is None else current.revision_id,
        )
        self._repository.append_membership_revision(
            membership,
            None if current is None else current.revision_id,
        )
        return membership

    def get(self, profile_id: EntityId) -> ProfileLibraryItem | None:
        metadata = self._repository.get_profile_metadata(profile_id)
        if metadata is None:
            return None
        return self._item(metadata)

    def query(
        self, query: ProfileLibraryQuery = ProfileLibraryQuery()
    ) -> tuple[ProfileLibraryItem, ...]:
        items = tuple(self._item(metadata) for metadata in self._repository.list_profile_metadata())
        filtered = tuple(item for item in items if self._matches(item, query))
        return tuple(
            sorted(
                filtered,
                key=lambda item: (
                    item.metadata.display_name.casefold(),
                    str(item.metadata.profile_id),
                ),
            )
        )

    def list_collections(self) -> tuple[ProfileCollectionRevision, ...]:
        return self._repository.list_collections()

    def _item(self, metadata: LibraryProfileMetadata) -> ProfileLibraryItem:
        observed = self._repository.get_observed_profile(metadata.profile_id)
        if observed is None:
            raise ValueError("Library metadata references a missing accepted profile")
        memberships = tuple(
            membership.collection_id
            for membership in self._repository.list_memberships()
            if membership.profile_id == metadata.profile_id and membership.active
        )
        contexts = self._repository.list_context_hypotheses(metadata.profile_id)
        return ProfileLibraryItem(
            metadata,
            observed,
            tuple(sorted(memberships, key=str)),
            contexts,
        )

    @staticmethod
    def _matches(item: ProfileLibraryItem, query: ProfileLibraryQuery) -> bool:
        metadata = item.metadata
        if query.collection_ids and query.collection_ids.isdisjoint(item.collection_ids):
            return False
        if query.source_ids and metadata.source_id not in query.source_ids:
            return False
        if query.units and metadata.unit not in query.units:
            return False
        if query.required_tags and not query.required_tags.issubset(metadata.tags):
            return False
        if query.text is not None:
            haystack = " ".join(
                (metadata.display_name, metadata.notes or "", *metadata.tags)
            ).casefold()
            if query.text.casefold() not in haystack:
                return False
        if (
            query.culture_concept_ids
            or query.chronological_overlap is not None
            or query.geographic_radius is not None
        ):
            active_contexts = tuple(
                context for context in item.contexts if context.status is not ContextStatus.REJECTED
            )
            if not any(
                AcceptedProfileLibraryService._matches_context(context, query)
                for context in active_contexts
            ):
                return False
        return True

    @staticmethod
    def _matches_context(
        context: ArchaeologicalContextHypothesis,
        query: ProfileLibraryQuery,
    ) -> bool:
        if query.culture_concept_ids and query.culture_concept_ids.isdisjoint(
            context.culture_concept_ids
        ):
            return False
        requested_time = query.chronological_overlap
        if requested_time is not None:
            actual_time = context.chronology
            if actual_time is None or (
                actual_time.end_year < requested_time.start_year
                or actual_time.start_year > requested_time.end_year
            ):
                return False
        requested_place = query.geographic_radius
        if requested_place is not None:
            actual_place = context.place
            if (
                actual_place is None
                or actual_place.latitude is None
                or actual_place.longitude is None
                or actual_place.crs != requested_place.crs
            ):
                return False
            distance = AcceptedProfileLibraryService._distance_km(
                requested_place.latitude,
                requested_place.longitude,
                actual_place.latitude,
                actual_place.longitude,
            )
            uncertainty = actual_place.spatial_uncertainty_km or 0.0
            if distance > requested_place.radius_km + uncertainty:
                return False
        return True

    @staticmethod
    def _distance_km(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
        latitude_delta = radians(lat_b - lat_a)
        longitude_delta = radians(lon_b - lon_a)
        haversine = sin(latitude_delta / 2.0) ** 2 + (
            cos(radians(lat_a)) * cos(radians(lat_b)) * sin(longitude_delta / 2.0) ** 2
        )
        return 2.0 * 6371.0088 * asin(sqrt(haversine))

    def _require_metadata(self, profile_id: EntityId) -> LibraryProfileMetadata:
        metadata = self._repository.get_profile_metadata(profile_id)
        if metadata is None:
            raise ValueError("Accepted profile is not registered in the local library")
        return metadata

    @staticmethod
    def _validate_acceptance_link(
        observed: ObservedProfileV2,
        decision: ProfileReviewDecision,
    ) -> None:
        if decision.outcome is not ProfileReviewOutcome.ACCEPTED:
            raise ValueError("Only an accepted review decision can register a profile")
        if decision.resulting_profile_id != observed.id:
            raise ValueError("Review decision does not produce the accepted profile")

    @staticmethod
    def _normalise_tags(tags: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(sorted({tag.strip().casefold() for tag in tags if tag.strip()}))
