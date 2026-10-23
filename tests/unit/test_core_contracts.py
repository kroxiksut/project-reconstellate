from __future__ import annotations

import importlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from math import nan
from pathlib import Path

import pytest
from reconstellate_core.digitisation import (
    CandidateScore,
    RasterDigitisationOutcome,
    RasterDigitisationRun,
    RasterProfileCandidate,
    validate_candidate_set,
)
from reconstellate_core.frames import (
    AxisOrientation2D,
    CoordinateHandedness2D,
)
from reconstellate_core.geometry2d import (
    Axis2D,
    Curve2D,
    CurveChain2D,
    CurveLoop2D,
    CurveTopology,
    Point2D,
    Profile2D,
    ProfileContour2D,
    ProfileExtent,
)
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.pages import AffineTransform2D, RasterisationSnapshot
from reconstellate_core.profile_lifecycle import (
    EvidenceKind,
    EvidenceRef,
    ManualEditHistory,
    ManualEditOperation,
    ManualEditOperationKind,
    ObservedProfileV2,
    ReferenceProfileV2,
)
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.raster import (
    PIXEL_COORDINATE_CONVENTION,
    CalibrationRevision,
    PixelPoint,
    ProfileSectionSide,
    RasterProfileAxisEvidence,
    RasterRegionRevision,
    RasterRegionRole,
)
from reconstellate_core.review import ProfileReviewOutcome
from reconstellate_core.serialization import (
    UnsupportedSchemaVersionError,
    axis2d_from_dict,
    axis2d_to_dict,
    calibration_revision_from_dict,
    calibration_revision_to_dict,
    coordinate_frame2d_from_dict,
    coordinate_frame2d_to_dict,
    coordinate_transform2d_from_dict,
    coordinate_transform2d_to_dict,
    external_source_from_dict,
    external_source_to_dict,
    ground_truth_from_dict,
    ground_truth_to_dict,
    manual_edit_history_from_dict,
    manual_edit_history_to_dict,
    observed_profile_v2_from_dict,
    observed_profile_v2_to_dict,
    profile2d_from_dict,
    profile2d_to_dict,
    profile_contour2d_from_dict,
    profile_contour2d_to_dict,
    profile_review_decision_from_dict,
    profile_review_decision_to_dict,
    raster_digitisation_run_from_dict,
    raster_digitisation_run_to_dict,
    raster_page_reference_from_dict,
    raster_page_reference_to_dict,
    raster_profile_axis_evidence_from_dict,
    raster_profile_axis_evidence_to_dict,
    raster_profile_candidate_from_dict,
    raster_profile_candidate_to_dict,
    raster_profile_evidence_from_dict,
    raster_profile_evidence_to_dict,
    raster_region_revision_from_dict,
    raster_region_revision_to_dict,
    reference_profile_v2_from_dict,
    reference_profile_v2_to_dict,
    transform3d_from_dict,
    transform3d_to_dict,
)
from reconstellate_core.units import LengthUnit

FIXTURE_DIRECTORY = Path(__file__).parents[1] / "fixtures" / "core_v1"


def load_fixture(name: str) -> dict[str, object]:
    return json.loads((FIXTURE_DIRECTORY / name).read_text(encoding="utf-8"))


def make_profile() -> Profile2D:
    return Profile2D(
        id=EntityId.new(),
        geometry=Curve2D((Point2D(0.0, 0.0), Point2D(5.0, 8.0))),
        unit=LengthUnit.MILLIMETRE,
        coordinate_frame_id=EntityId.new(),
    )


def test_profile_v1_round_trip() -> None:
    profile = make_profile()
    assert profile2d_from_dict(profile2d_to_dict(profile)) == profile


def test_transform_v1_round_trip() -> None:
    transform = Transform3D(
        id=EntityId.new(),
        source_frame_id=EntityId.new(),
        target_frame_id=EntityId.new(),
        translation=Point3D(1.0, 2.0, 3.0),
        rotation=Quaternion.identity(),
    )
    assert transform3d_from_dict(transform3d_to_dict(transform)) == transform


def test_profile_v1_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("profile2d.json")

    assert profile2d_to_dict(profile2d_from_dict(payload)) == payload


def test_transform_v1_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("transform3d.json")

    assert transform3d_to_dict(transform3d_from_dict(payload)) == payload


def test_external_source_v1_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("external_source.json")

    assert external_source_to_dict(external_source_from_dict(payload)) == payload


