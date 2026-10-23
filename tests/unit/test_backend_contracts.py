from __future__ import annotations

import pytest
from reconstellate_contracts.backends import (
    BackendIdentity,
    RasterCandidateProposal,
    RasterImageInput,
    RasterRequest,
    RasterResult,
    RegistrationCandidate,
)
from reconstellate_core.frames import CoordinateTransform2D
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.raster import PixelPoint, ProfileSectionSide
from reconstellate_core.units import LengthUnit


def make_transform() -> Transform3D:
    return Transform3D(
        id=EntityId.new(),
        source_frame_id=EntityId.new(),
        target_frame_id=EntityId.new(),
        translation=Point3D(0.0, 0.0, 0.0),
        rotation=Quaternion.identity(),
    )


def make_raster_request(**overrides) -> RasterRequest:
    raster_frame_id = EntityId("raster-frame")
    profile_frame_id = EntityId("profile-frame")
    values = {
        "evidence_id": EntityId("evidence"),
        "page_id": EntityId("page"),
        "profile_region_revision_id": EntityId("region-revision"),
        "axis_revision_id": EntityId("axis-revision"),
        "raster_frame_id": raster_frame_id,
        "profile_frame_id": profile_frame_id,
        "coordinate_transform": CoordinateTransform2D(
            EntityId("transform"),
            raster_frame_id,
            profile_frame_id,
            1.0,
            0.0,
            0.0,
            -1.0,
            0.0,
            100.0,
            Provenance("frame", "test"),
        ),
        "profile_unit": LengthUnit.PIXEL,
        "raster": RasterImageInput(100, 100, "image/png", b"png"),
        "region_top_left": PixelPoint(10.0, 10.0),
        "region_bottom_right": PixelPoint(90.0, 90.0),
        "axis_start": PixelPoint(50.0, 15.0),
        "axis_end": PixelPoint(50.0, 85.0),
        "section_side": ProfileSectionSide.RIGHT,
    }
    values.update(overrides)
    return RasterRequest(**values)


def test_backend_identity_requires_version() -> None:
    with pytest.raises(ValueError):
        BackendIdentity(id="open3d", version="")


def test_registration_candidate_validates_quality_values() -> None:
    provenance = Provenance(method_id="icp", implementation_id="test")
    with pytest.raises(ValueError):
        RegistrationCandidate(
            transform=make_transform(),
            residual=-1.0,
            confidence=0.5,
            provenance=provenance,
        )


def test_raster_backend_contract_supports_zero_or_many_ordered_candidates() -> None:
    evidence_id = EntityId("evidence")
    raster_frame_id = EntityId("raster-frame")
    profile_frame_id = EntityId("profile-frame")
    request = make_raster_request(
        evidence_id=evidence_id,
        raster_frame_id=raster_frame_id,
        profile_frame_id=profile_frame_id,
    )
    run_provenance = Provenance(
        "digitise.auto",
        "test-backend",
        parent_ids=(evidence_id,),
        implementation_version="1",
    )
    empty = RasterResult(evidence_id, run_provenance, ())
    profile = Profile2D(
        EntityId("candidate-geometry"),
        Curve2D((Point2D(0.0, 0.0), Point2D(1.0, 1.0))),
        LengthUnit.MILLIMETRE,
        profile_frame_id,
    )
    proposal = RasterCandidateProposal(profile, 1, run_provenance)

    assert request.profile_region_revision_id == EntityId("region-revision")
    assert empty.candidates == ()
    assert RasterResult(evidence_id, run_provenance, (proposal,)).candidates == (proposal,)


def test_raster_backend_contract_rejects_implicit_or_ambiguous_inputs() -> None:
    evidence_id = EntityId("evidence")
    provenance = Provenance(
        "digitise.auto",
        "test-backend",
        parent_ids=(evidence_id,),
        implementation_version="1",
    )
    with pytest.raises(ValueError, match="distinct"):
        make_raster_request(
            raster_frame_id=EntityId("same-frame"),
            profile_frame_id=EntityId("same-frame"),
        )
    with pytest.raises(ValueError, match="contiguous"):
        profile = Profile2D(
            EntityId("geometry"),
            Curve2D((Point2D(0.0, 0.0), Point2D(1.0, 1.0))),
            LengthUnit.PIXEL,
            EntityId("frame"),
        )
        RasterResult(
            evidence_id,
            provenance,
            (RasterCandidateProposal(profile, 2, provenance),),
        )


def test_raster_backend_parameters_and_versions_are_reproducible() -> None:
    with pytest.raises(ValueError, match="unique"):
        make_raster_request(
            parameters=(Parameter("threshold", 1), Parameter("threshold", 2)),
        )
    with pytest.raises(ValueError, match="canonical"):
        make_raster_request(
            parameters=(Parameter("z", 1), Parameter("a", 2)),
        )

    profile = Profile2D(
        EntityId("geometry-version-check"),
        Curve2D((Point2D(0.0, 0.0), Point2D(1.0, 1.0))),
        LengthUnit.PIXEL,
        EntityId("profile-frame"),
    )
    with pytest.raises(ValueError, match="implementation version"):
        RasterCandidateProposal(
            profile,
            1,
            Provenance(
                "digitise.auto",
                "backend",
                parent_ids=(EntityId("evidence"),),
            ),
        )
