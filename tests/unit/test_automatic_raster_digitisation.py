from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest
from reconstellate_contracts.backends import (
    BackendIdentity,
    RasterCandidateProposal,
    RasterImageInput,
    RasterRequest,
    RasterResult,
)
from reconstellate_core.frames import CoordinateTransform2D
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.raster import PixelPoint, ProfileSectionSide
from reconstellate_core.sources import SourceAvailability
from reconstellate_core.units import LengthUnit
from reconstellate_services.automatic_raster_digitisation import (
    AutomaticRasterDigitisationService,
    PreparedRasterDigitisation,
    RasterBackendContractError,
    RasterDigitisationCapability,
    RasterDigitisationLaunchSnapshot,
    RasterDigitisationReadinessCode,
    RasterParameterKind,
    RasterParameterSpec,
    assess_raster_digitisation_readiness,
)
from reconstellate_services.repositories import ProfileGraphRepository


def make_request() -> RasterRequest:
    raster_frame = EntityId("raster-frame")
    profile_frame = EntityId("profile-frame")
    return RasterRequest(
        evidence_id=EntityId("evidence"),
        page_id=EntityId("page"),
        profile_region_revision_id=EntityId("region-revision"),
        axis_revision_id=EntityId("axis-revision"),
        raster_frame_id=raster_frame,
        profile_frame_id=profile_frame,
        coordinate_transform=CoordinateTransform2D(
            EntityId("transform"),
            raster_frame,
            profile_frame,
            0.1,
            0.0,
            0.0,
            -0.1,
            0.0,
            10.0,
            Provenance("frame", "test"),
        ),
        profile_unit=LengthUnit.MILLIMETRE,
        raster=RasterImageInput(100, 100, "image/png", b"png"),
        region_top_left=PixelPoint(10.0, 10.0),
        region_bottom_right=PixelPoint(90.0, 90.0),
        axis_start=PixelPoint(50.0, 15.0),
        axis_end=PixelPoint(50.0, 85.0),
        section_side=ProfileSectionSide.RIGHT,
        parameters=(Parameter("threshold", 127),),
    )


class RecordingRepository:
    def __init__(self) -> None:
        self.saved = None

    def save_run_with_candidates(self, run, candidates) -> None:
        self.saved = (run, candidates)


class FakeBackend:
    identity = BackendIdentity("fake-raster", "1")

    def __init__(self, result: RasterResult) -> None:
        self._result = result

    def digitise(self, request: RasterRequest) -> RasterResult:
        assert request.raster.image_bytes == b"png"
        return self._result


def provenance(
    evidence_id: EntityId,
    implementation_id: str = "fake-raster",
    *,
    include_parameters: bool = True,
) -> Provenance:
    return Provenance(
        "digitise.auto",
        implementation_id,
        parent_ids=(evidence_id,),
        implementation_version="1",
        parameters=(Parameter("threshold", 127),) if include_parameters else (),
    )


def clock() -> Callable[[], datetime]:
    values = iter(
        (
            datetime(2026, 10, 3, 0, 0, tzinfo=UTC),
            datetime(2026, 10, 3, 0, 0, tzinfo=UTC) + timedelta(seconds=1),
        )
    )
    return lambda: next(values)


def test_service_persists_backend_candidates_as_one_immutable_run() -> None:
    request = make_request()
    candidate_provenance = provenance(request.evidence_id, include_parameters=False)
    profile = Profile2D(
        EntityId("profile"),
        Curve2D((Point2D(1.0, 1.0), Point2D(2.0, 2.0))),
        LengthUnit.MILLIMETRE,
        request.profile_frame_id,
    )
    result = RasterResult(
        request.evidence_id,
        provenance(request.evidence_id),
        (RasterCandidateProposal(profile, 1, candidate_provenance),),
    )
    repository = RecordingRepository()
    service = AutomaticRasterDigitisationService(cast(ProfileGraphRepository, repository), clock())

    run, candidates = service.run(request, FakeBackend(result))

    assert repository.saved == (run, candidates)
    assert run.candidate_ids == (candidates[0].id,)
    assert candidates[0].run_id == run.id
    assert candidates[0].provenance.parent_ids == (
        request.evidence_id,
        run.id,
    )


def test_service_can_prepare_without_repository_access_then_persist() -> None:
    request = make_request()
    result = RasterResult(request.evidence_id, provenance(request.evidence_id), ())
    repository = RecordingRepository()
    service = AutomaticRasterDigitisationService(cast(ProfileGraphRepository, repository), clock())

    run, candidates = service.prepare(request, FakeBackend(result))

    assert repository.saved is None
    service.persist(run, candidates)
    assert repository.saved == (run, candidates)