def test_ground_truth_v1_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("ground_truth.json")

    assert ground_truth_to_dict(ground_truth_from_dict(payload)) == payload


def test_raster_page_reference_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("raster_page_reference_v1.json")

    assert raster_page_reference_to_dict(raster_page_reference_from_dict(payload)) == payload


def test_still_image_page_reference_has_no_rasterisation_snapshot() -> None:
    page = raster_page_reference_from_dict(load_fixture("raster_page_reference_v1.json"))
    still_image_page = replace(page, page_index=0, rasterisation=None)

    assert raster_page_reference_to_dict(still_image_page)["rasterisation"] is None


def test_unknown_raster_page_reference_schema_is_rejected() -> None:
    payload = load_fixture("raster_page_reference_v1.json")
    payload["schema_version"] = 99

    with pytest.raises(UnsupportedSchemaVersionError):
        raster_page_reference_from_dict(payload)


def test_raster_region_revision_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("raster_region_revision_v1.json")

    assert raster_region_revision_to_dict(raster_region_revision_from_dict(payload)) == payload


def test_raster_region_revisions_require_a_linear_predecessor() -> None:
    initial = raster_region_revision_from_dict(load_fixture("raster_region_revision_v1.json"))

    with pytest.raises(ValueError, match="identify their predecessor"):
        RasterRegionRevision(
            region_id=initial.region_id,
            revision_id=EntityId("region-v2-01-revision-02"),
            page_id=initial.page_id,
            role=initial.role,
            top_left=initial.top_left,
            bottom_right=initial.bottom_right,
            revision=2,
            label=initial.label,
        )


def test_raster_regions_may_have_equal_bounds_with_distinct_stable_ids() -> None:
    first = raster_region_revision_from_dict(load_fixture("raster_region_revision_v1.json"))
    second = replace(
        first,
        region_id=EntityId("region-v2-02"),
        revision_id=EntityId("region-v2-02-revision-01"),
        role=RasterRegionRole.SCALE,
        label="Wall profile",
    )

    assert first.region_id != second.region_id
    assert second.role is RasterRegionRole.SCALE
    assert first.top_left == second.top_left
    assert first.bottom_right == second.bottom_right


def test_unknown_raster_region_revision_schema_is_rejected() -> None:
    payload = load_fixture("raster_region_revision_v1.json")
    payload["schema_version"] = 99

    with pytest.raises(UnsupportedSchemaVersionError):
        raster_region_revision_from_dict(payload)


def test_raster_region_revision_rejects_invalid_bounds_and_labels() -> None:
    region = raster_region_revision_from_dict(load_fixture("raster_region_revision_v1.json"))

    with pytest.raises(ValueError, match="positive width and height"):
        replace(region, bottom_right=PixelPoint(region.top_left.x, region.bottom_right.y))
    with pytest.raises(ValueError, match="non-empty and trimmed"):
        replace(region, label=" Rim profile ")


def test_raster_region_revision_rejects_unknown_role_and_missing_page() -> None:
    unknown_role = load_fixture("raster_region_revision_v1.json")
    unknown_role["role"] = "crop"
    missing_page = load_fixture("raster_region_revision_v1.json")
    del missing_page["page_id"]

    with pytest.raises(ValueError):
        raster_region_revision_from_dict(unknown_role)
    with pytest.raises(ValueError, match="page_id"):
        raster_region_revision_from_dict(missing_page)


def test_calibration_revision_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("calibration_revision_v1.json")
    calibration = calibration_revision_from_dict(payload)

    assert calibration_revision_to_dict(calibration) == payload
    assert calibration.units_per_pixel == 0.5


def test_calibration_revision_requires_physical_units_and_linear_history() -> None:
    calibration = calibration_revision_from_dict(load_fixture("calibration_revision_v1.json"))

    with pytest.raises(ValueError, match="physical length unit"):
        replace(calibration, unit=LengthUnit.PIXEL)
    with pytest.raises(ValueError, match="identify their predecessor"):
        CalibrationRevision(
            calibration_id=calibration.calibration_id,
            revision_id=EntityId("calibration-v2-01-revision-02"),
            page_id=calibration.page_id,
            scale_region_id=calibration.scale_region_id,
            scale_region_revision_id=calibration.scale_region_revision_id,
            pixel_start=calibration.pixel_start,
            pixel_end=calibration.pixel_end,
            real_length=calibration.real_length,
            unit=calibration.unit,
            revision=2,
        )


