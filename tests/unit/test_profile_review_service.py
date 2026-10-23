from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from reconstellate_core.digitisation import RasterProfileCandidate
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_lifecycle import ManualEditHistory, ObservedProfileV2
from reconstellate_core.review import ProfileReviewDecision, ProfileReviewOutcome
from reconstellate_core.serialization import raster_profile_candidate_from_dict
from reconstellate_services.profile_editing import ProfileEditingService
from reconstellate_services.profile_review import ProfileReviewService

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


class ReviewRepository:
    def __init__(self) -> None:
        self.decisions: list[ProfileReviewDecision] = []
        self.observed: dict[EntityId, ObservedProfileV2] = {}
        self.histories: list[ManualEditHistory] = []

    def list_review_decisions(self, candidate_id: EntityId) -> tuple[ProfileReviewDecision, ...]:
        return tuple(item for item in self.decisions if item.candidate_id == candidate_id)

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None:
        return self.observed.get(profile_id)

    def save_review_result(
        self,
        decision: ProfileReviewDecision,
        observed: ObservedProfileV2 | None = None,
        history: ManualEditHistory | None = None,
    ) -> None:
        self.decisions.append(decision)
        if observed is not None:
            self.observed[observed.id] = observed
        if history is not None:
            self.histories.append(history)


def candidate() -> RasterProfileCandidate:
    payload = json.loads(
        (FIXTURES / "raster_profile_candidate_v1.json").read_text(encoding="utf-8")
    )
    return raster_profile_candidate_from_dict(payload)


def service() -> ProfileReviewService:
    ids = iter(EntityId(f"generated-{index}") for index in range(1, 20))
    return ProfileReviewService(
        clock=lambda: datetime(2026, 10, 3, 12, 0, tzinfo=UTC),
        id_factory=lambda: next(ids),
    )


def test_clean_accept_creates_new_profile_without_mutating_candidate() -> None:
    source = candidate()
    repository = ReviewRepository()

    result = service().accept(source, repository)

    assert result.persisted is True
    assert result.observed is not None
    assert result.observed.profile.id != source.profile.id
    assert result.observed.profile.geometry == source.profile.geometry
    assert result.observed.provenance.parent_ids == (source.id, result.decision.id)
    assert result.observed.provenance.manual_history_id is None
    assert source.profile.id == EntityId("candidate-profile-v2-01")


def test_edited_accept_requires_replayable_candidate_history() -> None:
    source = candidate()
    repository = ReviewRepository()
    edit_session = ProfileEditingService().begin(source.profile, source.id)
    replacement = replace(source.profile.geometry.points[1], x=14.0)
    edit_session.replace_point(1, replacement)
    edited = edit_session.commit()

    result = service().accept(source, repository, edited=edited, note="Checked trace")

    assert result.observed is not None
    assert result.observed.profile == edited.profile
    assert result.observed.provenance.manual_history_id == edited.history.id
    assert repository.histories == [edited.history]

    invalid = replace(edited, history=replace(edited.history, parent_entity_id=EntityId("other")))
    with pytest.raises(ValueError, match="reviewed candidate"):
        service().accept(source, ReviewRepository(), edited=invalid)


def test_review_outcomes_are_idempotent_and_reversible() -> None:
    source = candidate()
    repository = ReviewRepository()
    workflow = service()

    rejected = workflow.reject(source, repository, note="Contour is ambiguous")
    duplicate = workflow.reject(source, repository)
    accepted = workflow.accept(source, repository)

    assert rejected.persisted is True
    assert duplicate.persisted is False
    assert duplicate.decision == rejected.decision
    assert accepted.decision.sequence == 2
    assert accepted.decision.supersedes_decision_id == rejected.decision.id
    assert [item.outcome for item in repository.decisions] == [
        ProfileReviewOutcome.REJECTED,
        ProfileReviewOutcome.ACCEPTED,
    ]


def test_idempotent_accept_returns_persisted_observed_profile() -> None:
    source = candidate()
    repository = ReviewRepository()
    workflow = service()

    first = workflow.accept(source, repository)
    repeated = workflow.accept(source, repository)

    assert first.persisted is True
    assert repeated.persisted is False
    assert repeated.decision == first.decision
    assert repeated.observed == first.observed
    assert len(repository.decisions) == 1
