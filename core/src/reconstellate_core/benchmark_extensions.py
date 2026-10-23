"""Auditable overlap, external-backend and research-case benchmark contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from reconstellate_core.benchmarking import EvaluationMetricInput, NamedMetricValue
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.units import LengthUnit

BENCHMARK_EXTENSION_SCHEMA_VERSION = 1
SAMPLED_OVERLAP_METRIC_ID = "sampled_surface_overlap_f1"
SAMPLED_OVERLAP_METRIC_VERSION = "1.0"


class SampleWeighting(StrEnum):
    UNIFORM_FRAGMENT = "uniform_fragment"
    REFERENCE_POINT_COUNT = "reference_point_count"


@dataclass(frozen=True, slots=True)
class SampledFragmentSurface:
    fragment_id: EntityId
    points: tuple[Point3D, ...]

    def __post_init__(self) -> None:
        if not self.points:
            raise ValueError("Sampled fragment surface cannot be empty")


@dataclass(frozen=True, slots=True)
class SampledOverlapPolicy:
    distance_threshold: float
    length_unit: LengthUnit
    weighting: SampleWeighting = SampleWeighting.REFERENCE_POINT_COUNT
    schema_version: int = BENCHMARK_EXTENSION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != BENCHMARK_EXTENSION_SCHEMA_VERSION:
            raise ValueError("Unsupported sampled-overlap policy schema version")
        if not isfinite(self.distance_threshold) or self.distance_threshold <= 0.0:
            raise ValueError("Overlap distance threshold must be finite and positive")


@dataclass(frozen=True, slots=True)
class FragmentOverlapResult:
    fragment_id: EntityId
    precision: float
    recall: float
    f1: float
    predicted_sample_count: int
    reference_sample_count: int

    def __post_init__(self) -> None:
        if self.predicted_sample_count <= 0 or self.reference_sample_count <= 0:
            raise ValueError("Overlap sample counts must be positive")
        if any(not isfinite(value) or not 0.0 <= value <= 1.0 for value in self.values):
            raise ValueError("Overlap ratios must be finite and within [0, 1]")

    @property
    def values(self) -> tuple[float, float, float]:
        return self.precision, self.recall, self.f1


@dataclass(frozen=True, slots=True)
class SampledOverlapSummary:
    policy: SampledOverlapPolicy
    fragments: tuple[FragmentOverlapResult, ...]
    precision: float
    recall: float
    f1: float
    metric_id: str = SAMPLED_OVERLAP_METRIC_ID
    metric_version: str = SAMPLED_OVERLAP_METRIC_VERSION

    def __post_init__(self) -> None:
        ids = tuple(item.fragment_id for item in self.fragments)
        if not ids or ids != tuple(sorted(set(ids), key=str)):
            raise ValueError("Overlap fragments must be non-empty, unique and deterministic")
        if any(not isfinite(value) or not 0.0 <= value <= 1.0 for value in self.values):
            raise ValueError("Aggregate overlap ratios must be finite and within [0, 1]")

    @property
    def values(self) -> tuple[float, float, float]:
        return self.precision, self.recall, self.f1

    def as_metric_input(self) -> EvaluationMetricInput:
        return EvaluationMetricInput(
            metric_id=self.metric_id,
            metric_version=self.metric_version,
            values=(
                NamedMetricValue("distance_threshold", self.policy.distance_threshold),
                NamedMetricValue("f1", self.f1),
                NamedMetricValue("precision", self.precision),
                NamedMetricValue("recall", self.recall),
            ),
            unit=f"ratio; threshold_unit={self.policy.length_unit.value}",
            scope_ids=tuple(item.fragment_id for item in self.fragments),
        )


class CapabilityStatus(StrEnum):
    AVAILABLE = "available"
    BLOCKED = "blocked"
    UNVERIFIED = "unverified"


@dataclass(frozen=True, slots=True)
class BackendCapabilitySnapshot:
    backend_id: str
    backend_version: str
    environment_id: str
    status: CapabilityStatus
    checked_at: datetime
    evidence: str
    schema_version: int = BENCHMARK_EXTENSION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != BENCHMARK_EXTENSION_SCHEMA_VERSION:
            raise ValueError("Unsupported backend-capability schema version")
        for value, label in (
            (self.backend_id, "Backend id"),
            (self.backend_version, "Backend version"),
            (self.environment_id, "Environment id"),
            (self.evidence, "Capability evidence"),
        ):
            _validate_text(value, label)
        _validate_time(self.checked_at, "Capability snapshot")


@dataclass(frozen=True, slots=True)
class ComparativeBenchmarkPlan:
    id: EntityId
    case_ids: tuple[EntityId, ...]
    backend_ids: tuple[str, ...]
    metric_ids: tuple[str, ...]
    environment_policy: str
    created_at: datetime
    schema_version: int = BENCHMARK_EXTENSION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != BENCHMARK_EXTENSION_SCHEMA_VERSION:
            raise ValueError("Unsupported comparative-plan schema version")
        if self.case_ids != tuple(sorted(set(self.case_ids), key=str)) or not self.case_ids:
            raise ValueError("Comparison cases must be non-empty, unique and deterministic")
        if self.backend_ids != tuple(sorted(set(self.backend_ids))) or len(self.backend_ids) < 2:
            raise ValueError("Comparison requires at least two deterministic backend ids")
        if self.metric_ids != tuple(sorted(set(self.metric_ids))) or not self.metric_ids:
            raise ValueError("Comparison metrics must be non-empty, unique and deterministic")
        _validate_text(self.environment_policy, "Comparison environment policy")
        _validate_time(self.created_at, "Comparative plan")


@dataclass(frozen=True, slots=True)
class ComparativeBenchmarkReadiness:
    plan_id: EntityId
    ready: bool
    blockers: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.blockers != tuple(sorted(set(self.blockers))):
            raise ValueError("Readiness blockers must be unique and deterministic")
        if self.ready == bool(self.blockers):
            raise ValueError("Readiness must agree with blockers")


class GroundTruthStatus(StrEnum):
    UNCONFIRMED = "unconfirmed"
    CONFIRMED = "confirmed"


@dataclass(frozen=True, slots=True)
class ResearchAssetFingerprint:
    asset_id: str
    project_relative_path: str
    media_type: str
    byte_size: int
    sha256: str

    def __post_init__(self) -> None:
        for value, label in (
            (self.asset_id, "Research asset id"),
            (self.project_relative_path, "Research asset path"),
            (self.media_type, "Research asset media type"),
        ):
            _validate_text(value, label)
        if self.byte_size <= 0:
            raise ValueError("Research asset size must be positive")
        invalid_characters = any(character not in "0123456789abcdef" for character in self.sha256)
        if len(self.sha256) != 64 or invalid_characters:
            raise ValueError("Research asset SHA-256 must be lower-case hexadecimal")


@dataclass(frozen=True, slots=True)
class ResearchCaseCandidateManifest:
    id: EntityId
    name: str
    assets: tuple[ResearchAssetFingerprint, ...]
    subject_claim: str
    ground_truth_status: GroundTruthStatus
    independent_evidence_refs: tuple[str, ...]
    ground_truth_assembly_id: EntityId | None
    created_at: datetime
    schema_version: int = BENCHMARK_EXTENSION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != BENCHMARK_EXTENSION_SCHEMA_VERSION:
            raise ValueError("Unsupported research-candidate schema version")
        _validate_text(self.name, "Research candidate name")
        _validate_text(self.subject_claim, "Research candidate subject claim")
        asset_ids = tuple(item.asset_id for item in self.assets)
        if asset_ids != tuple(sorted(set(asset_ids))) or not asset_ids:
            raise ValueError("Research assets must be non-empty, unique and deterministic")
        if self.independent_evidence_refs != tuple(sorted(set(self.independent_evidence_refs))):
            raise ValueError("Evidence refs must be unique and deterministic")
        if self.ground_truth_status is GroundTruthStatus.UNCONFIRMED:
            if self.independent_evidence_refs or self.ground_truth_assembly_id is not None:
                raise ValueError("Unconfirmed candidate cannot carry claimed ground truth")
        elif not self.independent_evidence_refs or self.ground_truth_assembly_id is None:
            raise ValueError("Confirmed research case requires evidence and ground truth")
        _validate_time(self.created_at, "Research candidate")


@dataclass(frozen=True, slots=True)
class ResearchCaseReadiness:
    candidate_id: EntityId
    benchmark_eligible: bool
    blockers: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.blockers != tuple(sorted(set(self.blockers))):
            raise ValueError("Research readiness blockers must be unique and deterministic")
        if self.benchmark_eligible == bool(self.blockers):
            raise ValueError("Research readiness must agree with blockers")


def _validate_text(value: str, label: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be non-empty and trimmed")


def _validate_time(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} timestamp must be timezone-aware")