def test_unknown_calibration_revision_schema_is_rejected() -> None:
    payload = load_fixture("calibration_revision_v1.json")
    payload["schema_version"] = 99

    with pytest.raises(UnsupportedSchemaVersionError):
        calibration_revision_from_dict(payload)


def test_axis2d_round_trip_and_zero_length_rejection() -> None:
    axis = Axis2D(start=Point2D(10.0, 20.0), end=Point2D(10.0, 150.0))

    assert axis2d_from_dict(axis2d_to_dict(axis)) == axis
    with pytest.raises(ValueError, match="non-zero length"):
        Axis2D(start=Point2D(1.0, 1.0), end=Point2D(1.0, 1.0))


def test_profile_contour_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("profile_contour2d_v1.json")
    contour = profile_contour2d_from_dict(payload)

    assert profile_contour2d_to_dict(contour) == payload
    assert contour.topology is CurveTopology.CLOSED_LOOP
    assert contour.extent is ProfileExtent.COMPLETE_MATERIAL_SECTION


def test_profile_contour_validates_topology_extent_and_degenerate_segments() -> None:
    chain = CurveChain2D((Point2D(0.0, 0.0), Point2D(1.0, 0.0)))

    with pytest.raises(ValueError, match="requires a closed loop"):
        ProfileContour2D(
            geometry=chain,
            extent=ProfileExtent.COMPLETE_MATERIAL_SECTION,
        )
    with pytest.raises(ValueError, match="zero-length segments"):
        CurveLoop2D((Point2D(0.0, 0.0), Point2D(1.0, 0.0), Point2D(1.0, 0.0)))


def test_legacy_curve_mapping_preserves_only_topology() -> None:
    legacy_open = Curve2D((Point2D(0.0, 0.0), Point2D(1.0, 0.0)))
    legacy_closed = Curve2D((Point2D(0.0, 0.0), Point2D(1.0, 0.0), Point2D(0.0, 1.0)), closed=True)

    assert ProfileContour2D.from_legacy_curve(legacy_open) == ProfileContour2D(
        geometry=CurveChain2D(legacy_open.points),
        extent=ProfileExtent.UNSPECIFIED_LEGACY,
    )
    assert ProfileContour2D.from_legacy_curve(legacy_closed) == ProfileContour2D(
        geometry=CurveLoop2D(legacy_closed.points),
        extent=ProfileExtent.UNSPECIFIED_LEGACY,
    )


def test_unknown_profile_contour_schema_is_rejected() -> None:
    payload = load_fixture("profile_contour2d_v1.json")
    payload["schema_version"] = 99

    with pytest.raises(UnsupportedSchemaVersionError):
        profile_contour2d_from_dict(payload)


def test_coordinate_frame_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("coordinate_frame2d_v1.json")
    frame = coordinate_frame2d_from_dict(payload)

    assert coordinate_frame2d_to_dict(frame) == payload
    assert frame.axis_orientation is AxisOrientation2D.CARTESIAN_Y_UP
    assert frame.handedness is CoordinateHandedness2D.RIGHT_HANDED


def test_coordinate_transform_fixture_is_canonical_and_maps_y_down_to_y_up() -> None:
    payload = load_fixture("coordinate_transform2d_v1.json")
    transform = coordinate_transform2d_from_dict(payload)

    assert coordinate_transform2d_to_dict(transform) == payload

    source = Point2D(12.5, 42.0)
    assert transform.apply_inverse(transform.apply(source)) == source
    assert transform.apply(Point2D(100.0, 100.0)) == Point2D(0.0, 25.0)
    assert transform.origin_in_target == Point2D(-50.0, 75.0)
    assert transform.source_x_basis_in_target == (0.5, 0.0)
    assert transform.source_y_basis_in_target == (0.0, -0.5)
    assert transform.reverses_orientation


def test_pixel_coordinate_convention_is_stable_and_accepts_fractional_points() -> None:
    assert PIXEL_COORDINATE_CONVENTION == "continuous_image_plane_v1"
    assert PixelPoint(12.5, 8.25) == PixelPoint(12.5, 8.25)


