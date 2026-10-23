"""Append-only profile candidate review contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance

PROFILE_REVIEW_DECISION_SCHEMA_VERSION = 1


class ProfileReviewOutcome(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class ProfileReviewDecision:
    id: EntityId
    candidate_id: EntityId
    outcome: ProfileReviewOutcome
    decided_at: datetime
    provenance: Provenance
    sequence: int
    resulting_profile_id: EntityId | None = None
    note: str | None = None
    supersedes_decision_id: EntityId | None = None
    schema_version: int = PROFILE_REVIEW_DECISION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_REVIEW_DECISION_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported ProfileReviewDecision schema version: {self.schema_version}"
            )
        if self.sequence < 1:
            raise ValueError("Profile review decision sequence must be positive")
        if self.decided_at.tzinfo is None or self.decided_at.utcoffset() is None:
            raise ValueError("Profile review decision timestamp must be timezone-aware")
        if self.sequence == 1 and self.supersedes_decision_id is not None:
            raise ValueError("Initial profile review decision must not supersede another decision")
        if self.sequence > 1 and self.supersedes_decision_id is None:
            raise ValueError("Later profile review decisions must identify their predecessor")
        if self.supersedes_decision_id == self.id:
            raise ValueError("Profile review decision must not supersede itself")
        if self.outcome is ProfileReviewOutcome.ACCEPTED and self.resulting_profile_id is None:
            raise ValueError("Accepted profile review decision requires a resulting profile")
        if self.outcome is ProfileReviewOutcome.REJECTED and self.resulting_profile_id is not None:
            raise ValueError("Rejected profile review decision must not have a resulting profile")
        if self.note is not None and (not self.note.strip() or self.note != self.note.strip()):
            raise ValueError("Profile review decision note must be non-empty and trimmed")
