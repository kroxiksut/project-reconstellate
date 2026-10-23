from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from reconstellate_core.benchmark_extensions import (
    BackendCapabilitySnapshot,
    CapabilityStatus,
    ComparativeBenchmarkPlan,
    GroundTruthStatus,
    ResearchAssetFingerprint,
    ResearchCaseCandidateManifest,
    SampledFragmentSurface,
    SampledOverlapPolicy,
    SampleWeighting,
)
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.units import LengthUnit
from reconstellate_services.benchmark_extensions import (
    ComparativeBenchmarkPlanningService,
    ResearchCaseManifestService,
    SampledOverlapService,
)

NOW = datetime(2026, 10, 4, 20, 0, tzinfo=UTC)


def surface(fragment_id: str, *coordinates: tuple[float, float, float]) -> SampledFragmentSurface:
    return SampledFragmentSurface(
        EntityId(fragment_id),
        tuple(Point3D(*coordinate) for coordinate in coordinates),
    )


def test_sampled_overlap_is_directional_thresholded_and_weighted() -> None:
    reference = (
        surface("a", (0.0, 0.0, 0.0), (1.0, 0.0, 0.0)),
        surface("b", (0.0, 1.0, 0.0)),
    )
    predicted = (
        surface("a", (0.05, 0.0, 0.0), (10.0, 0.0, 0.0)),
        surface("b", (0.0, 1.05, 0.0)),
    )
    summary = SampledOverlapService().evaluate(
        predicted,
        reference,
        SampledOverlapPolicy(0.1, LengthUnit.MILLIMETRE),
    )

    assert summary.fragments[0].precision == pytest.approx(0.5)
    assert summary.fragments[0].recall == pytest.approx(0.5)
    assert summary.precision == pytest.approx(2.0 / 3.0)
    assert summary.recall == pytest.approx(2.0 / 3.0)
    assert summary.f1 == pytest.approx(2.0 / 3.0)
    metric = summary.as_metric_input()
    assert metric.metric_id == "sampled_surface_overlap_f1"
    assert metric.metric_version == "1.0"
    assert metric.unit == "ratio; threshold_unit=mm"


def test_overlap_supports_uniform_weighting_and_common_translation_invariance() -> None:
    reference = (
        surface("a", (0.0, 0.0, 0.0), (1.0, 0.0, 0.0)),
        surface("b", (0.0, 1.0, 0.0)),
    )
    predicted = (
        surface("a", (0.0, 0.0, 0.0), (9.0, 0.0, 0.0)),
        surface("b", (0.0, 1.0, 0.0)),
    )
    policy = SampledOverlapPolicy(
        0.01,
        LengthUnit.MILLIMETRE,
        weighting=SampleWeighting.UNIFORM_FRAGMENT,
    )
    service = SampledOverlapService()
    original = service.evaluate(predicted, reference, policy)

    def translate(items: tuple[SampledFragmentSurface, ...]) -> tuple[SampledFragmentSurface, ...]:
        return tuple(
            SampledFragmentSurface(
                item.fragment_id,
                tuple(
                    Point3D(point.x + 20.0, point.y - 7.0, point.z + 3.0) for point in item.points
                ),
            )
            for item in items
        )

    translated = service.evaluate(translate(predicted), translate(reference), policy)
    assert original == translated
    assert original.precision == pytest.approx(0.75)


def test_overlap_rejects_missing_fragments_and_invalid_threshold() -> None:
    with pytest.raises(ValueError, match="positive"):
        SampledOverlapPolicy(0.0, LengthUnit.MILLIMETRE)
    with pytest.raises(ValueError, match="identical fragments"):
        SampledOverlapService().evaluate(
            (surface("a", (0.0, 0.0, 0.0)),),
            (surface("b", (0.0, 0.0, 0.0)),),
            SampledOverlapPolicy(1.0, LengthUnit.MILLIMETRE),
        )


def capability(backend_id: str, status: CapabilityStatus) -> BackendCapabilitySnapshot:
    return BackendCapabilitySnapshot(
        backend_id=backend_id,
        backend_version="audited",
        environment_id="isolated-research-env",
        status=status,
        checked_at=NOW,
        evidence="captured diagnostic",
    )


