from __future__ import annotations

from datetime import UTC, datetime

import pytest
from reconstellate_core.benchmarking_serialization import (
    benchmark_case_from_dict,
    benchmark_case_to_dict,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.synthetic_benchmarking import ControlledSurfaceScenario
from reconstellate_core.synthetic_fracture import FracturePartitionMode
from reconstellate_services.synthetic_benchmarking import (
    SyntheticSurfaceBenchmarkService,
)
from reconstellate_services.synthetic_fracture import SyntheticFractureService

NOW = datetime(2026, 10, 4, 18, 0, tzinfo=UTC)


def id_factory(prefix: str):
    identifiers = iter(EntityId(f"{prefix}-{index:03d}") for index in range(100))
    return lambda: next(identifiers)


def surface_fixture(
    scenario: ControlledSurfaceScenario = ControlledSurfaceScenario.RING_BASE,
):
    service = SyntheticSurfaceBenchmarkService(
        clock=lambda: NOW,
        id_factory=id_factory("surface"),
    )
    definition = service.create_controlled_definition(
        scenario,
        source_template_id=EntityId("surface-template"),
        angular_sample_count=12,
        radial_noise_amplitude=0.05,
        noise_seed=17,
    )
    return service.generate(definition)


def fracture_fixture(
    mode: FracturePartitionMode,
    scenario: ControlledSurfaceScenario = ControlledSurfaceScenario.RING_BASE,
):
    service = SyntheticFractureService(
        clock=lambda: NOW,
        id_factory=id_factory("fracture"),
    )
    intact = service.create_intact_surface(
        surface_fixture(scenario),
        coordinate_frame_id=EntityId("intact-frame"),
    )
    definition = service.create_definition(
        intact,
        partition_mode=mode,
        fragment_count=3,
        pose_seed=23,
        maximum_translation=25.0,
        maximum_rotation_radians=0.5,
    )
    return service, service.generate(definition, intact)


def test_angular_fracture_is_deterministic_complete_and_reconstructable() -> None:
    first_service, first = fracture_fixture(FracturePartitionMode.ANGULAR_SECTORS)
    _, second = fracture_fixture(FracturePartitionMode.ANGULAR_SECTORS)

    assert first == second
    assert first.intact_surface.outer_points == surface_fixture().outer_points
    assert len(first.fragments) == 3
    assert len(first.neighbours) == 3
    all_indices = tuple(
        index for fragment in first.fragments for index in fragment.source_sample_indices
    )
    assert tuple(sorted(all_indices)) == tuple(range(len(first.intact_surface.sample_keys)))
    assert len(all_indices) == len(set(all_indices))

    for fragment in first.fragments:
        for index, local_outer, local_inner in zip(
            fragment.source_sample_indices,
            fragment.local_outer_points,
            fragment.local_inner_points,
            strict=True,
        ):
            reconstructed_outer = first_service.apply_authoritative_transform(
                fragment.authoritative_transform,
                local_outer,
            )
            reconstructed_inner = first_service.apply_authoritative_transform(
                fragment.authoritative_transform,
                local_inner,
            )
            expected_outer = first.intact_surface.outer_points[index]
            expected_inner = first.intact_surface.inner_points[index]
            assert reconstructed_outer.x == pytest.approx(expected_outer.x)
            assert reconstructed_outer.y == pytest.approx(expected_outer.y)
            assert reconstructed_outer.z == pytest.approx(expected_outer.z)
            assert reconstructed_inner.x == pytest.approx(expected_inner.x)
            assert reconstructed_inner.y == pytest.approx(expected_inner.y)
            assert reconstructed_inner.z == pytest.approx(expected_inner.z)


def test_height_partition_uses_chain_neighbours_and_exact_ground_truth() -> None:
    service, fixture = fracture_fixture(FracturePartitionMode.HEIGHT_BANDS)

    assert len(fixture.neighbours) == 2
    assert fixture.ground_truth.target_frame_id == fixture.intact_surface.coordinate_frame_id
    assert fixture.ground_truth.length_unit is fixture.intact_surface.length_unit
    assert {item.fragment_id: item.transform for item in fixture.ground_truth.fragments} == {
        item.id: item.authoritative_transform for item in fixture.fragments
    }
    case = service.create_benchmark_case(
        fixture,
        name="Synthetic height-band fracture",
        allowed_method_ids=("solver-b", "solver-a", "solver-a"),
    )
    assert case.allowed_method_ids == ("solver-a", "solver-b")
    assert case.expected_neighbours == fixture.neighbours
    assert case.ground_truth_assembly_id == fixture.ground_truth.id
    assert benchmark_case_from_dict(benchmark_case_to_dict(case)) == case


def test_short_arc_does_not_invent_closed_seam_neighbour() -> None:
    _, fixture = fracture_fixture(
        FracturePartitionMode.ANGULAR_SECTORS,
        ControlledSurfaceScenario.SHORT_ARC,
    )

    assert not fixture.intact_surface.angular_support_closed
    assert len(fixture.neighbours) == 2


def test_partition_rejects_more_fragments_than_observed_support() -> None:
    service = SyntheticFractureService(
        clock=lambda: NOW,
        id_factory=id_factory("invalid-fracture"),
    )
    intact = service.create_intact_surface(
        surface_fixture(),
        coordinate_frame_id=EntityId("intact-frame"),
    )
    definition = service.create_definition(
        intact,
        partition_mode=FracturePartitionMode.HEIGHT_BANDS,
        fragment_count=6,
        pose_seed=1,
        maximum_translation=1.0,
        maximum_rotation_radians=0.1,
    )

    with pytest.raises(ValueError, match="partition support"):
        service.generate(definition, intact)
