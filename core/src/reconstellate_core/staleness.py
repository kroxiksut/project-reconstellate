"""Typed, non-mutating stale evaluation for raster evidence inputs."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from reconstellate_core.identifiers import EntityId
from reconstellate_core.sources import SourceFingerprint


class RasterEvidenceStaleReason(StrEnum):
    SOURCE_IDENTITY_CHANGED = "source_identity_changed"
    PAGE_IDENTITY_CHANGED = "page_identity_changed"
    PROFILE_REGION_REVISION_CHANGED = "profile_region_revision_changed"
    CALIBRATION_REVISION_CHANGED = "calibration_revision_changed"
    AXIS_REVISION_CHANGED = "axis_revision_changed"
    RESULT_CONTRACT_INCOMPATIBLE = "result_contract_incompatible"


@dataclass(frozen=True, slots=True)
class RasterEvidenceState:
    source_fingerprint: SourceFingerprint
    page_id: EntityId
    profile_region_revision_id: EntityId
    calibration_revision_id: EntityId | None
    axis_revision_id: EntityId
    result_contract_version: str

    def __post_init__(self) -> None:
        if not self.result_contract_version or self.result_contract_version.isspace():
            raise ValueError("Result contract version must not be empty")


def evaluate_raster_evidence_staleness(
    recorded: RasterEvidenceState,
    current: RasterEvidenceState,
) -> frozenset[RasterEvidenceStaleReason]:
    comparisons = (
        (
            not recorded.source_fingerprint.matches_content(current.source_fingerprint),
            RasterEvidenceStaleReason.SOURCE_IDENTITY_CHANGED,
        ),
        (recorded.page_id != current.page_id, RasterEvidenceStaleReason.PAGE_IDENTITY_CHANGED),
        (
            recorded.profile_region_revision_id != current.profile_region_revision_id,
            RasterEvidenceStaleReason.PROFILE_REGION_REVISION_CHANGED,
        ),
        (
            recorded.calibration_revision_id != current.calibration_revision_id,
            RasterEvidenceStaleReason.CALIBRATION_REVISION_CHANGED,
        ),
        (
            recorded.axis_revision_id != current.axis_revision_id,
            RasterEvidenceStaleReason.AXIS_REVISION_CHANGED,
        ),
        (
            recorded.result_contract_version != current.result_contract_version,
            RasterEvidenceStaleReason.RESULT_CONTRACT_INCOMPATIBLE,
        ),
    )
    return frozenset(reason for changed, reason in comparisons if changed)