def test_service_persists_reproducible_no_candidate_outcome() -> None:
    request = make_request()
    result = RasterResult(request.evidence_id, provenance(request.evidence_id), ())
    repository = RecordingRepository()
    service = AutomaticRasterDigitisationService(cast(ProfileGraphRepository, repository), clock())

    run, candidates = service.run(request, FakeBackend(result))

    assert run.outcome.value == "no_candidates"
    assert candidates == ()
    assert repository.saved == (run, ())


def test_service_rejects_backend_identity_mismatch_without_persistence() -> None:
    request = make_request()
    result = RasterResult(
        request.evidence_id,
        provenance(request.evidence_id, "unexpected-backend"),
        (),
    )
    repository = RecordingRepository()
    service = AutomaticRasterDigitisationService(cast(ProfileGraphRepository, repository), clock())

    with pytest.raises(RasterBackendContractError, match="identity/version"):
        service.run(request, FakeBackend(result))

    assert repository.saved is None


def test_parameter_capability_validates_and_canonicalises_effective_values() -> None:
    capability = RasterDigitisationCapability(
        "fake-raster",
        "1",
        (
            RasterParameterSpec(
                "cleanup",
                "Cleanup",
                "Enable cleanup.",
                RasterParameterKind.BOOLEAN,
                True,
            ),
            RasterParameterSpec(
                "threshold",
                "Threshold",
                "Binary threshold.",
                RasterParameterKind.INTEGER,
                127,
                0,
                255,
            ),
        ),
    )

    assert capability.effective_parameters({"threshold": 100, "cleanup": False}) == (
        Parameter("cleanup", False),
        Parameter("threshold", 100),
    )
    with pytest.raises(ValueError, match="between"):
        capability.effective_parameters({"threshold": 300, "cleanup": False})
    with pytest.raises(ValueError, match="canonically ordered"):
        RasterDigitisationCapability(
            "fake-raster",
            "1",
            tuple(reversed(capability.parameters)),
        )


@pytest.mark.parametrize(
    ("availability", "profile", "axis", "calibration", "pixel_only", "capability", "code"),
    (
        (None, None, None, None, False, None, RasterDigitisationReadinessCode.NO_PROFILE_ROI),
        (
            SourceAvailability.MISSING,
            EntityId("region-revision"),
            None,
            None,
            False,
            None,
            RasterDigitisationReadinessCode.SOURCE_UNAVAILABLE,
        ),
        (
            SourceAvailability.AVAILABLE,
            EntityId("region-revision"),
            None,
            None,
            False,
            None,
            RasterDigitisationReadinessCode.AXIS_REQUIRED,
        ),
        (
            SourceAvailability.AVAILABLE,
            EntityId("region-revision"),
            EntityId("axis-revision"),
            None,
            False,
            None,
            RasterDigitisationReadinessCode.CALIBRATION_REQUIRED,
        ),
        (
            SourceAvailability.AVAILABLE,
            EntityId("region-revision"),
            EntityId("axis-revision"),
            None,
            True,
            None,
            RasterDigitisationReadinessCode.BACKEND_UNAVAILABLE,
        ),
    ),
)
def test_readiness_reports_one_actionable_blocker(
    availability,
    profile,
    axis,
    calibration,
    pixel_only,
    capability,
    code,
) -> None:
    result = assess_raster_digitisation_readiness(
        source_availability=availability,
        profile_region_revision_id=profile,
        axis_revision_id=axis,
        calibration_revision_id=calibration,
        pixel_only=pixel_only,
        capability=capability,
    )

    assert result.code is code
    assert not result.ready


def test_launch_snapshot_and_prepared_outcome_preserve_frozen_inputs() -> None:
    request = make_request()
    result = RasterResult(request.evidence_id, provenance(request.evidence_id), ())
    repository = RecordingRepository()
    service = AutomaticRasterDigitisationService(cast(ProfileGraphRepository, repository), clock())
    run, candidates = service.run(request, FakeBackend(result))
    snapshot = RasterDigitisationLaunchSnapshot(
        request.page_id,
        EntityId("region"),
        request.profile_region_revision_id,
        EntityId("axis"),
        request.axis_revision_id,
        request.section_side,
        None,
        None,
        True,
        "fake-raster",
        "1",
        request.parameters,
    )

    prepared = PreparedRasterDigitisation(snapshot, run, candidates, diagnostics=("clean",))

    assert prepared.snapshot is snapshot
    assert prepared.candidates == ()
    with pytest.raises(ValueError, match="exactly one"):
        replace(
            snapshot,
            calibration_id=EntityId("calibration"),
            calibration_revision_id=EntityId("calibration-revision"),
            pixel_only=True,
        )
    with pytest.raises(ValueError, match="at least two"):
        replace(prepared, ambiguous=True)
