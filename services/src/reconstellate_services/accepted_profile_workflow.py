"""Recoverable composition of profile acceptance and local-library registration."""

from __future__ import annotations

from dataclasses import dataclass

from reconstellate_core.digitisation import RasterProfileCandidate
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import LibraryProfileMetadata

from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.profile_editing import EditedProfileResult
from reconstellate_services.profile_review import ProfileReviewResult, ProfileReviewService
from reconstellate_services.repositories import ProfileReviewRepository


@dataclass(frozen=True, slots=True)
class AcceptedProfileWorkflowResult:
    review: ProfileReviewResult
    metadata: LibraryProfileMetadata
    metadata_created: bool


class AcceptedProfileWorkflowService:
    """Accept once, then idempotently ensure the accepted profile is catalogued."""

    def __init__(
        self,
        review_repository: ProfileReviewRepository,
        library_service: AcceptedProfileLibraryService,
        *,
        review_service: ProfileReviewService | None = None,
    ) -> None:
        self._review_repository = review_repository
        self._library = library_service
        self._review = review_service or ProfileReviewService()

    def accept_and_register(
        self,
        candidate: RasterProfileCandidate,
        source_id: EntityId,
        display_name: str,
        *,
        edited: EditedProfileResult | None = None,
        tags: tuple[str, ...] = (),
        notes: str | None = None,
        review_note: str | None = None,
    ) -> AcceptedProfileWorkflowResult:
        review = self._review.accept(
            candidate,
            self._review_repository,
            edited=edited,
            note=review_note,
        )
        if review.observed is None:
            raise ValueError("Accepted review did not return its observed profile")
        existing = self._library.get(review.observed.id)
        if existing is not None:
            return AcceptedProfileWorkflowResult(review, existing.metadata, False)
        metadata = self._library.register_accepted(
            review.observed,
            review.decision,
            source_id,
            display_name,
            tags=tags,
            notes=notes,
        )
        return AcceptedProfileWorkflowResult(review, metadata, True)
