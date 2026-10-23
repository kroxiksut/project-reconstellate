from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from reconstellate_core.geometry2d import CurveChain2D, Point2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_approximation import (
    ApproximationMethod,
    ApproximationTolerance,
    ApproximationVariantKind,
    BoundaryObservation,
    ProfileApproximationRequest,
    ProfileBoundaryRole,
)
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.units import LengthUnit
from reconstellate_services.profile_approximation import ProfileApproximationService
from reconstellate_services.profile_geometry_presentation import (
    ProfileGeometryLayerKind,
    ProfileGeometryPresentationService,
)

NOW = datetime(2026, 10, 5, 8, 0, tzinfo=UTC)


def eid(value: str) -> EntityId:
    return EntityId(value)


def ids() -> Callable[[], EntityId]:
    counter = 0

    def create() -> EntityId:
        nonlocal counter
        counter += 1
        return eid(f"generated-{counter}")

    return create


def request(
    method: ApproximationMethod = ApproximationMethod.MOVING_AVERAGE,
    tolerance: float = 0.4,
    extrapolation: float = 1.0,
) -> ProfileApproximationRequest:
    outer = CurveChain2D(
        (
            Point2D(10.0, 0.0),
            Point2D(10.4, 1.0),
            Point2D(9.8, 2.0),
            Point2D(10.5, 3.0),
            Point2D(10.2, 4.0),
        )
    )
    inner = CurveChain2D(
        (
            Point2D(8.0, 0.0),
            Point2D(8.7, 1.0),
            Point2D(8.4, 2.0),
            Point2D(9.4, 3.0),
            Point2D(8.7, 4.0),
        )
    )
    return ProfileApproximationRequest(
        id=eid("request"),
        observed_profile_id=eid("observed"),
        observed_revision_id=eid("observed-r1"),
        coordinate_frame_id=eid("frame"),
        unit=LengthUnit.MILLIMETRE,
        outer=BoundaryObservation(ProfileBoundaryRole.OUTER, outer),
        inner=BoundaryObservation(ProfileBoundaryRole.INNER, inner),
        method=method,
        tolerance=ApproximationTolerance(tolerance, alternative_count=3),
        parameters=(Parameter("sample_policy", "paired"),),
        extrapolation_distance=extrapolation,
        provenance=Provenance(
            method_id="request",
            implementation_id="test",
            parent_ids=(eid("observed-r1"),),
            created_at=NOW,
        ),
        created_at=NOW,
    )


@pytest.mark.parametrize(
    "method", (ApproximationMethod.MOVING_AVERAGE, ApproximationMethod.CATMULL_ROM)
)
def test_baseline_methods_return_tolerance_bounded_alternatives(
    method: ApproximationMethod,
) -> None:
    source = request(method=method, tolerance=0.2)
    result = ProfileApproximationService(clock=lambda: NOW, id_factory=ids()).approximate(source)

    assert len(result.alternatives) == 3
    assert tuple(item.ordinal for item in result.alternatives) == (1, 2, 3)
    assert all(
        residual.maximum <= source.tolerance.maximum_residual + 1e-12
        for alternative in result.alternatives
        for residual in alternative.residuals
    )
    assert source.outer.curve.points[1] == Point2D(10.4, 1.0)


def test_paired_variants_preserve_surfaces_and_non_monotonic_thickness() -> None:
    result = ProfileApproximationService(clock=lambda: NOW, id_factory=ids()).approximate(request())
    preserving = result.alternatives[0]
    independent = result.alternatives[1]

    assert preserving.variant_kind is ApproximationVariantKind.THICKNESS_GRADIENT_PRESERVING
    assert independent.variant_kind is ApproximationVariantKind.INDEPENDENTLY_SMOOTHED
    assert all(
        sample.approximated == pytest.approx(sample.observed)
        for sample in preserving.thickness_samples
    )
    values = tuple(sample.approximated for sample in independent.thickness_samples)
    assert values != tuple(sorted(values))
    assert tuple(item.role for item in independent.residuals) == (
        ProfileBoundaryRole.OUTER,
        ProfileBoundaryRole.INNER,
    )


def test_extrapolation_is_separate_and_uncertainty_bearing() -> None:
    source = request(extrapolation=2.0)
    alternative = (
        ProfileApproximationService(clock=lambda: NOW, id_factory=ids())
        .approximate(source)
        .alternatives[0]
    )

    assert len(alternative.extrapolated_segments) == 4
    assert alternative.outer.points[0] == source.outer.curve.points[0]
    assert all(item.uncertainty.note for item in alternative.extrapolated_segments)


def test_profile_editor_presents_observed_approximated_and_inferred_layers() -> None:
    source = request()
    alternative = (
        ProfileApproximationService(clock=lambda: NOW, id_factory=ids())
        .approximate(source)
        .alternatives[0]
    )
    presentation = ProfileGeometryPresentationService().create(
        source.observed_profile_id,
        (source.outer.curve, source.inner.curve),
        alternative,
    )

    assert presentation.observed.kind is ProfileGeometryLayerKind.OBSERVED
    assert presentation.observed.editable
    assert presentation.approximated is not None
    assert presentation.approximated.kind is ProfileGeometryLayerKind.APPROXIMATED
    assert not presentation.approximated.editable
    assert presentation.inferred is not None
    assert presentation.inferred.kind is ProfileGeometryLayerKind.INFERRED
    assert presentation.inferred.line_style == "dot"


def test_incomplete_profile_can_disable_extrapolation() -> None:
    source = request(extrapolation=0.0)
    result = ProfileApproximationService(clock=lambda: NOW, id_factory=ids()).approximate(source)

    assert all(not item.extrapolated_segments for item in result.alternatives)
