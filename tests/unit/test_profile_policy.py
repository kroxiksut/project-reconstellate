from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from reconstellate_core.digitisation import validate_candidate_set
from reconstellate_core.frames import (
    AxisOrientation2D,
    CoordinateFrame2D,
    CoordinateHandedness2D,
)
from reconstellate_core.geometry2d import ProfileContour2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_lifecycle import EvidenceRef
from reconstellate_core.profile_policy import (
    ProfileMetricStatus,
    ProfileUsage,
    profile_metric_status,
    require_profile_usage,
    require_reconstruction_classification,
    validate_recalibrated_derivative,
)
from reconstellate_core.provenance import Parameter
from reconstellate_core.serialization import (
    coordinate_frame2d_from_dict,
    observed_profile_v2_from_dict,
    profile_contour2d_from_dict,
    raster_digitisation_run_from_dict,
    raster_profile_candidate_from_dict,
    raster_profile_evidence_from_dict,
)
from reconstellate_core.units import LengthUnit

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_pixel_only_tuple():
    evidence = raster_profile_evidence_from_dict(load("raster_profile_evidence_v1.json"))
    evidence = replace(
        evidence,
        id=EntityId("pixel-evidence"),
        profile_frame_id=EntityId("pixel-profile-frame"),
        coordinate_transform_id=EntityId("pixel-transform"),
        calibration_id=None,
        calibration_revision_id=None,
        scale_region_id=None,
        scale_region_revision_id=None,
    )
    observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
    observed = replace(
        observed,
        id=EntityId("pixel-observed"),
        profile=replace(
            observed.profile,
            id=EntityId("pixel-geometry"),
            unit=LengthUnit.PIXEL,
            coordinate_frame_id=evidence.profile_frame_id,
        ),
        evidence=EvidenceRef(observed.evidence.kind, evidence.id),
    )
    frame = CoordinateFrame2D(
        evidence.profile_frame_id,
        LengthUnit.PIXEL,
        AxisOrientation2D.CARTESIAN_Y_UP,
        CoordinateHandedness2D.RIGHT_HANDED,
    )
    return observed, evidence, frame


def test_pixel_only_profile_has_persistent_uncalibrated_status() -> None:
    observed, evidence, frame = make_pixel_only_tuple()

    assert evidence.is_pixel_only
    assert profile_metric_status(observed, evidence, frame) is ProfileMetricStatus.UNCALIBRATED


@pytest.mark.parametrize("usage", list(ProfileUsage))
def test_pixel_only_profile_is_excluded_from_metric_consumers(usage: ProfileUsage) -> None:
    observed, evidence, frame = make_pixel_only_tuple()

    with pytest.raises(ValueError, match="Uncalibrated"):
        require_profile_usage(observed, evidence, frame, usage)


def test_calibrated_profile_is_metric_and_does_not_use_fake_unit_scale() -> None:
    observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
    evidence = raster_profile_evidence_from_dict(load("raster_profile_evidence_v1.json"))
    frame = coordinate_frame2d_from_dict(load("coordinate_frame2d_v1.json"))

    assert evidence.calibration_revision_id is not None
    assert profile_metric_status(observed, evidence, frame) is ProfileMetricStatus.METRIC


def test_recalibration_creates_new_metric_derivative_and_preserves_source() -> None:
    source, source_evidence, source_frame = make_pixel_only_tuple()
    result = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
    result_evidence = raster_profile_evidence_from_dict(load("raster_profile_evidence_v1.json"))
    result_frame = coordinate_frame2d_from_dict(load("coordinate_frame2d_v1.json"))
    result = replace(
        result,
        provenance=replace(
            result.provenance,
            parent_ids=(*result.provenance.parent_ids, source.id),
        ),
    )

    validate_recalibrated_derivative(
        source,
        source_evidence,
        source_frame,
        result,
        result_evidence,
        result_frame,
    )
    assert source.profile.unit is LengthUnit.PIXEL
    assert result.profile.unit is LengthUnit.MILLIMETRE


def test_legacy_extent_is_blocked_until_reconstruction_classification() -> None:
    contour = profile_contour2d_from_dict(load("profile_contour2d_v1.json"))
    legacy = ProfileContour2D.from_legacy_curve(
        observed_profile_v2_from_dict(load("observed_profile_v2.json")).profile.geometry
    )

    require_reconstruction_classification(contour)
    with pytest.raises(ValueError, match="classification"):
        require_reconstruction_classification(legacy)


def test_run_and_candidate_parameters_are_canonical_and_not_duplicated() -> None:
    run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
    candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
    run = replace(
        run,
        provenance=replace(
            run.provenance,
            parameters=(Parameter("shared_threshold", 0.5),),
        ),
    )
    duplicate = replace(
        candidate,
        provenance=replace(
            candidate.provenance,
            parameters=(Parameter("shared_threshold", 0.7),),
        ),
    )
    with pytest.raises(ValueError, match="must not duplicate"):
        validate_candidate_set(run, (duplicate,))

    with pytest.raises(ValueError, match="canonical"):
        replace(
            run,
            provenance=replace(
                run.provenance,
                parameters=(Parameter("z", 1), Parameter("a", 2)),
            ),
        )
