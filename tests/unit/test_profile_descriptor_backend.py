from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import cast

import pytest
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import LibraryProfileMetadata
from reconstellate_core.library_sources import (
    LibraryOwnerKind,
    ReferenceProfileRecord,
    ReferenceProfileSourceKind,
    ReferenceProfileV2,
)
from reconstellate_core.profile_descriptors import DescriptorValue, ProfileFeatureDescriptor
from reconstellate_core.profile_lifecycle import EvidenceKind, EvidenceRef, ObservedProfileV2
from reconstellate_core.provenance import Provenance
from reconstellate_core.units import LengthUnit
from reconstellate_services.profile_descriptor_backend import BoundingBoxOutlineDescriptorBackend
from reconstellate_services.reference_corpus import (
    ProfileDescriptorService,
    ProfileIndexService,
)
from reconstellate_services.repositories import (
    ProfileDescriptorRepository,
    ReferenceCorpusRepository,
)

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
BACKEND = BoundingBoxOutlineDescriptorBackend()

# A tall jar-like half-profile traced from the axis along the base and up the outer wall.
VESSEL = (
    (0.0, 0.0),
    (40.0, 0.0),
    (42.0, 30.0),
    (34.0, 70.0),
    (26.0, 100.0),
    (30.0, 118.0),
    (32.0, 120.0),
)
# A wide open bowl-like half-profile.
BOWL = ((0.0, 0.0), (50.0, 0.0), (70.0, 20.0), (90.0, 45.0), (95.0, 50.0))


def entity(value: str) -> EntityId:
    return EntityId(value)


def ids(prefix: str):
    counter = iter(range(1000))
    return lambda: entity(f"{prefix}-{next(counter)}")


def profile(
    points: tuple[tuple[float, float], ...],
    *,
    name: str,
    unit: LengthUnit = LengthUnit.MILLIMETRE,
    scale: float = 1.0,
    offset: tuple[float, float] = (0.0, 0.0),
    closed: bool = False,
) -> Profile2D:
    return Profile2D(
        id=entity(name),
        geometry=Curve2D(
            points=tuple(Point2D(x * scale + offset[0], y * scale + offset[1]) for x, y in points),
            closed=closed,
        ),
        unit=unit,
        coordinate_frame_id=entity(f"{name}-frame"),
    )


