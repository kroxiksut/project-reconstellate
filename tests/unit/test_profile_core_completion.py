from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from reconstellate_core import (
    ContourSegmentOrigin,
    ProfileContourEvidence,
    ThicknessSeries,
    UncertaintyV2,
    validate_contour_evidence,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.raster import ProfileSectionSide
from reconstellate_core.serialization import (
    profile_contour2d_from_dict,
    profile_contour_evidence_from_dict,
    profile_contour_evidence_to_dict,
    thickness_series_from_dict,
    thickness_series_to_dict,
    uncertainty_from_dict,
    uncertainty_to_dict,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_contour_evidence_fixture_is_canonical_and_complete() -> None:
    payload = load("profile_contour_evidence_v1.json")
    evidence = profile_contour_evidence_from_dict(payload)
    contour = profile_contour2d_from_dict(load("profile_contour2d_v1.json"))

    validate_contour_evidence(contour, evidence)
    assert profile_contour_evidence_to_dict(evidence) == payload


def test_raster_contour_evidence_rejects_implicit_mirror() -> None:
    evidence = profile_contour_evidence_from_dict(load("profile_contour_evidence_v1.json"))

    with pytest.raises(ValueError, match="must not implicitly mirror"):
        replace(
            evidence,
            geometry_side=ProfileSectionSide.RIGHT,
            mirrored_from_observed_side=True,
        )


def test_complete_contour_rejects_explicit_synthetic_axis_closure() -> None:
    evidence = profile_contour_evidence_from_dict(load("profile_contour_evidence_v1.json"))
    contour = profile_contour2d_from_dict(load("profile_contour2d_v1.json"))
    synthetic = replace(
        evidence.segments[-1],
        origin=ContourSegmentOrigin.SYNTHETIC_AXIS_CLOSURE,
        source_boundary_revision_id=None,
    )

    with pytest.raises(ValueError, match="synthetic axis closure"):
        validate_contour_evidence(
            contour,
            replace(evidence, segments=(*evidence.segments[:-1], synthetic)),
        )


def test_contour_evidence_requires_one_record_per_segment() -> None:
    evidence = profile_contour_evidence_from_dict(load("profile_contour_evidence_v1.json"))
    contour = profile_contour2d_from_dict(load("profile_contour2d_v1.json"))

    with pytest.raises(ValueError, match="every geometry segment"):
        validate_contour_evidence(contour, replace(evidence, segments=evidence.segments[:-1]))


def test_thickness_series_fixture_covers_thinning_and_local_thickening() -> None:
    payload = load("thickness_series_v1.json")
    series = thickness_series_from_dict(payload)

    assert thickness_series_to_dict(series) == payload
    assert tuple(item.value for item in series.measurements) == (8.0, 6.0, 7.0)


def test_thickness_series_rejects_conflicting_boundary_correspondence() -> None:
    series = thickness_series_from_dict(load("thickness_series_v1.json"))
    conflict = replace(
        series.measurements[-1],
        interior_boundary_revision_id=EntityId("other-interior-revision"),
    )

    with pytest.raises(ValueError, match="conflicting boundary correspondences"):
        replace(series, measurements=(*series.measurements[:-1], conflict))


def test_uncertainty_v2_fixture_has_typed_separate_components() -> None:
    payload = load("uncertainty_v2.json")
    uncertainty = uncertainty_from_dict(payload)

    assert isinstance(uncertainty, UncertaintyV2)
    assert uncertainty_to_dict(uncertainty) == payload
    assert [(item.name, item.unit) for item in uncertainty.components] == [
        ("calibration", "mm"),
        ("extraction", "px"),
    ]


def test_new_completion_contracts_are_public() -> None:
    assert ProfileContourEvidence.__module__.endswith("contour_evidence")
    assert ThicknessSeries.__module__.endswith("material")
