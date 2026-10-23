"""Researcher review and immutable single-profile match hypotheses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import (
    FitScoreComponent,
    ProfileHeightDirection,
    ProfileInterval,
    RigidTransform2D,
    SurfaceFitMetrics,
)
from reconstellate_core.provenance import Provenance, Uncertainty

PROFILE_MATCH_REVIEW_SCHEMA_VERSION = 1


class PairReviewStatus(StrEnum):
    SHORTLISTED = "shortlisted"
    ACCEPTED_FOR_HYPOTHESIS = "accepted_for_hypothesis"
    REJECTED = "rejected"
    DEFERRED = "deferred"


@dataclass(frozen=True, slots=True)
class ProfilePairReview:
    id: EntityId
    revision_id: EntityId
    revision: int
    fit_alternative_id: EntityId
    status: PairReviewStatus
    actor_id: str
    created_at: datetime
    researcher_confidence: float | None = None
    decision_note: str | None = None
    supersedes_revision_id: EntityId | None = None
    schema_version: int = PROFILE_MATCH_REVIEW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfilePairReview")
        if self.revision < 1 or (self.revision == 1) != (self.supersedes_revision_id is None):
            raise ValueError("Profile pair review revision chain is inconsistent")
        _validate_text(self.actor_id, "Profile pair review actor")
        _validate_time(self.created_at, "Profile pair review")
        _validate_confidence(self.researcher_confidence)
        _validate_optional_text(self.decision_note, "Profile pair review note")


@dataclass(frozen=True, slots=True)
class ProfileMatchHypothesis:
    id: EntityId
    fit_alternative_id: EntityId
    review_revision_id: EntityId
    retrieval_candidate_id: EntityId
    search_context_id: EntityId
    target_profile_id: EntityId
    target_profile_revision_id: EntityId
    reference_profile_id: EntityId
    reference_profile_revision_id: EntityId
    target_interval: ProfileInterval
    reference_interval: ProfileInterval
    transform: RigidTransform2D
    height_direction: ProfileHeightDirection
    reference_height_offset: float
    metrics: tuple[SurfaceFitMetrics, ...]
    score_components: tuple[FitScoreComponent, ...]
    algorithmic_score: float
    algorithmic_uncertainty: Uncertainty
    provenance: Provenance
    idempotency_key: str
    actor_id: str
    created_at: datetime
    researcher_confidence: float | None = None
    decision_note: str | None = None
    schema_version: int = PROFILE_MATCH_REVIEW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _validate_schema(self.schema_version, "ProfileMatchHypothesis")
        if self.target_profile_id != self.target_profile_revision_id:
            raise ValueError("Match hypothesis requires an immutable target revision")
        if self.reference_profile_id != self.reference_profile_revision_id:
            raise ValueError("Match hypothesis requires an immutable reference revision")
        if not 0.0 <= self.algorithmic_score <= 1.0:
            raise ValueError("Algorithmic match score must be between 0 and 1")
        if not self.metrics:
            raise ValueError("Match hypothesis requires fit metrics")
        component_names = tuple(component.name for component in self.score_components)
        if component_names != tuple(sorted(component_names)) or len(component_names) != len(
            set(component_names)
        ):
            raise ValueError("Match score components must be unique and deterministic")
        _validate_text(self.idempotency_key, "Match hypothesis idempotency key")
        _validate_text(self.actor_id, "Match hypothesis actor")
        _validate_time(self.created_at, "Profile match hypothesis")
        _validate_confidence(self.researcher_confidence)
        _validate_optional_text(self.decision_note, "Match hypothesis decision note")
        required_parents = {
            self.fit_alternative_id,
            self.review_revision_id,
            self.target_profile_revision_id,
            self.reference_profile_revision_id,
            self.retrieval_candidate_id,
            self.search_context_id,
        }
        if not required_parents.issubset(self.provenance.parent_ids):
            raise ValueError("Match hypothesis provenance is missing frozen parent identities")


def _validate_schema(version: int, label: str) -> None:
    if version != PROFILE_MATCH_REVIEW_SCHEMA_VERSION:
        raise ValueError(f"Unsupported {label} schema version: {version}")


def _validate_text(value: str, label: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be non-empty and trimmed")


def _validate_optional_text(value: str | None, label: str) -> None:
    if value is not None:
        _validate_text(value, label)


def _validate_confidence(value: float | None) -> None:
    if value is not None and not 0.0 <= value <= 1.0:
        raise ValueError("Researcher confidence must be between 0 and 1")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
