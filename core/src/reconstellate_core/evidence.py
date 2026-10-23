"""Immutable evidence contracts for raster-derived profile results."""

from __future__ import annotations

from dataclasses import dataclass

from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance
from reconstellate_core.sources import SourceFingerprint

RASTER_PROFILE_EVIDENCE_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class RasterProfileEvidence:
    """Exact immutable raster inputs for a candidate or accepted profile result."""

    id: EntityId
    source_id: EntityId
    source_fingerprint: SourceFingerprint
    page_id: EntityId
    profile_region_id: EntityId
    profile_region_revision_id: EntityId
    axis_id: EntityId
    axis_revision_id: EntityId
    raster_frame_id: EntityId
    profile_frame_id: EntityId
    coordinate_transform_id: EntityId
    provenance: Provenance
    calibration_id: EntityId | None = None
    calibration_revision_id: EntityId | None = None
    scale_region_id: EntityId | None = None
    scale_region_revision_id: EntityId | None = None
    schema_version: int = RASTER_PROFILE_EVIDENCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RASTER_PROFILE_EVIDENCE_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported RasterProfileEvidence schema version: {self.schema_version}"
            )
        if self.profile_region_id == self.profile_region_revision_id:
            raise ValueError("Profile region and revision ids must be distinct")
        if self.axis_id == self.axis_revision_id:
            raise ValueError("Raster profile axis and revision ids must be distinct")
        if self.raster_frame_id == self.profile_frame_id:
            raise ValueError("Raster and profile frame ids must be distinct")
        calibration_context = (
            self.calibration_id,
            self.calibration_revision_id,
            self.scale_region_id,
            self.scale_region_revision_id,
        )
        has_calibration_context = tuple(value is not None for value in calibration_context)
        if any(has_calibration_context) and not all(has_calibration_context):
            raise ValueError("Calibration evidence must include all exact calibration context ids")
        if self.calibration_id == self.calibration_revision_id and self.calibration_id is not None:
            raise ValueError("Calibration and revision ids must be distinct")
        if (
            self.scale_region_id == self.scale_region_revision_id
            and self.scale_region_id is not None
        ):
            raise ValueError("Scale region and revision ids must be distinct")

    @property
    def is_pixel_only(self) -> bool:
        return self.calibration_id is None