def test_coordinate_frame_and_transform_reject_invalid_local_forms() -> None:
    frame = coordinate_frame2d_from_dict(load_fixture("coordinate_frame2d_v1.json"))
    transform = coordinate_transform2d_from_dict(load_fixture("coordinate_transform2d_v1.json"))

    with pytest.raises(ValueError, match="declared length unit"):
        replace(frame, unit=LengthUnit.UNITLESS)
    with pytest.raises(ValueError, match="source and target frames must differ"):
        replace(transform, target_frame_id=transform.source_frame_id)
    with pytest.raises(ValueError, match="invertible"):
        replace(transform, yy=0.0)


def test_raster_profile_evidence_fixture_is_canonical_and_calibrated() -> None:
    payload = load_fixture("raster_profile_evidence_v1.json")
    evidence = raster_profile_evidence_from_dict(payload)

    assert raster_profile_evidence_to_dict(evidence) == payload
    assert not evidence.is_pixel_only


def test_raster_profile_evidence_allows_explicit_pixel_only_context() -> None:
    payload = load_fixture("raster_profile_evidence_v1.json")
    for field in (
        "calibration_id",
        "calibration_revision_id",
        "scale_region_id",
        "scale_region_revision_id",
    ):
        payload[field] = None

    evidence = raster_profile_evidence_from_dict(payload)

    assert evidence.is_pixel_only
    assert raster_profile_evidence_to_dict(evidence) == payload


def test_raster_profile_evidence_requires_complete_calibration_context() -> None:
    evidence = raster_profile_evidence_from_dict(load_fixture("raster_profile_evidence_v1.json"))

    with pytest.raises(ValueError, match="all exact calibration context ids"):
        replace(evidence, calibration_revision_id=None)


def test_unknown_raster_profile_evidence_schema_is_rejected() -> None:
    payload = load_fixture("raster_profile_evidence_v1.json")
    payload["schema_version"] = 99

    with pytest.raises(UnsupportedSchemaVersionError):
        raster_profile_evidence_from_dict(payload)


def test_unknown_coordinate_contract_schemas_are_rejected() -> None:
    frame_payload = load_fixture("coordinate_frame2d_v1.json")
    transform_payload = load_fixture("coordinate_transform2d_v1.json")
    frame_payload["schema_version"] = 99
    transform_payload["schema_version"] = 99

    with pytest.raises(UnsupportedSchemaVersionError):
        coordinate_frame2d_from_dict(frame_payload)
    with pytest.raises(UnsupportedSchemaVersionError):
        coordinate_transform2d_from_dict(transform_payload)


def test_raster_profile_axis_evidence_fixture_is_canonical_and_loadable() -> None:
    payload = load_fixture("raster_profile_axis_evidence_v1.json")
    evidence = raster_profile_axis_evidence_from_dict(payload)

    assert raster_profile_axis_evidence_to_dict(evidence) == payload
    assert evidence.section_side is ProfileSectionSide.LEFT
    assert evidence.image_axis == Axis2D(start=Point2D(100.0, 20.0), end=Point2D(100.0, 150.0))


def test_raster_profile_axis_evidence_preserves_slanted_axis_and_requires_history() -> None:
    evidence = raster_profile_axis_evidence_from_dict(
        load_fixture("raster_profile_axis_evidence_v1.json")
    )
    slanted = replace(evidence, pixel_end=PixelPoint(130.0, 150.0))

    assert slanted.image_axis.end == Point2D(130.0, 150.0)
    right_side = replace(evidence, section_side=ProfileSectionSide.RIGHT)
    assert (
        raster_profile_axis_evidence_from_dict(
            raster_profile_axis_evidence_to_dict(right_side)
        ).section_side
        is ProfileSectionSide.RIGHT
    )
    with pytest.raises(ValueError, match="identify their predecessor"):
        RasterProfileAxisEvidence(
            axis_id=evidence.axis_id,
            revision_id=EntityId("axis-v2-01-revision-02"),
            page_id=evidence.page_id,
            profile_region_id=evidence.profile_region_id,
            profile_region_revision_id=evidence.profile_region_revision_id,
            pixel_start=evidence.pixel_start,
            pixel_end=evidence.pixel_end,
            section_side=evidence.section_side,
            revision=2,
            provenance=evidence.provenance,
        )


def test_raster_profile_axis_evidence_rejects_invalid_side_and_zero_segment() -> None:
    invalid_side = load_fixture("raster_profile_axis_evidence_v1.json")
    invalid_side["section_side"] = "both"
    evidence = raster_profile_axis_evidence_from_dict(
        load_fixture("raster_profile_axis_evidence_v1.json")
    )

    with pytest.raises(ValueError):
        raster_profile_axis_evidence_from_dict(invalid_side)
    with pytest.raises(ValueError, match="non-zero length"):
        replace(evidence, pixel_end=evidence.pixel_start)


