"""Cross-entity profile eligibility rules without repository or UI dependencies."""

from __future__ import annotations

from enum import StrEnum

from reconstellate_core.evidence import RasterProfileEvidence
from reconstellate_core.frames import CoordinateFrame2D
from reconstellate_core.geometry2d import ProfileContour2D, ProfileExtent
from reconstellate_core.profile_lifecycle import EvidenceKind, ObservedProfileV2
from reconstellate_core.units import LengthUnit


class ProfileMetricStatus(StrEnum):
    METRIC = "metric"
    UNCALIBRATED = "uncalibrated"


class ProfileUsage(StrEnum):
    METRIC_MATCHING = "metric_matching"
    REFERENCE_CORPUS = "reference_corpus"
    RECONSTRUCTION = "reconstruction"
    PLACEMENT_3D = "placement_3d"


def profile_metric_status(
    observed: ObservedProfileV2,
    evidence: RasterProfileEvidence,
    profile_frame: CoordinateFrame2D,
) -> ProfileMetricStatus:
    """Validate one raster-derived profile/frame/evidence tuple and classify it."""
    if observed.evidence.kind is not EvidenceKind.RASTER_PROFILE:
        raise ValueError("Raster metric policy requires raster profile evidence")
    if observed.evidence.evidence_id != evidence.id:
        raise ValueError("Observed profile does not reference the supplied evidence")
    if observed.profile.coordinate_frame_id != evidence.profile_frame_id:
        raise ValueError("Observed profile and evidence profile frames differ")
    if profile_frame.id != evidence.profile_frame_id:
        raise ValueError("Supplied profile frame does not match evidence")
    if observed.profile.unit != profile_frame.unit:
        raise ValueError("Observed profile unit must match its coordinate frame")
    if evidence.is_pixel_only:
        if observed.profile.unit is not LengthUnit.PIXEL:
            raise ValueError("Pixel-only evidence requires pixel profile units")
        return ProfileMetricStatus.UNCALIBRATED
    if observed.profile.unit in {LengthUnit.PIXEL, LengthUnit.UNITLESS}:
        raise ValueError("Calibrated evidence requires physical profile units")
    return ProfileMetricStatus.METRIC


def require_profile_usage(
    observed: ObservedProfileV2,
    evidence: RasterProfileEvidence,
    profile_frame: CoordinateFrame2D,
    usage: ProfileUsage,
) -> None:
    status = profile_metric_status(observed, evidence, profile_frame)
    if status is ProfileMetricStatus.UNCALIBRATED:
        raise ValueError(f"Uncalibrated profile is not eligible for {usage.value}")


def validate_recalibrated_derivative(
    source: ObservedProfileV2,
    source_evidence: RasterProfileEvidence,
    source_frame: CoordinateFrame2D,
    result: ObservedProfileV2,
    result_evidence: RasterProfileEvidence,
    result_frame: CoordinateFrame2D,
) -> None:
    """Require recalibration to create a new metric result without rewriting source data."""
    if profile_metric_status(source, source_evidence, source_frame) is not (
        ProfileMetricStatus.UNCALIBRATED
    ):
        raise ValueError("Recalibration source must be an uncalibrated raster profile")
    if (
        profile_metric_status(result, result_evidence, result_frame)
        is not ProfileMetricStatus.METRIC
    ):
        raise ValueError("Recalibration result must be metric")
    if source.id == result.id or source.profile.id == result.profile.id:
        raise ValueError("Recalibration must create new entity and geometry ids")
    if source_evidence.id == result_evidence.id:
        raise ValueError("Recalibration must create new evidence")
    if (
        source_evidence.source_id != result_evidence.source_id
        or not source_evidence.source_fingerprint.matches_content(
            result_evidence.source_fingerprint
        )
        or source_evidence.page_id != result_evidence.page_id
        or source_evidence.profile_region_revision_id != result_evidence.profile_region_revision_id
        or source_evidence.axis_revision_id != result_evidence.axis_revision_id
    ):
        raise ValueError("Recalibration must preserve the observed raster inputs")
    if source.id not in result.provenance.parent_ids:
        raise ValueError("Recalibrated result provenance must include the source profile")


def require_reconstruction_classification(contour: ProfileContour2D) -> None:
    if contour.extent is ProfileExtent.UNSPECIFIED_LEGACY:
        raise ValueError("Legacy profile extent requires classification before reconstruction")
