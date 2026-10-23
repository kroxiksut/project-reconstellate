"""Dependency-free benchmark overlap, readiness and research-manifest services."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from reconstellate_core.benchmark_extensions import (
    BackendCapabilitySnapshot,
    CapabilityStatus,
    ComparativeBenchmarkPlan,
    ComparativeBenchmarkReadiness,
    FragmentOverlapResult,
    GroundTruthStatus,
    ResearchAssetFingerprint,
    ResearchCaseCandidateManifest,
    ResearchCaseReadiness,
    SampledFragmentSurface,
    SampledOverlapPolicy,
    SampledOverlapSummary,
    SampleWeighting,
)
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId


class SampledOverlapService:
    """Compare frozen point samples without claiming mesh-area or Q_pos equivalence."""

    def evaluate(
        self,
        predicted: tuple[SampledFragmentSurface, ...],
        reference: tuple[SampledFragmentSurface, ...],
        policy: SampledOverlapPolicy,
    ) -> SampledOverlapSummary:
        predicted_by_id = self._index(predicted, "Predicted")
        reference_by_id = self._index(reference, "Reference")
        if set(predicted_by_id) != set(reference_by_id):
            raise ValueError("Predicted and reference surfaces must cover identical fragments")

        results: list[FragmentOverlapResult] = []
        for fragment_id in sorted(reference_by_id, key=str):
            predicted_points = predicted_by_id[fragment_id].points
            reference_points = reference_by_id[fragment_id].points
            precision = self._coverage(
                predicted_points, reference_points, policy.distance_threshold
            )
            recall = self._coverage(reference_points, predicted_points, policy.distance_threshold)
            results.append(
                FragmentOverlapResult(
                    fragment_id=fragment_id,
                    precision=precision,
                    recall=recall,
                    f1=self._f1(precision, recall),
                    predicted_sample_count=len(predicted_points),
                    reference_sample_count=len(reference_points),
                )
            )

        weights = (
            tuple(1.0 for _ in results)
            if policy.weighting is SampleWeighting.UNIFORM_FRAGMENT
            else tuple(float(item.reference_sample_count) for item in results)
        )
        precision = self._weighted(tuple(item.precision for item in results), weights)
        recall = self._weighted(tuple(item.recall for item in results), weights)
        return SampledOverlapSummary(
            policy=policy,
            fragments=tuple(results),
            precision=precision,
            recall=recall,
            f1=self._f1(precision, recall),
        )

    @staticmethod
    def _index(
        surfaces: tuple[SampledFragmentSurface, ...], label: str
    ) -> dict[EntityId, SampledFragmentSurface]:
        result = {item.fragment_id: item for item in surfaces}
        if not surfaces or len(result) != len(surfaces):
            raise ValueError(f"{label} surfaces must be non-empty and unique")
        return result

    @classmethod
    def _coverage(
        cls,
        queries: tuple[Point3D, ...],
        targets: tuple[Point3D, ...],
        threshold: float,
    ) -> float:
        threshold_squared = threshold * threshold
        matched = sum(
            any(cls._squared_distance(query, target) <= threshold_squared for target in targets)
            for query in queries
        )
        return matched / len(queries)

    @staticmethod
    def _squared_distance(first: Point3D, second: Point3D) -> float:
        return (first.x - second.x) ** 2 + (first.y - second.y) ** 2 + (first.z - second.z) ** 2

    @staticmethod
    def _weighted(values: tuple[float, ...], weights: tuple[float, ...]) -> float:
        weighted_sum = sum(value * weight for value, weight in zip(values, weights, strict=True))
        return weighted_sum / sum(weights)

    @staticmethod
    def _f1(precision: float, recall: float) -> float:
        return 0.0 if precision + recall == 0.0 else 2.0 * precision * recall / (precision + recall)


class ComparativeBenchmarkPlanningService:
    def assess(
        self,
        plan: ComparativeBenchmarkPlan,
        capabilities: tuple[BackendCapabilitySnapshot, ...],
        available_case_ids: Iterable[EntityId],
    ) -> ComparativeBenchmarkReadiness:
        available_cases = set(available_case_ids)
        by_backend = {item.backend_id: item for item in capabilities}
        if len(by_backend) != len(capabilities):
            raise ValueError("Capability snapshots must be unique by backend")
        blockers = [
            f"missing benchmark case: {case_id}"
            for case_id in plan.case_ids
            if case_id not in available_cases
        ]
        for backend_id in plan.backend_ids:
            capability = by_backend.get(backend_id)
            if capability is None:
                blockers.append(f"missing capability snapshot: {backend_id}")
            elif capability.status is not CapabilityStatus.AVAILABLE:
                blockers.append(
                    f"backend {backend_id} is {capability.status.value}: {capability.evidence}"
                )
        ordered = tuple(sorted(blockers))
        return ComparativeBenchmarkReadiness(plan.id, not ordered, ordered)


class ResearchCaseManifestService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_unconfirmed_candidate(
        self,
        project_root: Path,
        *,
        name: str,
        subject_claim: str,
        assets: tuple[tuple[str, Path, str], ...],
    ) -> ResearchCaseCandidateManifest:
        root = project_root.resolve()
        fingerprints = []
        for asset_id, path, media_type in assets:
            resolved = path.resolve()
            try:
                relative = resolved.relative_to(root)
            except ValueError as error:
                raise ValueError("Research assets must remain inside the project root") from error
            if not resolved.is_file():
                raise ValueError(f"Research asset does not exist: {relative.as_posix()}")
            fingerprints.append(
                ResearchAssetFingerprint(
                    asset_id=asset_id,
                    project_relative_path=relative.as_posix(),
                    media_type=media_type,
                    byte_size=resolved.stat().st_size,
                    sha256=self._hash_file(resolved),
                )
            )
        return ResearchCaseCandidateManifest(
            id=self._id_factory(),
            name=name,
            assets=tuple(sorted(fingerprints, key=lambda item: item.asset_id)),
            subject_claim=subject_claim,
            ground_truth_status=GroundTruthStatus.UNCONFIRMED,
            independent_evidence_refs=(),
            ground_truth_assembly_id=None,
            created_at=self._clock(),
        )

    @staticmethod
    def assess(candidate: ResearchCaseCandidateManifest) -> ResearchCaseReadiness:
        blockers: list[str] = []
        if candidate.ground_truth_status is not GroundTruthStatus.CONFIRMED:
            blockers.append("ground truth is not independently confirmed")
        if not candidate.independent_evidence_refs:
            blockers.append("independent evidence reference is missing")
        if candidate.ground_truth_assembly_id is None:
            blockers.append("versioned ground-truth assembly is missing")
        ordered = tuple(sorted(blockers))
        return ResearchCaseReadiness(candidate.id, not ordered, ordered)

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = sha256()
        with path.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()