def test_unknown_raster_profile_axis_evidence_schema_is_rejected() -> None:
    payload = load_fixture("raster_profile_axis_evidence_v1.json")
    payload["schema_version"] = 99

    with pytest.raises(UnsupportedSchemaVersionError):
        raster_profile_axis_evidence_from_dict(payload)


def test_rasterisation_snapshot_requires_canonical_parameter_order() -> None:
    with pytest.raises(ValueError, match="canonical name order"):
        RasterisationSnapshot(
            renderer_id="renderer",
            renderer_version="1.0",
            resolution_x_dpi=300.0,
            resolution_y_dpi=300.0,
            raster_to_page=AffineTransform2D.identity(),
            parameters=(
                Parameter("z-last", 1),
                Parameter("a-first", 2),
            ),
        )


def test_v1_package_exports_remain_importable() -> None:
    payload = load_fixture("package_exports.json")
    package_name = payload["package"]
    exports = payload["exports"]

    assert isinstance(package_name, str)
    assert isinstance(exports, list)
    assert all(isinstance(name, str) for name in exports)
    package = importlib.import_module(package_name)
    assert set(exports) <= set(package.__all__)
    for name in exports:
        assert getattr(package, name) is not None


def test_unknown_profile_schema_is_rejected() -> None:
    payload = profile2d_to_dict(make_profile())
    payload["schema_version"] = 99
    with pytest.raises(UnsupportedSchemaVersionError):
        profile2d_from_dict(payload)


def test_invalid_geometry_and_uncertainty_are_rejected() -> None:
    with pytest.raises(ValueError):
        Point2D(nan, 0.0)
    with pytest.raises(ValueError):
        Quaternion(2.0, 0.0, 0.0, 0.0)
    with pytest.raises(ValueError):
        Uncertainty(confidence=1.1)


def test_provenance_requires_timezone_aware_timestamp() -> None:
    provenance = Provenance(method_id="manual", implementation_id="desktop")
    assert provenance.created_at.tzinfo is not None


def test_raster_digitisation_run_and_candidate_round_trip() -> None:
    evidence_id = EntityId("raster-evidence-v2-01")
    run_id = EntityId("digitisation-run-v2-01")
    candidate_id = EntityId("candidate-v2-01")
    timestamp = datetime(2026, 1, 6, tzinfo=UTC)
    run = RasterDigitisationRun(
        id=run_id,
        evidence_id=evidence_id,
        provenance=Provenance(
            method_id="digitise.auto",
            implementation_id="backend",
            implementation_version="1.0.0",
            parent_ids=(evidence_id,),
            created_at=timestamp,
        ),
        started_at=timestamp,
        completed_at=datetime(2026, 1, 6, 0, 1, tzinfo=UTC),
        outcome=RasterDigitisationOutcome.COMPLETED,
        candidate_ids=(candidate_id,),
    )
    candidate = RasterProfileCandidate(
        id=candidate_id,
        run_id=run_id,
        evidence_id=evidence_id,
        profile=make_profile(),
        rank=1,
        provenance=Provenance(
            method_id="digitise.auto.candidate",
            implementation_id="backend",
            implementation_version="1.0.0",
            parent_ids=(run_id, evidence_id),
            created_at=timestamp,
        ),
        raw_score=CandidateScore("fit.residual", "1", 0.75, higher_is_better=False),
    )

    assert raster_digitisation_run_from_dict(raster_digitisation_run_to_dict(run)) == run
    assert (
        raster_profile_candidate_from_dict(raster_profile_candidate_to_dict(candidate)) == candidate
    )
    with pytest.raises(ValueError, match="requires candidates"):
        replace(run, candidate_ids=())


