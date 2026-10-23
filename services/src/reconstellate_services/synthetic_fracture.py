"""Deterministic synthetic fracture generation for benchmark fixtures only."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from math import cos, isclose, pi, sin
from random import Random

from reconstellate_core.benchmarking import BenchmarkCase, NeighbourPair
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.ground_truth import GroundTruthAssembly, GroundTruthFragment
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.synthetic_benchmarking import SyntheticSurfaceFixture
from reconstellate_core.synthetic_fracture import (
    FracturePartitionMode,
    SyntheticFractureDefinition,
    SyntheticFractureFixture,
    SyntheticFragment,
    SyntheticIntactSurface,
)


class SyntheticFractureService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_intact_surface(
        self,
        source: SyntheticSurfaceFixture,
        *,
        coordinate_frame_id: EntityId,
    ) -> SyntheticIntactSurface:
        now = self._clock()
        return SyntheticIntactSurface(
            id=self._id_factory(),
            coordinate_frame_id=coordinate_frame_id,
            length_unit=source.definition.length_unit,
            outer_points=source.outer_points,
            inner_points=source.inner_points,
            sample_keys=source.retained_sample_keys,
            angular_support_closed=(isclose(source.definition.angular_span_radians, 2.0 * pi)),
            provenance=Provenance(
                method_id="benchmark.synthetic-intact-surface",
                implementation_id="reconstellate-synthetic-fracture",
                implementation_version="1.0",
                parent_ids=(source.definition.id,),
                parameters=(),
                created_at=now,
            ),
            created_at=now,
        )

    def create_definition(
        self,
        intact_surface: SyntheticIntactSurface,
        *,
        partition_mode: FracturePartitionMode,
        fragment_count: int,
        pose_seed: int,
        maximum_translation: float,
        maximum_rotation_radians: float,
    ) -> SyntheticFractureDefinition:
        now = self._clock()
        parameters = (
            Parameter("fragment_count", fragment_count),
            Parameter("maximum_rotation_radians", maximum_rotation_radians),
            Parameter("maximum_translation", maximum_translation),
            Parameter("partition_mode", partition_mode.value),
            Parameter("pose_seed", pose_seed),
        )
        return SyntheticFractureDefinition(
            id=self._id_factory(),
            intact_surface_id=intact_surface.id,
            partition_mode=partition_mode,
            fragment_count=fragment_count,
            pose_seed=pose_seed,
            maximum_translation=maximum_translation,
            maximum_rotation_radians=maximum_rotation_radians,
            provenance=Provenance(
                method_id="benchmark.synthetic-fracture-definition",
                implementation_id="reconstellate-synthetic-fracture",
                implementation_version="1.0",
                parent_ids=(intact_surface.id,),
                parameters=parameters,
                created_at=now,
            ),
            created_at=now,
        )

    def generate(
        self,
        definition: SyntheticFractureDefinition,
        intact_surface: SyntheticIntactSurface,
    ) -> SyntheticFractureFixture:
        if definition.intact_surface_id != intact_surface.id:
            raise ValueError("Synthetic fracture definition references another intact source")
        key_position = (
            1 if definition.partition_mode is FracturePartitionMode.ANGULAR_SECTORS else 0
        )
        distinct = tuple(sorted({item[key_position] for item in intact_surface.sample_keys}))
        if definition.fragment_count > len(distinct):
            raise ValueError("Fragment count exceeds the available partition support")
        group_by_value = {
            value: min(
                definition.fragment_count - 1,
                ordinal * definition.fragment_count // len(distinct),
            )
            for ordinal, value in enumerate(distinct)
        }
        grouped_indices = tuple(
            tuple(
                index
                for index, key in enumerate(intact_surface.sample_keys)
                if group_by_value[key[key_position]] == group
            )
            for group in range(definition.fragment_count)
        )
        if any(not indices for indices in grouped_indices):
            raise ValueError("Synthetic partition produced an empty fragment")

        random = Random(definition.pose_seed)
        ordered_fragments = []
        for indices in grouped_indices:
            fragment_id = self._id_factory()
            local_frame_id = self._id_factory()
            angle = random.uniform(
                -definition.maximum_rotation_radians,
                definition.maximum_rotation_radians,
            )
            rotation = Quaternion(cos(angle / 2.0), 0.0, 0.0, sin(angle / 2.0))
            translation = Point3D(
                random.uniform(
                    -definition.maximum_translation,
                    definition.maximum_translation,
                ),
                random.uniform(
                    -definition.maximum_translation,
                    definition.maximum_translation,
                ),
                random.uniform(
                    -definition.maximum_translation,
                    definition.maximum_translation,
                ),
            )
            transform = Transform3D(
                id=self._id_factory(),
                source_frame_id=local_frame_id,
                target_frame_id=intact_surface.coordinate_frame_id,
                translation=translation,
                rotation=rotation,
            )
            ordered_fragments.append(
                SyntheticFragment(
                    id=fragment_id,
                    local_frame_id=local_frame_id,
                    source_sample_indices=indices,
                    local_outer_points=tuple(
                        self._inverse_apply(transform, intact_surface.outer_points[index])
                        for index in indices
                    ),
                    local_inner_points=tuple(
                        self._inverse_apply(transform, intact_surface.inner_points[index])
                        for index in indices
                    ),
                    authoritative_transform=transform,
                )
            )
        neighbours = self._neighbours(
            tuple(item.id for item in ordered_fragments),
            closed=(
                definition.partition_mode is FracturePartitionMode.ANGULAR_SECTORS
                and intact_surface.angular_support_closed
            ),
        )
        fragments = tuple(sorted(ordered_fragments, key=lambda item: str(item.id)))
        ground_truth = GroundTruthAssembly(
            id=self._id_factory(),
            target_frame_id=intact_surface.coordinate_frame_id,
            length_unit=intact_surface.length_unit,
            coordinate_convention="right-handed; intact synthetic source frame",
            fragments=tuple(
                GroundTruthFragment(
                    fragment_id=item.id,
                    mesh_reference=f"synthetic://fragment/{item.id}",
                    transform=item.authoritative_transform,
                )
                for item in fragments
            ),
            source_format="reconstellate-synthetic-fracture-v1",
        )
        return SyntheticFractureFixture(
            definition=definition,
            intact_surface=intact_surface,
            fragments=fragments,
            neighbours=neighbours,
            ground_truth=ground_truth,
        )

    def create_benchmark_case(
        self,
        fixture: SyntheticFractureFixture,
        *,
        name: str,
        allowed_method_ids: tuple[str, ...],
    ) -> BenchmarkCase:
        now = self._clock()
        method_ids = tuple(sorted(set(allowed_method_ids)))
        return BenchmarkCase(
            id=self._id_factory(),
            name=name.strip(),
            input_fragment_ids=tuple(sorted((item.id for item in fixture.fragments), key=str)),
            ground_truth_assembly_id=fixture.ground_truth.id,
            expected_neighbours=fixture.neighbours,
            allowed_method_ids=method_ids,
            dataset_parameters=(
                Parameter("fragment_count", fixture.definition.fragment_count),
                Parameter("partition_mode", fixture.definition.partition_mode.value),
                Parameter("pose_seed", fixture.definition.pose_seed),
                Parameter("source_intact_surface_id", str(fixture.intact_surface.id)),
            ),
            provenance=Provenance(
                method_id="benchmark.case.synthetic-fracture",
                implementation_id="reconstellate-synthetic-fracture",
                implementation_version="1.0",
                parent_ids=(fixture.ground_truth.id, fixture.intact_surface.id),
                parameters=(),
                created_at=now,
            ),
            created_at=now,
        )

    @staticmethod
    def apply_authoritative_transform(transform: Transform3D, point: Point3D) -> Point3D:
        rotated = SyntheticFractureService._rotate(transform.rotation, point)
        return Point3D(
            rotated.x + transform.translation.x,
            rotated.y + transform.translation.y,
            rotated.z + transform.translation.z,
        )

    @staticmethod
    def _inverse_apply(transform: Transform3D, point: Point3D) -> Point3D:
        shifted = Point3D(
            point.x - transform.translation.x,
            point.y - transform.translation.y,
            point.z - transform.translation.z,
        )
        inverse = Quaternion(
            transform.rotation.w,
            -transform.rotation.x,
            -transform.rotation.y,
            -transform.rotation.z,
        )
        return SyntheticFractureService._rotate(inverse, shifted)

    @staticmethod
    def _rotate(rotation: Quaternion, point: Point3D) -> Point3D:
        vector = (rotation.x, rotation.y, rotation.z)
        dot = vector[0] * point.x + vector[1] * point.y + vector[2] * point.z
        cross = (
            vector[1] * point.z - vector[2] * point.y,
            vector[2] * point.x - vector[0] * point.z,
            vector[0] * point.y - vector[1] * point.x,
        )
        scale = rotation.w * rotation.w - sum(value * value for value in vector)
        return Point3D(
            scale * point.x + 2.0 * dot * vector[0] + 2.0 * rotation.w * cross[0],
            scale * point.y + 2.0 * dot * vector[1] + 2.0 * rotation.w * cross[1],
            scale * point.z + 2.0 * dot * vector[2] + 2.0 * rotation.w * cross[2],
        )

    @staticmethod
    def _neighbours(
        fragment_ids: tuple[EntityId, ...], *, closed: bool
    ) -> tuple[NeighbourPair, ...]:
        raw = [
            SyntheticFractureService._pair(first, second)
            for first, second in zip(fragment_ids, fragment_ids[1:])
        ]
        if closed and len(fragment_ids) > 2:
            raw.append(SyntheticFractureService._pair(fragment_ids[-1], fragment_ids[0]))
        return tuple(
            sorted(
                set(raw),
                key=lambda item: (str(item.first_fragment_id), str(item.second_fragment_id)),
            )
        )

    @staticmethod
    def _pair(first: EntityId, second: EntityId) -> NeighbourPair:
        return (
            NeighbourPair(first, second)
            if str(first) < str(second)
            else NeighbourPair(second, first)
        )
