"""Evidence-aware validation for raster-derived profile contour topology."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from reconstellate_core.geometry2d import CurveLoop2D, ProfileContour2D, ProfileExtent
from reconstellate_core.identifiers import EntityId
from reconstellate_core.raster import ProfileSectionSide

PROFILE_CONTOUR_EVIDENCE_SCHEMA_VERSION = 1


class ContourSegmentOrigin(StrEnum):
    OBSERVED_MATERIAL = "observed_material"
    OBSERVED_CONNECTOR = "observed_connector"
    INFERRED = "inferred"
    SYNTHETIC_AXIS_CLOSURE = "synthetic_axis_closure"


@dataclass(frozen=True, slots=True)
class ContourSegmentEvidence:
    segment_index: int
    origin: ContourSegmentOrigin
    source_boundary_revision_id: EntityId | None = None

    def __post_init__(self) -> None:
        if self.segment_index < 0:
            raise ValueError("Contour segment index must be non-negative")
        if (
            self.origin is ContourSegmentOrigin.OBSERVED_MATERIAL
            and self.source_boundary_revision_id is None
        ):
            raise ValueError("Observed material segment requires a boundary revision")
        if (
            self.origin is not ContourSegmentOrigin.OBSERVED_MATERIAL
            and self.source_boundary_revision_id is not None
        ):
            raise ValueError("Only observed material segments reference boundary revisions")


@dataclass(frozen=True, slots=True)
class ProfileContourEvidence:
    id: EntityId
    contour_id: EntityId
    observed_side: ProfileSectionSide
    geometry_side: ProfileSectionSide
    segments: tuple[ContourSegmentEvidence, ...]
    mirrored_from_observed_side: bool = False
    schema_version: int = PROFILE_CONTOUR_EVIDENCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROFILE_CONTOUR_EVIDENCE_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported ProfileContourEvidence schema version: {self.schema_version}"
            )
        indexes = tuple(item.segment_index for item in self.segments)
        if indexes != tuple(range(len(self.segments))):
            raise ValueError("Contour segment evidence indexes must be contiguous and ordered")
        if self.mirrored_from_observed_side or self.geometry_side is not self.observed_side:
            raise ValueError("Observed profile candidate must not implicitly mirror section side")


def validate_contour_evidence(
    contour: ProfileContour2D,
    evidence: ProfileContourEvidence,
) -> None:
    segment_count = len(contour.geometry.points)
    if not isinstance(contour.geometry, CurveLoop2D):
        segment_count -= 1
    if len(evidence.segments) != segment_count:
        raise ValueError("Contour evidence must describe every geometry segment exactly once")
    if contour.extent is ProfileExtent.COMPLETE_MATERIAL_SECTION and any(
        item.origin is ContourSegmentOrigin.SYNTHETIC_AXIS_CLOSURE for item in evidence.segments
    ):
        raise ValueError("Complete material section must not contain a synthetic axis closure")