def test_no_candidate_run_and_candidate_invariants() -> None:
    evidence_id = EntityId("raster-evidence-v2-01")
    run_id = EntityId("digitisation-run-v2-02")
    timestamp = datetime(2026, 1, 6, tzinfo=UTC)
    provenance = Provenance(
        method_id="digitise.auto",
        implementation_id="backend",
        implementation_version="1.0.0",
        parent_ids=(evidence_id,),
        created_at=timestamp,
    )
    no_candidate_run = RasterDigitisationRun(
        id=run_id,
        evidence_id=evidence_id,
        provenance=provenance,
        started_at=timestamp,
        completed_at=timestamp,
        outcome=RasterDigitisationOutcome.NO_CANDIDATES,
    )

    assert no_candidate_run.candidate_ids == ()
    with pytest.raises(ValueError, match="must not contain candidates"):
        replace(no_candidate_run, candidate_ids=(EntityId("candidate-v2-02"),))
    with pytest.raises(ValueError, match="rank must be positive"):
        RasterProfileCandidate(
            id=EntityId("candidate-v2-02"),
            run_id=run_id,
            evidence_id=evidence_id,
            profile=make_profile(),
            rank=0,
            provenance=Provenance(
                method_id="digitise.auto.candidate",
                implementation_id="backend",
                implementation_version="1.0.0",
                parent_ids=(run_id, evidence_id),
                created_at=timestamp,
            ),
        )


def test_manual_edit_history_requires_contiguous_typed_operations() -> None:
    operation = ManualEditOperation(
        sequence=1,
        kind=ManualEditOperationKind.REPLACE_POINT,
        index=0,
        before=Point2D(0.0, 0.0),
        after=Point2D(1.0, 0.0),
    )
    history = ManualEditHistory(
        id=EntityId("history-v2-01"),
        parent_entity_id=EntityId("candidate-v2-01"),
        operations=(operation,),
        provenance=Provenance("manual.edit", "desktop"),
    )

    assert history.operations == (operation,)
    with pytest.raises(ValueError, match="at least one operation"):
        replace(history, operations=())
    with pytest.raises(ValueError, match="contiguous"):
        replace(history, operations=(replace(operation, sequence=2),))


def test_observed_and_reference_profile_v2_identity_and_origin_rules() -> None:
    profile = make_profile()
    observed = ObservedProfileV2(
        id=EntityId("observed-v2-01"),
        profile=profile,
        evidence=EvidenceRef(EvidenceKind.RASTER_PROFILE, EntityId("raster-evidence-v2-01")),
        provenance=Provenance("review.accept", "desktop"),
    )
    linked_reference = ReferenceProfileV2(
        id=EntityId("reference-v2-01"),
        observed_profile_id=observed.id,
        profile=None,
        provenance=Provenance("catalog.assign", "desktop"),
    )

    assert observed.evidence.kind is EvidenceKind.RASTER_PROFILE
    assert linked_reference.observed_profile_id == observed.id
    with pytest.raises(ValueError, match="exactly one profile origin"):
        replace(linked_reference, observed_profile_id=None)
    with pytest.raises(ValueError, match="ids must be distinct"):
        replace(observed, id=profile.id)


def test_lifecycle_contracts_have_canonical_round_trips() -> None:
    review_payload = load_fixture("profile_review_decision_v1.json")
    decision = profile_review_decision_from_dict(review_payload)
    operation = ManualEditOperation(
        sequence=1,
        kind=ManualEditOperationKind.INSERT_POINT,
        index=1,
        before=None,
        after=Point2D(2.0, 3.0),
    )
    history = ManualEditHistory(
        id=EntityId("history-v2-01"),
        parent_entity_id=decision.candidate_id,
        operations=(operation,),
        provenance=Provenance("manual.edit", "desktop"),
    )
    observed = ObservedProfileV2(
        id=EntityId("observed-v2-01"),
        profile=make_profile(),
        evidence=EvidenceRef(EvidenceKind.RASTER_PROFILE, EntityId("raster-evidence-v2-01")),
        provenance=Provenance("manual.accept", "desktop"),
    )
    reference = ReferenceProfileV2(
        id=EntityId("reference-v2-01"),
        observed_profile_id=observed.id,
        profile=None,
        provenance=Provenance("catalog.assign", "desktop"),
    )

    assert decision.outcome is ProfileReviewOutcome.ACCEPTED
    assert profile_review_decision_to_dict(decision) == review_payload
    assert manual_edit_history_from_dict(manual_edit_history_to_dict(history)) == history
    assert observed_profile_v2_from_dict(observed_profile_v2_to_dict(observed)) == observed
    assert reference_profile_v2_from_dict(reference_profile_v2_to_dict(reference)) == reference


def test_lifecycle_serializers_reject_unknown_versions() -> None:
    payload = load_fixture("profile_review_decision_v1.json")
    payload["schema_version"] = 99

    with pytest.raises(UnsupportedSchemaVersionError):
        profile_review_decision_from_dict(payload)


