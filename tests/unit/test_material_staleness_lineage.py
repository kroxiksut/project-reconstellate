from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from reconstellate_core import (
    BoundarySupportInterval,
    BoundarySupportStatus,
    LineageNode,
    MaterialBoundaryRevision,
    MaterialBoundaryRole,
    RasterEvidenceStaleReason,
    RasterEvidenceState,
    ThicknessMeasurement,
    evaluate_raster_evidence_staleness,
    validate_lineage_graph,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.serialization import (
    UnsupportedSchemaVersionError,
    material_boundary_revision_from_dict,
    material_boundary_revision_to_dict,
    thickness_measurement_from_dict,
    thickness_measurement_to_dict,
)
from reconstellate_core.sources import SourceFingerprint

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "fixture_name",
    ["material_boundary_exterior_v1.json", "material_boundary_interior_missing_v1.json"],
)
def test_material_boundary_fixtures_are_canonical(fixture_name: str) -> None:
    payload = load(fixture_name)
    boundary = material_boundary_revision_from_dict(payload)

    assert material_boundary_revision_to_dict(boundary) == payload


def test_material_boundary_models_missing_and_ambiguous_support_explicitly() -> None:
    exterior = material_boundary_revision_from_dict(load("material_boundary_exterior_v1.json"))
    interior = material_boundary_revision_from_dict(
        load("material_boundary_interior_missing_v1.json")
    )

    assert exterior.role is MaterialBoundaryRole.EXTERIOR
    assert [item.status for item in exterior.support_intervals] == [
        BoundarySupportStatus.OBSERVED,
        BoundarySupportStatus.AMBIGUOUS,
    ]
    assert interior.curve is None
    assert interior.support_intervals[0].status is BoundarySupportStatus.MISSING


def test_observed_material_support_requires_geometry() -> None:
    boundary = material_boundary_revision_from_dict(
        load("material_boundary_interior_missing_v1.json")
    )
    observed = BoundarySupportInterval(
        start_coordinate=0.0,
        end_coordinate=10.0,
        unit=boundary.support_intervals[0].unit,
        status=BoundarySupportStatus.OBSERVED,
    )

    with pytest.raises(ValueError, match="requires curve geometry"):
        replace(boundary, support_intervals=(observed,))


def test_thickness_measurement_fixture_is_canonical_and_typed() -> None:
    payload = load("thickness_measurement_v1.json")
    measurement = thickness_measurement_from_dict(payload)

    assert thickness_measurement_to_dict(measurement) == payload
    assert measurement.value == 6.0
    assert measurement.value_uncertainty == 0.3
    assert measurement.exterior_boundary_revision_id != measurement.interior_boundary_revision_id


def test_thickness_rejects_non_positive_value_and_aliased_boundaries() -> None:
    measurement = thickness_measurement_from_dict(load("thickness_measurement_v1.json"))

    with pytest.raises(ValueError, match="positive"):
        replace(measurement, value=0.0)
    with pytest.raises(ValueError, match="distinct"):
        replace(
            measurement,
            interior_boundary_revision_id=measurement.exterior_boundary_revision_id,
        )


def make_state() -> RasterEvidenceState:
    return RasterEvidenceState(
        source_fingerprint=SourceFingerprint(
            sha256="a" * 64,
            byte_size=100,
            modified_at=datetime(2026, 1, 1, tzinfo=UTC),
        ),
        page_id=EntityId("page-01"),
        profile_region_revision_id=EntityId("region-revision-01"),
        calibration_revision_id=EntityId("calibration-revision-01"),
        axis_revision_id=EntityId("axis-revision-01"),
        result_contract_version="raster-profile-result/1",
    )


@pytest.mark.parametrize(
    ("replacement", "reason"),
    [
        ({"page_id": EntityId("page-02")}, RasterEvidenceStaleReason.PAGE_IDENTITY_CHANGED),
        (
            {"profile_region_revision_id": EntityId("region-revision-02")},
            RasterEvidenceStaleReason.PROFILE_REGION_REVISION_CHANGED,
        ),
        (
            {"calibration_revision_id": EntityId("calibration-revision-02")},
            RasterEvidenceStaleReason.CALIBRATION_REVISION_CHANGED,
        ),
        (
            {"axis_revision_id": EntityId("axis-revision-02")},
            RasterEvidenceStaleReason.AXIS_REVISION_CHANGED,
        ),
        (
            {"result_contract_version": "raster-profile-result/2"},
            RasterEvidenceStaleReason.RESULT_CONTRACT_INCOMPATIBLE,
        ),
    ],
)
def test_stale_evaluator_reports_each_changed_reference(
    replacement: dict[str, object], reason: RasterEvidenceStaleReason
) -> None:
    recorded = make_state()

    assert evaluate_raster_evidence_staleness(recorded, replace(recorded, **replacement)) == {
        reason
    }


def test_stale_evaluator_uses_content_identity_and_accumulates_reasons() -> None:
    recorded = make_state()
    moved_same_content = replace(
        recorded.source_fingerprint,
        modified_at=recorded.source_fingerprint.modified_at + timedelta(days=1),
    )
    assert not evaluate_raster_evidence_staleness(
        recorded, replace(recorded, source_fingerprint=moved_same_content)
    )

    changed_content = replace(recorded.source_fingerprint, sha256="b" * 64)
    reasons = evaluate_raster_evidence_staleness(
        recorded,
        replace(recorded, source_fingerprint=changed_content, page_id=EntityId("page-02")),
    )
    assert reasons == {
        RasterEvidenceStaleReason.SOURCE_IDENTITY_CHANGED,
        RasterEvidenceStaleReason.PAGE_IDENTITY_CHANGED,
    }


def test_lineage_graph_accepts_external_parents_and_rejects_cycles() -> None:
    source = LineageNode(EntityId("source"), (EntityId("external-file"),))
    evidence = LineageNode(EntityId("evidence"), (source.id,))
    profile = LineageNode(EntityId("profile"), (evidence.id,))

    validate_lineage_graph((profile, source, evidence))

    with pytest.raises(ValueError, match="acyclic"):
        validate_lineage_graph(
            (
                LineageNode(EntityId("a"), (EntityId("b"),)),
                LineageNode(EntityId("b"), (EntityId("a"),)),
            )
        )
    with pytest.raises(ValueError, match="unique"):
        validate_lineage_graph((source, source))
    with pytest.raises(ValueError, match="own parent"):
        LineageNode(EntityId("self"), (EntityId("self"),))


def test_serialization_policy_rejects_versions_and_required_field_gaps() -> None:
    payload = load("thickness_measurement_v1.json")
    payload["schema_version"] = 2
    with pytest.raises(UnsupportedSchemaVersionError):
        thickness_measurement_from_dict(payload)

    missing = load("material_boundary_exterior_v1.json")
    del missing["profile_id"]
    with pytest.raises(ValueError, match="profile_id"):
        material_boundary_revision_from_dict(missing)


def test_known_version_ignores_extensions_and_writes_canonical_shape() -> None:
    payload = load("thickness_measurement_v1.json")
    payload["future_note"] = "ignored extension"

    canonical = thickness_measurement_to_dict(thickness_measurement_from_dict(payload))

    assert "future_note" not in canonical


def test_public_api_exposes_material_stale_and_lineage_contracts() -> None:
    assert MaterialBoundaryRevision.__module__.endswith("material")
    assert ThicknessMeasurement.__module__.endswith("material")
    assert RasterEvidenceState.__module__.endswith("staleness")
    assert LineageNode.__module__.endswith("lineage")
