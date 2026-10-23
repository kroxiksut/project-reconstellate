"""Application orchestration for replaceable automatic raster backends."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from math import isfinite
from typing import Protocol

from reconstellate_contracts.backends import (
    RasterBackend,
    RasterCandidateProposal,
    RasterRequest,
    RasterResult,
)
from reconstellate_core.digitisation import (
    RasterDigitisationOutcome,
    RasterDigitisationRun,
    RasterProfileCandidate,
    validate_candidate_set,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, ScalarParameter
from reconstellate_core.raster import ProfileSectionSide
from reconstellate_core.sources import SourceAvailability

from reconstellate_services.repositories import ProfileGraphRepository


class RasterBackendContractError(ValueError):
    """Raised when a backend result disagrees with the frozen request or identity."""


class RasterDigitisationDecodeError(RuntimeError):
    """Raised when frozen raster bytes cannot be decoded as declared."""


class RasterDigitisationUnavailableError(RuntimeError):
    """Raised when the selected optional backend cannot run in this installation."""


class RasterParameterKind(StrEnum):
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    CHOICE = "choice"


@dataclass(frozen=True, slots=True)
class RasterParameterSpec:
    """Backend-supplied parameter metadata; widgets do not encode algorithm knowledge."""

    name: str
    label: str
    description: str
    kind: RasterParameterKind
    default: int | float | bool | str
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    advanced: bool = False

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.label.strip() or not self.description.strip():
            raise ValueError("Raster parameter identity and presentation must not be empty")
        if (self.minimum is None) != (self.maximum is None):
            raise ValueError("Raster parameter range requires both minimum and maximum")
        if self.minimum is not None and (
            not isfinite(self.minimum)
            or self.maximum is None
            or not isfinite(self.maximum)
            or self.minimum > self.maximum
        ):
            raise ValueError("Raster parameter range is invalid")
        if self.kind is RasterParameterKind.CHOICE:
            if not self.choices or len(self.choices) != len(set(self.choices)):
                raise ValueError("Choice parameter requires unique options")
        elif self.choices:
            raise ValueError("Only choice parameters may define options")
        self.validate(self.default)

    def validate(self, value: object) -> None:
        if self.kind is RasterParameterKind.BOOLEAN:
            if not isinstance(value, bool):
                raise ValueError(f"{self.label} requires a boolean value")
            return
        if self.kind is RasterParameterKind.CHOICE:
            if not isinstance(value, str) or value not in self.choices:
                raise ValueError(f"{self.label} requires one of: {', '.join(self.choices)}")
            return
        if self.kind is RasterParameterKind.INTEGER:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{self.label} requires an integer value")
            numeric = float(value)
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{self.label} requires a numeric value")
            numeric = float(value)
        if not isfinite(numeric):
            raise ValueError(f"{self.label} must be finite")
        if self.minimum is not None and (
            numeric < self.minimum or self.maximum is None or numeric > self.maximum
        ):
            raise ValueError(f"{self.label} must be between {self.minimum:g} and {self.maximum:g}")


@dataclass(frozen=True, slots=True)
class RasterDigitisationCapability:
    backend_id: str
    backend_version: str
    parameters: tuple[RasterParameterSpec, ...] = ()

    def __post_init__(self) -> None:
        if not self.backend_id.strip() or not self.backend_version.strip():
            raise ValueError("Raster backend identity/version must not be empty")
        names = tuple(item.name for item in self.parameters)
        if names != tuple(sorted(names)) or len(names) != len(set(names)):
            raise ValueError("Raster parameter specs must be unique and canonically ordered")

    def effective_parameters(self, values: Mapping[str, ScalarParameter]) -> tuple[Parameter, ...]:
        expected = {item.name for item in self.parameters}
        if set(values) != expected:
            raise ValueError("Effective raster parameters do not match backend capability")
        result = []
        for spec in self.parameters:
            value = values[spec.name]
            spec.validate(value)
            result.append(Parameter(spec.name, value))
        return tuple(result)


class RasterDigitisationReadinessCode(StrEnum):
    READY = "ready"
    NO_PROFILE_ROI = "no_profile_roi"
    SOURCE_UNAVAILABLE = "source_unavailable"
    AXIS_REQUIRED = "axis_required"
    CALIBRATION_REQUIRED = "calibration_required"
    BACKEND_UNAVAILABLE = "backend_unavailable"


@dataclass(frozen=True, slots=True)
class RasterDigitisationReadiness:
    code: RasterDigitisationReadinessCode
    message: str

    @property
    def ready(self) -> bool:
        return self.code is RasterDigitisationReadinessCode.READY


def assess_raster_digitisation_readiness(
    *,
    source_availability: SourceAvailability | None,
    profile_region_revision_id: EntityId | None,
    axis_revision_id: EntityId | None,
    calibration_revision_id: EntityId | None,
    pixel_only: bool,
    capability: RasterDigitisationCapability | None,
) -> RasterDigitisationReadiness:
    if profile_region_revision_id is None:
        return RasterDigitisationReadiness(
            RasterDigitisationReadinessCode.NO_PROFILE_ROI,
            "Select a profile ROI.",
        )
    if source_availability is not SourceAvailability.AVAILABLE:
        return RasterDigitisationReadiness(
            RasterDigitisationReadinessCode.SOURCE_UNAVAILABLE,
            "Source must be available and content-identical; check or relink it.",
        )
    if axis_revision_id is None:
        return RasterDigitisationReadiness(
            RasterDigitisationReadinessCode.AXIS_REQUIRED,
            "Save a directed profile axis and technical section side.",
        )
    if calibration_revision_id is None and not pixel_only:
        return RasterDigitisationReadiness(
            RasterDigitisationReadinessCode.CALIBRATION_REQUIRED,
            "Choose a calibration or explicitly enable pixel-only research mode.",
        )
    if capability is None:
        return RasterDigitisationReadiness(
            RasterDigitisationReadinessCode.BACKEND_UNAVAILABLE,
            "No raster digitisation backend is configured in this installation.",
        )
    return RasterDigitisationReadiness(
        RasterDigitisationReadinessCode.READY,
        "Ready to run digitisation with frozen ROI, calibration, axis and parameters.",
    )


@dataclass(frozen=True, slots=True)
class RasterDigitisationLaunchSnapshot:
    page_id: EntityId
    profile_region_id: EntityId
    profile_region_revision_id: EntityId
    axis_id: EntityId
    axis_revision_id: EntityId
    section_side: ProfileSectionSide
    calibration_id: EntityId | None
    calibration_revision_id: EntityId | None
    pixel_only: bool
    backend_id: str
    backend_version: str
    parameters: tuple[Parameter, ...]
    request: RasterRequest | None = None
    source_id: EntityId | None = None

    def __post_init__(self) -> None:
        calibrated = self.calibration_id is not None or self.calibration_revision_id is not None
        if calibrated != (
            self.calibration_id is not None and self.calibration_revision_id is not None
        ):
            raise ValueError("Calibration launch context requires stable and revision ids")
        if calibrated == self.pixel_only:
            raise ValueError("Launch must choose exactly one of calibration or pixel-only mode")
        if not self.backend_id.strip() or not self.backend_version.strip():
            raise ValueError("Launch backend identity/version must not be empty")
        names = tuple(parameter.name for parameter in self.parameters)
        if names != tuple(sorted(names)):
            raise ValueError("Launch parameters must use canonical name order")
        if self.request is not None:
            if (
                self.request.page_id != self.page_id
                or self.request.profile_region_revision_id != self.profile_region_revision_id
                or self.request.axis_revision_id != self.axis_revision_id
            ):
                raise ValueError("Frozen raster request does not match the launch evidence")


@dataclass(frozen=True, slots=True)
class PreparedRasterDigitisation:
    snapshot: RasterDigitisationLaunchSnapshot
    run: RasterDigitisationRun
    candidates: tuple[RasterProfileCandidate, ...]
    ambiguous: bool = False
    diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        validate_candidate_set(self.run, self.candidates)
        if (
            self.run.provenance.implementation_id != self.snapshot.backend_id
            or self.run.provenance.implementation_version != self.snapshot.backend_version
        ):
            raise ValueError("Prepared run backend identity does not match the frozen launch")
        run_parameters = {
            parameter.name: parameter.value for parameter in self.run.provenance.parameters
        }
        if any(
            run_parameters.get(parameter.name) != parameter.value
            for parameter in self.snapshot.parameters
        ):
            raise ValueError("Prepared run does not preserve the frozen launch parameters")
        if self.ambiguous and len(self.candidates) < 2:
            raise ValueError("Ambiguous outcome requires at least two candidates")
        if any(not item.strip() for item in self.diagnostics):
            raise ValueError("Digitisation diagnostics must not contain empty messages")


class RasterDigitisationLaunchPort(Protocol):
    """Split worker-safe preparation from UI-thread persistence."""

    def capability(self) -> RasterDigitisationCapability | None: ...

    def prepare(
        self,
        snapshot: RasterDigitisationLaunchSnapshot,
        report: Callable[[str, str, int | None, int | None], None] | None = None,
        cancellation_requested: Callable[[], bool] | None = None,
    ) -> PreparedRasterDigitisation: ...

    def persist(self, prepared: PreparedRasterDigitisation) -> None: ...


class AutomaticRasterDigitisationService:
    """Run one backend and atomically persist its immutable candidate set."""

    def __init__(
        self,
        repository: ProfileGraphRepository,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))

    def run(
        self,
        request: RasterRequest,
        backend: RasterBackend,
    ) -> tuple[RasterDigitisationRun, tuple[RasterProfileCandidate, ...]]:
        run, candidates = self.prepare(request, backend)
        self.persist(run, candidates)
        return run, candidates

    def prepare(
        self,
        request: RasterRequest,
        backend: RasterBackend,
        execute: Callable[[RasterRequest], RasterResult] | None = None,
    ) -> tuple[RasterDigitisationRun, tuple[RasterProfileCandidate, ...]]:
        """Compute and validate a run without touching the project repository."""

        started_at = self._clock()
        result = backend.digitise(request) if execute is None else execute(request)
        completed_at = self._clock()
        if result.evidence_id != request.evidence_id:
            raise RasterBackendContractError("Backend result evidence does not match the request")
        self._validate_provenance_identity(
            result.run_provenance.implementation_id,
            result.run_provenance.implementation_version,
            backend,
        )
        request_parameters = {parameter.name: parameter.value for parameter in request.parameters}
        result_parameters = {
            parameter.name: parameter.value for parameter in result.run_provenance.parameters
        }
        if any(result_parameters.get(name) != value for name, value in request_parameters.items()):
            raise RasterBackendContractError(
                "Backend run provenance does not preserve every request parameter"
            )
        run_id = EntityId.new()
        candidate_ids = tuple(EntityId.new() for _ in result.candidates)
        outcome = (
            RasterDigitisationOutcome.COMPLETED
            if result.candidates
            else RasterDigitisationOutcome.NO_CANDIDATES
        )
        run = RasterDigitisationRun(
            run_id,
            request.evidence_id,
            result.run_provenance,
            started_at,
            completed_at,
            outcome,
            candidate_ids,
        )
        candidates = tuple(
            self._candidate_from_proposal(candidate_id, run_id, request, backend, proposal)
            for candidate_id, proposal in zip(candidate_ids, result.candidates, strict=True)
        )
        return run, candidates

    def persist(
        self,
        run: RasterDigitisationRun,
        candidates: tuple[RasterProfileCandidate, ...],
    ) -> None:
        """Atomically persist one already validated immutable candidate set."""

        validate_candidate_set(run, candidates)
        self._repository.save_run_with_candidates(run, candidates)

    @staticmethod
    def _candidate_from_proposal(
        candidate_id: EntityId,
        run_id: EntityId,
        request: RasterRequest,
        backend: RasterBackend,
        proposal: RasterCandidateProposal,
    ) -> RasterProfileCandidate:
        AutomaticRasterDigitisationService._validate_provenance_identity(
            proposal.provenance.implementation_id,
            proposal.provenance.implementation_version,
            backend,
        )
        if proposal.profile.coordinate_frame_id != request.profile_frame_id:
            raise RasterBackendContractError("Candidate profile uses the wrong coordinate frame")
        if proposal.profile.unit is not request.profile_unit:
            raise RasterBackendContractError("Candidate profile uses the wrong length unit")
        request_parameter_names = {parameter.name for parameter in request.parameters}
        candidate_parameter_names = {parameter.name for parameter in proposal.provenance.parameters}
        if request_parameter_names & candidate_parameter_names:
            raise RasterBackendContractError(
                "Candidate-specific provenance duplicates shared request parameters"
            )
        provenance = replace(
            proposal.provenance,
            parent_ids=tuple((*proposal.provenance.parent_ids, run_id)),
        )
        return RasterProfileCandidate(
            candidate_id,
            run_id,
            request.evidence_id,
            proposal.profile,
            proposal.rank,
            provenance,
            proposal.raw_score,
        )

    @staticmethod
    def _validate_provenance_identity(
        implementation_id: str,
        implementation_version: str | None,
        backend: RasterBackend,
    ) -> None:
        if (
            implementation_id != backend.identity.id
            or implementation_version != backend.identity.version
        ):
            raise RasterBackendContractError(
                "Backend provenance identity/version does not match the selected backend"
            )