def densify(points: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    """The same outline with every segment split in three."""
    result = []
    for start, end in zip(points, points[1:]):
        for step in range(3):
            ratio = step / 3
            result.append(
                (start[0] + (end[0] - start[0]) * ratio, start[1] + (end[1] - start[1]) * ratio)
            )
    result.append(points[-1])
    return tuple(result)


def named(values: tuple[DescriptorValue, ...]) -> dict[str, float]:
    return {item.name: item.value for item in values}


def reference(points: tuple[tuple[float, float], ...], name: str) -> ReferenceProfileRecord:
    geometry = profile(points, name=f"{name}-geometry")
    return ReferenceProfileRecord(
        id=entity(name),
        reference=ReferenceProfileV2(
            id=entity(name),
            observed_profile_id=None,
            profile=geometry,
            provenance=Provenance(
                method_id="test-import",
                implementation_id="test",
                implementation_version="1",
                parent_ids=(geometry.id,),
            ),
        ),
        display_name=name,
        source_kind=ReferenceProfileSourceKind.PUBLICATION,
        source_namespace="test",
        source_record_id=name,
        source_citation="Test corpus",
        origin_fingerprint=hashlib.sha256(name.encode()).hexdigest(),
        licence_statement="Test data",
        importer_id="test",
        importer_version="1",
        tags=(),
        created_at=NOW,
    )


class LibraryRepository:
    """In-memory stand-in for the library port the index service reads and writes."""

    def __init__(
        self,
        *,
        observed: tuple[ObservedProfileV2, ...] = (),
        references: tuple[ReferenceProfileRecord, ...] = (),
        accepted: frozenset[EntityId] = frozenset(),
    ) -> None:
        self.observed = {item.id: item for item in observed}
        self.reference_records = {record.id: record for record in references}
        self.accepted = set(accepted)
        self.descriptors: list[ProfileFeatureDescriptor] = []

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None:
        return self.observed.get(profile_id)

    def get_profile_metadata(self, profile_id: EntityId) -> LibraryProfileMetadata | None:
        return None if profile_id not in self.accepted else cast(LibraryProfileMetadata, object())

    def list_reference_profiles(self) -> tuple[ReferenceProfileRecord, ...]:
        return tuple(self.reference_records.values())

    def get_profile_descriptor(self, descriptor_id: EntityId) -> ProfileFeatureDescriptor | None:
        return next((item for item in self.descriptors if item.id == descriptor_id), None)

    def list_profile_descriptors(
        self, profile_id: EntityId | None = None
    ) -> tuple[ProfileFeatureDescriptor, ...]:
        return tuple(
            item for item in self.descriptors if profile_id is None or item.profile_id == profile_id
        )

    def save_profile_descriptor(self, descriptor: ProfileFeatureDescriptor) -> None:
        if self.get_profile_descriptor(descriptor.id) is not None:
            raise ValueError("Profile feature descriptor already exists")
        self.descriptors.append(descriptor)


def accepted_observed(points: tuple[tuple[float, float], ...], name: str) -> ObservedProfileV2:
    geometry = profile(points, name=f"{name}-geometry")
    return ObservedProfileV2(
        id=entity(name),
        profile=geometry,
        evidence=EvidenceRef(EvidenceKind.RASTER_PROFILE, entity(f"{name}-evidence")),
        provenance=Provenance(
            method_id="test-digitisation",
            implementation_id="test",
            implementation_version="1",
            parent_ids=(geometry.id,),
        ),
    )


def index_service(repository: LibraryRepository) -> ProfileIndexService:
    descriptors = ProfileDescriptorService(
        cast(ProfileDescriptorRepository, repository),
        clock=lambda: NOW,
        id_factory=ids("descriptor"),
    )
    return ProfileIndexService(cast(ReferenceCorpusRepository, repository), descriptors, BACKEND)


def test_outline_descriptor_is_a_bounded_deterministic_vector() -> None:
    values = BACKEND.describe(profile(VESSEL, name="vessel"))

    assert [item.name for item in values] == sorted(item.name for item in values)
    assert len(values) == BACKEND.interior_sample_count + 2
    assert all(0.0 <= item.value <= 1.0 for item in values)
    assert values == BACKEND.describe(profile(VESSEL, name="vessel-again"))
    assert (BACKEND.descriptor_name, BACKEND.descriptor_version) == ("bbox-outline-summary", "1.0")


def test_outline_descriptor_ignores_units_scale_position_and_vertex_density() -> None:
    expected = named(BACKEND.describe(profile(VESSEL, name="mm")))

    variants = (
        profile(VESSEL, name="metres", unit=LengthUnit.METRE, scale=0.001),
        profile(VESSEL, name="moved", offset=(123.5, -7.25)),
        profile(densify(VESSEL), name="dense"),
    )
    for variant in variants:
        for name, value in named(BACKEND.describe(variant)).items():
            assert value == pytest.approx(expected[name], abs=1e-9), variant.id


def test_outline_descriptor_separates_a_tall_vessel_from_a_wide_bowl() -> None:
    vessel = named(BACKEND.describe(profile(VESSEL, name="vessel")))
    bowl = named(BACKEND.describe(profile(BOWL, name="bowl")))

    # Proportion: the vessel is taller than wide, the bowl far wider than tall.
    assert vessel["aspect"] == pytest.approx(120.0 / 162.0)
    assert bowl["aspect"] == pytest.approx(50.0 / 145.0)
    # The vessel (42 wide, 120 high) is widest just above its base and narrows upwards:
    # the outer wall runs (40,0)-(42,30)-(34,70)-(26,100)-(30,118)-(32,120).
    assert vessel["bottom_reach"] == pytest.approx(40.0 / 42.0)
    assert vessel["reach_02"] == pytest.approx((40.0 + 2.0 * (120.0 * 2.0 / 9.0) / 30.0) / 42.0)
    assert vessel["reach_06"] == pytest.approx(
        (34.0 - 8.0 * (120.0 * 6.0 / 9.0 - 70.0) / 30.0) / 42.0
    )
    reaches = [value for name, value in vessel.items() if name.startswith("reach_")]
    assert max(reaches) == vessel["reach_02"]
    assert vessel["reach_08"] < vessel["reach_05"] < vessel["reach_02"]
    # The bowl (95 wide, 50 high) keeps flaring from its base up to its rim:
    # the wall runs (50,0)-(70,20)-(90,45)-(95,50).
    assert bowl["bottom_reach"] == pytest.approx(50.0 / 95.0)
    assert bowl["reach_01"] == pytest.approx((50.0 + 20.0 * (50.0 / 9.0) / 20.0) / 95.0)
    assert bowl["reach_04"] == pytest.approx(
        (70.0 + 20.0 * (50.0 * 4.0 / 9.0 - 20.0) / 25.0) / 95.0
    )
    assert bowl["reach_01"] < bowl["reach_04"] < bowl["reach_08"]
    assert vessel != bowl


def test_outline_descriptor_ignores_the_inner_surface_of_a_material_section() -> None:
    outer = VESSEL
    loop_points = (
        *outer,
        (30.0, 120.0),
        (24.0, 100.0),
        (32.0, 70.0),
        (40.0, 30.0),
        (38.0, 6.0),
        (0.0, 6.0),
    )

    wall_only = BACKEND.describe(profile(outer, name="wall"))
    section = BACKEND.describe(profile(loop_points, name="section", closed=True))

    assert named(section) == pytest.approx(named(wall_only))


def test_outline_descriptor_refuses_a_profile_without_an_outline() -> None:
    for points in (((0.0, 0.0), (0.0, 90.0)), ((0.0, 12.0), (80.0, 12.0))):
        with pytest.raises(ValueError, match="extent"):
            BACKEND.describe(profile(points, name="line"))  # type: ignore[arg-type]


def test_outline_descriptor_reads_the_part_of_the_outline_that_closes_the_loop() -> None:
    section = (
        *VESSEL,
        (30.0, 120.0),
        (24.0, 100.0),
        (32.0, 70.0),
        (40.0, 30.0),
        (38.0, 6.0),
        (0.0, 6.0),
    )

    # The same closed section, listed from a point on the outer wall: its lower outer wall
    # is now the segment that closes the loop.
    rotated = (*section[3:], *section[:3])
    assert named(BACKEND.describe(profile(rotated, name="rotated", closed=True))) == pytest.approx(
        named(BACKEND.describe(profile(VESSEL, name="wall")))
    )
    assert named(BACKEND.describe(profile(section, name="section", closed=True))) == pytest.approx(
        named(BACKEND.describe(profile(VESSEL, name="wall")))
    )


class RevisedBackend(BoundingBoxOutlineDescriptorBackend):
    """The same descriptor method after a definition change: a new version, a new index."""

    descriptor_version = "1.1"


def test_index_never_passes_one_descriptor_version_off_as_another() -> None:
    repository = LibraryRepository(references=(reference(VESSEL, "ref-vessel"),))
    descriptors = ProfileDescriptorService(
        cast(ProfileDescriptorRepository, repository),
        clock=lambda: NOW,
        id_factory=ids("descriptor"),
    )
    repository_port = cast(ReferenceCorpusRepository, repository)

    (original,) = ProfileIndexService(repository_port, descriptors, BACKEND).ensure_references()
    (upgraded,) = ProfileIndexService(
        repository_port, descriptors, RevisedBackend()
    ).ensure_references()

    assert original.descriptor is not None and upgraded.descriptor is not None
    assert (upgraded.descriptor.id, upgraded.descriptor.descriptor_version) == (
        entity("descriptor-1"),
        "1.1",
    )
    # Each version still answers only for itself.
    profile_id = entity("ref-vessel")
    assert (
        descriptors.latest(
            profile_id, descriptor_name=BACKEND.descriptor_name, descriptor_version="1.0"
        )
        == original.descriptor
    )
    assert (
        descriptors.latest(
            profile_id, descriptor_name=BACKEND.descriptor_name, descriptor_version="1.1"
        )
        == upgraded.descriptor
    )


def test_index_describes_each_reference_once_and_freezes_its_parents() -> None:
    repository = LibraryRepository(
        references=(reference(VESSEL, "ref-vessel"), reference(BOWL, "ref-bowl"))
    )
    index = index_service(repository)

    first = index.ensure_references()
    second = index.ensure_references()

    assert [item.descriptor is not None for item in first] == [True, True]
    assert first == second
    assert [str(item.descriptor.id) for item in first if item.descriptor] == [
        "descriptor-0",
        "descriptor-1",
    ]
    assert len(repository.descriptors) == 2
    vessel = first[0]
    assert vessel.descriptor is not None and vessel.failure is None
    assert vessel.descriptor.profile_kind is LibraryOwnerKind.REFERENCE_PROFILE
    assert (vessel.descriptor.descriptor_name, vessel.descriptor.descriptor_version) == (
        "bbox-outline-summary",
        "1.0",
    )
    assert vessel.descriptor.provenance.method_id == "descriptor.bbox-outline-summary"
    assert vessel.descriptor.provenance.implementation_id == BACKEND.implementation_id
    assert vessel.descriptor.provenance.implementation_version == "1.0"
    assert vessel.descriptor.provenance.parent_ids == (
        vessel.record.id,
        vessel.record.reference.profile.id,  # type: ignore[union-attr]
    )
    assert vessel.descriptor.values == BACKEND.describe(vessel.record.reference.profile)  # type: ignore[arg-type]


def test_index_reports_a_reference_it_cannot_describe_and_continues() -> None:
    repository = LibraryRepository(
        references=(
            reference(((0.0, 0.0), (0.0, 90.0)), "ref-line"),
            reference(VESSEL, "ref-vessel"),
        )
    )
    index = index_service(repository)

    indexed = index.ensure_references()

    assert [(item.descriptor is None, item.failure is not None) for item in indexed] == [
        (True, True),
        (False, False),
    ]
    assert "extent" in (indexed[0].failure or "")
    assert len(repository.descriptors) == 1


def test_index_describes_a_catalogued_accepted_profile_by_its_geometry() -> None:
    observed = accepted_observed(VESSEL, "observed-1")
    repository = LibraryRepository(observed=(observed,), accepted=frozenset({observed.id}))
    index = index_service(repository)

    descriptor = index.ensure_accepted(observed.id)
    again = index.ensure_accepted(observed.id)

    assert again == descriptor
    assert len(repository.descriptors) == 1
    assert descriptor.profile_id == observed.id
    assert descriptor.profile_kind is LibraryOwnerKind.ACCEPTED_PROFILE
    assert descriptor.provenance.parent_ids == (observed.id, observed.profile.id)
    assert descriptor.values == BACKEND.describe(observed.profile)


def test_index_refuses_a_target_that_is_not_a_catalogued_accepted_profile() -> None:
    observed = accepted_observed(VESSEL, "observed-raw")
    repository = LibraryRepository(observed=(observed,))
    index = index_service(repository)

    with pytest.raises(ValueError, match="catalogued accepted profile"):
        index.ensure_accepted(observed.id)
    with pytest.raises(ValueError, match="catalogued accepted profile"):
        index.ensure_accepted(entity("never-seen"))
    assert repository.descriptors == []