def test_comparative_plan_reports_backend_and_case_blockers() -> None:
    plan = ComparativeBenchmarkPlan(
        id=EntityId("plan"),
        case_ids=(EntityId("controlled"), EntityId("repair-like")),
        backend_ids=("aafr", "icp", "teaser++"),
        metric_ids=("neighbour_consistency", "translation_rmse"),
        environment_policy="one commit-pinned isolated environment per backend",
        created_at=NOW,
    )
    readiness = ComparativeBenchmarkPlanningService().assess(
        plan,
        (
            capability("aafr", CapabilityStatus.BLOCKED),
            capability("icp", CapabilityStatus.AVAILABLE),
            capability("teaser++", CapabilityStatus.UNVERIFIED),
        ),
        (EntityId("controlled"),),
    )

    assert not readiness.ready
    assert len(readiness.blockers) == 3
    assert any("repair-like" in blocker for blocker in readiness.blockers)
    assert any("aafr is blocked" in blocker for blocker in readiness.blockers)
    assert any("teaser++ is unverified" in blocker for blocker in readiness.blockers)


def test_comparative_plan_is_ready_only_with_all_inputs() -> None:
    plan = ComparativeBenchmarkPlan(
        id=EntityId("plan"),
        case_ids=(EntityId("controlled"),),
        backend_ids=("icp", "teaser++"),
        metric_ids=("sampled_surface_overlap_f1",),
        environment_policy="pinned",
        created_at=NOW,
    )
    readiness = ComparativeBenchmarkPlanningService().assess(
        plan,
        (
            capability("icp", CapabilityStatus.AVAILABLE),
            capability("teaser++", CapabilityStatus.AVAILABLE),
        ),
        plan.case_ids,
    )
    assert readiness.ready
    assert readiness.blockers == ()


def test_research_candidate_hashes_assets_and_stays_benchmark_ineligible(tmp_path: Path) -> None:
    first = tmp_path / "first.ply"
    second = tmp_path / "second.stl"
    first.write_bytes(b"ply\nfragment-one")
    second.write_bytes(b"solid fragment-two")
    service = ResearchCaseManifestService(
        clock=lambda: NOW,
        id_factory=lambda: EntityId("tvorogovo-candidate"),
    )
    candidate = service.create_unconfirmed_candidate(
        tmp_path,
        name="Tvorogovo B120 candidate",
        subject_claim="Filenames suggest a shared B120 context; this is not ground truth.",
        assets=(
            ("shoulder", first, "model/ply"),
            ("base", second, "model/stl"),
        ),
    )

    assert tuple(item.asset_id for item in candidate.assets) == ("base", "shoulder")
    assert all(len(item.sha256) == 64 for item in candidate.assets)
    assert candidate.ground_truth_status is GroundTruthStatus.UNCONFIRMED
    readiness = service.assess(candidate)
    assert not readiness.benchmark_eligible
    assert len(readiness.blockers) == 3


def test_confirmed_research_case_requires_evidence_and_ground_truth() -> None:
    asset = ResearchAssetFingerprint("a", "assets/a.ply", "model/ply", 1, "0" * 64)
    with pytest.raises(ValueError, match="requires evidence"):
        ResearchCaseCandidateManifest(
            id=EntityId("case"),
            name="Invalid confirmed case",
            assets=(asset,),
            subject_claim="Manually verified relationship",
            ground_truth_status=GroundTruthStatus.CONFIRMED,
            independent_evidence_refs=(),
            ground_truth_assembly_id=None,
            created_at=NOW,
        )


def test_research_candidate_rejects_asset_outside_project_root(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-research-asset.ply"
    outside.write_bytes(b"temporary")
    try:
        with pytest.raises(ValueError, match="inside the project root"):
            ResearchCaseManifestService().create_unconfirmed_candidate(
                tmp_path,
                name="Candidate",
                subject_claim="Unconfirmed claim",
                assets=(("outside", outside, "model/ply"),),
            )
    finally:
        outside.unlink()
