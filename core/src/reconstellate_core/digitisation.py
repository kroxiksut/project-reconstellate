"""Immutable raster digitisation run and candidate contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance

RASTER_DIGITISATION_RUN_SCHEMA_VERSION = 1
RASTER_PROFILE_CANDIDATE_SCHEMA_VERSION = 1
CANDIDATE_SCORE_SCHEMA_VERSION = 1


class RasterDigitisationOutcome(StrEnum):
    COMPLETED = "completed"
    NO_CANDIDATES = "no_candidates"


@dataclass(frozen=True, slots=True)
class CandidateScore:
    metric_id: str
    metric_version: str
    value: float
    higher_is_better: bool
    schema_version: int = CANDIDATE_SCORE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != CANDIDATE_SCORE_SCHEMA_VERSION:
            raise ValueError(f"Unsupported CandidateScore schema version: {self.schema_version}")
        if not self.metric_id or self.metric_id.isspace():
            raise ValueError("CandidateScore metric_id must not be empty")
        if not self.metric_version or self.metric_version.isspace():
            raise ValueError("CandidateScore metric_version must not be empty")
        if not isfinite(self.value):
            raise ValueError("CandidateScore value must be finite")


@dataclass(frozen=True, slots=True)
class RasterDigitisationRun:
    id: EntityId
    evidence_id: EntityId
    provenance: Provenance
    started_at: datetime
    completed_at: datetime
    outcome: RasterDigitisationOutcome
    candidate_ids: tuple[EntityId, ...] = ()
    schema_version: int = RASTER_DIGITISATION_RUN_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RASTER_DIGITISATION_RUN_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported RasterDigitisationRun schema version: {self.schema_version}"
            )
        if self.provenance.implementation_version is None:
            raise ValueError("Raster digitisation run requires an implementation version")
        if self.evidence_id not in self.provenance.parent_ids:
            raise ValueError("Raster digitisation run provenance must include its evidence")
        parameter_names = tuple(parameter.name for parameter in self.provenance.parameters)
        if parameter_names != tuple(sorted(parameter_names)):
            raise ValueError("Raster digitisation run parameters must use canonical name order")
        if any(
            timestamp.tzinfo is None or timestamp.utcoffset() is None
            for timestamp in self.timestamps
        ):
            raise ValueError("Raster digitisation run timestamps must be timezone-aware")
        if self.completed_at < self.started_at:
            raise ValueError("Raster digitisation run completion must not precede start")
        if len(self.candidate_ids) != len(set(self.candidate_ids)):
            raise ValueError("Raster digitisation run candidate ids must be unique")
        if self.outcome is RasterDigitisationOutcome.COMPLETED and not self.candidate_ids:
            raise ValueError("Completed raster digitisation run requires candidates")
        if self.outcome is RasterDigitisationOutcome.NO_CANDIDATES and self.candidate_ids:
            raise ValueError("No-candidate raster digitisation run must not contain candidates")

    @property
    def timestamps(self) -> tuple[datetime, datetime]:
        return (self.started_at, self.completed_at)


@dataclass(frozen=True, slots=True)
class RasterProfileCandidate:
    id: EntityId
    run_id: EntityId
    evidence_id: EntityId
    profile: Profile2D
    rank: int
    provenance: Provenance
    raw_score: CandidateScore | None = None
    schema_version: int = RASTER_PROFILE_CANDIDATE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RASTER_PROFILE_CANDIDATE_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported RasterProfileCandidate schema version: {self.schema_version}"
            )
        if self.id == self.profile.id:
            raise ValueError("Raster profile candidate and Profile2D ids must be distinct")
        if self.rank < 1:
            raise ValueError("Raster profile candidate rank must be positive")
        if self.provenance.implementation_version is None:
            raise ValueError("Raster profile candidate requires an implementation version")
        if self.run_id not in self.provenance.parent_ids:
            raise ValueError("Raster profile candidate provenance must include its run")
        if self.evidence_id not in self.provenance.parent_ids:
            raise ValueError("Raster profile candidate provenance must include its evidence")
        parameter_names = tuple(parameter.name for parameter in self.provenance.parameters)
        if parameter_names != tuple(sorted(parameter_names)):
            raise ValueError("Raster profile candidate parameters must use canonical name order")


def validate_candidate_set(
    run: RasterDigitisationRun,
    candidates: tuple[RasterProfileCandidate, ...],
) -> None:
    """Validate one complete, explicitly ordered candidate set without repository I/O."""

    candidate_ids = tuple(candidate.id for candidate in candidates)
    if candidate_ids != run.candidate_ids:
        raise ValueError("Candidate order and ids must exactly match the digitisation run")
    if any(candidate.run_id != run.id for candidate in candidates):
        raise ValueError("Every candidate must reference its digitisation run")
    if any(candidate.evidence_id != run.evidence_id for candidate in candidates):
        raise ValueError("Every candidate must reference the run evidence")
    ranks = tuple(candidate.rank for candidate in candidates)
    expected_ranks = tuple(range(1, len(candidates) + 1))
    if ranks != expected_ranks:
        raise ValueError("Candidate ranks must be unique, contiguous, and follow run order")
    run_parameters = {parameter.name for parameter in run.provenance.parameters}
    if any(
        run_parameters & {parameter.name for parameter in candidate.provenance.parameters}
        for candidate in candidates
    ):
        raise ValueError("Candidate-specific parameters must not duplicate shared run parameters")