def test_run_candidate_and_lifecycle_golden_fixtures_are_canonical() -> None:
    run_payload = load_fixture("raster_digitisation_run_v1.json")
    candidate_payload = load_fixture("raster_profile_candidate_v1.json")
    history_payload = load_fixture("manual_edit_history_v1.json")
    observed_payload = load_fixture("observed_profile_v2.json")
    reference_payload = load_fixture("reference_profile_v2.json")

    assert (
        raster_digitisation_run_to_dict(raster_digitisation_run_from_dict(run_payload))
        == run_payload
    )
    assert (
        raster_profile_candidate_to_dict(raster_profile_candidate_from_dict(candidate_payload))
        == candidate_payload
    )
    assert (
        manual_edit_history_to_dict(manual_edit_history_from_dict(history_payload))
        == history_payload
    )
    assert (
        observed_profile_v2_to_dict(observed_profile_v2_from_dict(observed_payload))
        == observed_payload
    )
    assert (
        reference_profile_v2_to_dict(reference_profile_v2_from_dict(reference_payload))
        == reference_payload
    )


def test_lifecycle_golden_fixtures_reject_invalid_links_and_versions() -> None:
    candidate_payload = load_fixture("raster_profile_candidate_v1.json")
    candidate_payload["rank"] = 0
    observed_payload = load_fixture("observed_profile_v2.json")
    observed_payload["schema_version"] = 99
    reference_payload = load_fixture("reference_profile_v2.json")
    reference_payload["profile"] = load_fixture("profile2d.json")

    with pytest.raises(ValueError, match="rank must be positive"):
        raster_profile_candidate_from_dict(candidate_payload)
    with pytest.raises(UnsupportedSchemaVersionError):
        observed_profile_v2_from_dict(observed_payload)
    with pytest.raises(ValueError, match="exactly one profile origin"):
        reference_profile_v2_from_dict(reference_payload)


def test_ambiguous_and_no_candidate_run_fixtures_are_canonical() -> None:
    ambiguous_payload = load_fixture("raster_digitisation_run_ambiguous_v1.json")
    rank2_payload = load_fixture("raster_profile_candidate_rank2_v1.json")
    no_candidate_payload = load_fixture("raster_digitisation_run_no_candidates_v1.json")

    assert (
        raster_digitisation_run_to_dict(raster_digitisation_run_from_dict(ambiguous_payload))
        == ambiguous_payload
    )
    assert (
        raster_profile_candidate_to_dict(raster_profile_candidate_from_dict(rank2_payload))
        == rank2_payload
    )
    assert (
        raster_digitisation_run_to_dict(raster_digitisation_run_from_dict(no_candidate_payload))
        == no_candidate_payload
    )


def test_candidate_set_validation_covers_order_rank_score_and_confidence() -> None:
    run = raster_digitisation_run_from_dict(
        load_fixture("raster_digitisation_run_ambiguous_v1.json")
    )
    first = raster_profile_candidate_from_dict(load_fixture("raster_profile_candidate_v1.json"))
    second = raster_profile_candidate_from_dict(
        load_fixture("raster_profile_candidate_rank2_v1.json")
    )

    validate_candidate_set(run, (first, second))
    assert first.raw_score is not None and second.raw_score is not None
    assert first.raw_score.value == second.raw_score.value
    assert first.provenance.uncertainty is not None
    assert second.provenance.uncertainty is None
    with pytest.raises(ValueError, match="order and ids"):
        validate_candidate_set(run, (second, first))
    with pytest.raises(ValueError, match="unique, contiguous"):
        validate_candidate_set(run, (first, replace(second, rank=1)))
    with pytest.raises(ValueError, match="run evidence"):
        other_evidence = EntityId("other-evidence")
        validate_candidate_set(
            run,
            (
                first,
                replace(
                    second,
                    evidence_id=other_evidence,
                    provenance=replace(
                        second.provenance,
                        parent_ids=(run.id, other_evidence),
                    ),
                ),
            ),
        )


def test_repeated_runs_may_reuse_only_the_same_immutable_evidence_reference() -> None:
    first = raster_digitisation_run_from_dict(
        load_fixture("raster_digitisation_run_ambiguous_v1.json")
    )
    repeated = raster_digitisation_run_from_dict(
        load_fixture("raster_digitisation_run_no_candidates_v1.json")
    )

    assert first.id != repeated.id
    assert first.evidence_id == repeated.evidence_id
