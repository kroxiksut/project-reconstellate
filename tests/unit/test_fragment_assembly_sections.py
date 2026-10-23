from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime
from math import pi

import pytest
from reconstellate_core.alignment import (
    AlignmentContextKind,
    AlignmentContextProjection,
    AlignmentPrimitive3D,
    AlignmentPrimitiveKind,
)
from reconstellate_core.fragment_assembly import (
    AssemblyGeometrySnapshot,
    AssemblyMember,
    AssemblyMemberKind,
    CorrespondenceKind,
    FragmentAssembly,
    FragmentAssemblyStatus,
    FragmentJoinStatus,
    JoinCorrespondence,
    JoinDecisionSource,
)
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import MeshGeometry, bounds_for_points
from reconstellate_core.provenance import Provenance, Uncertainty
from reconstellate_core.section_extraction import (
    ProfileSeries,
    SectionCandidateStatus,
    SectionExtractionInput,
    SectionFamilyDefinition,
    SectionFamilyKind,
    SectionMeshInput,
    SectionPathStatus,
    SectionPlane3D,
    SectionResourceBudget,
    SectionSourceKind,
    ThicknessSampleStatus,
)
from reconstellate_core.units import LengthUnit
from reconstellate_services.fragment_assembly import (
    FragmentAssemblyService,
    FragmentJoinService,
    MergedMeshExportService,
)
from reconstellate_services.section_extraction import (
    BaselineSectionExtractionService,
    ProfileSeriesService,
    SectionDefinitionService,
    SectionFamilyService,
    SectionProfileConversionService,
)

NOW = datetime(2026, 10, 5, 1, 0, tzinfo=UTC)


def entity(value: str) -> EntityId:
    return EntityId(value)


def ids(prefix: str = "generated"):
    values = iter(entity(f"{prefix}-{index}") for index in range(200))
    return lambda: next(values)


def transform(
    name: str,
    source: str,
    target: str,
    translation: Point3D = Point3D(0.0, 0.0, 0.0),
) -> Transform3D:
    return Transform3D(
        entity(name), entity(source), entity(target), translation, Quaternion.identity()
    )


def cube_geometry(size: float = 2.0) -> MeshGeometry:
    half = size / 2.0
    vertices = tuple(
        Point3D(x, y, z) for z in (-half, half) for y in (-half, half) for x in (-half, half)
    )
    triangles = (
        (0, 1, 3),
        (0, 3, 2),
        (4, 7, 5),
        (4, 6, 7),
        (0, 4, 5),
        (0, 5, 1),
        (2, 3, 7),
        (2, 7, 6),
        (0, 2, 6),
        (0, 6, 4),
        (1, 5, 7),
        (1, 7, 3),
    )
    return MeshGeometry(vertices, triangles, bounds_for_points(vertices))


def merged_geometry(*geometries: MeshGeometry) -> MeshGeometry:
    vertices = []
    triangles = []
    for geometry in geometries:
        offset = len(vertices)
        vertices.extend(geometry.vertices)
        triangles.extend(tuple(value + offset for value in item) for item in geometry.triangles)
    points = tuple(vertices)
    return MeshGeometry(points, tuple(triangles), bounds_for_points(points))


def member(name: str, assembly_frame: str = "assembly-frame") -> AssemblyMember:
    return AssemblyMember(
        entity(name),
        entity(f"{name}-revision"),
        AssemblyMemberKind.MESH_OBJECT,
        transform(f"{name}-transform", f"{name}-frame", assembly_frame),
    )


def alignment_projection(
    orientation_id: EntityId = entity("orientation"),
) -> AlignmentContextProjection:
    preview_id = entity("preview")
    return AlignmentContextProjection(
        entity("section-alignment"),
        preview_id,
        AlignmentContextKind.SECTION_FRAME,
        orientation_id,
        transform("frame-transform", "source-frame", "section-frame"),
        Provenance(
            "alignment.context.section",
            "test",
            parent_ids=(preview_id, orientation_id),
            created_at=NOW,
        ),
    )


def section_definition(*, source_kind: SectionSourceKind = SectionSourceKind.MESH_OBJECT):
    return SectionDefinitionService(clock=lambda: NOW, id_factory=ids("definition")).create(
        source_kind,
        entity("source"),
        entity("source-revision"),
        entity("orientation"),
        alignment_projection(),
        SectionPlane3D(Point3D(0.0, 0.0, 0.0), Point3D(0.0, 0.0, 1.0)),
        LengthUnit.MILLIMETRE,
        1e-8,
        axis_origin=Point3D(0.0, 0.0, 0.0),
        axis_direction=Point3D(0.0, 0.0, 1.0),
        angle_radians=0.0,
    )


def extraction_input(
    geometry: MeshGeometry,
    *,
    fracture_triangles: tuple[int, ...] = (),
) -> SectionExtractionInput:
    mesh = SectionMeshInput(
        entity("mesh"),
        entity("mesh-revision"),
        geometry,
        transform("mesh-to-source", "source-frame", "source-frame"),
        fracture_triangles,
    )
    return SectionExtractionInput(entity("source"), entity("source-revision"), (mesh,))


def test_nested_assembly_membership_rejects_missing_and_cyclic_graphs() -> None:
    nested_member = AssemblyMember(
        entity("nested"),
        entity("nested-revision"),
        AssemblyMemberKind.NESTED_ASSEMBLY,
        transform("nested-transform", "nested-frame", "assembly-frame"),
    )
    service = FragmentAssemblyService(clock=lambda: NOW, id_factory=ids("prospective"))
    with pytest.raises(ValueError, match="not available"):
        service.create(entity("assembly-frame"), (member("a"), nested_member))

    cyclic_child_members = tuple(
        sorted(
            (
                member("child-mesh", "child-frame"),
                AssemblyMember(
                    entity("prospective-0"),
                    entity("prospective-revision"),
                    AssemblyMemberKind.NESTED_ASSEMBLY,
                    transform("cycle-transform", "prospective-frame", "child-frame"),
                ),
            ),
            key=lambda item: str(item.entity_id),
        )
    )
    child = FragmentAssembly(
        entity("nested"),
        entity("nested-revision"),
        1,
        None,
        entity("child-frame"),
        cyclic_child_members,
        (),
        FragmentAssemblyStatus.DRAFT,
        Provenance(
            "assembly.fixture",
            "test",
            parent_ids=tuple(
                sorted(
                    {
                        *(item.revision_id for item in cyclic_child_members),
                        *(item.transform.id for item in cyclic_child_members),
                    },
                    key=str,
                )
            ),
            created_at=NOW,
        ),
        NOW,
    )
    cycle_service = FragmentAssemblyService(clock=lambda: NOW, id_factory=ids("prospective"))
    with pytest.raises(ValueError, match="cycle"):
        cycle_service.create(
            entity("assembly-frame"),
            (member("a"), nested_member),
            known_assemblies={child.id: child},
        )


def test_manual_member_transform_creates_immutable_assembly_revision() -> None:
    factory = ids("assembly")
    service = FragmentAssemblyService(clock=lambda: NOW, id_factory=factory)
    first = service.create(entity("assembly-frame"), (member("a"), member("b")))
    replacement = transform("replacement", "a-frame", "assembly-frame", Point3D(5.0, 0.0, 0.0))

    revised = service.update_member_transform(
        first, entity("a"), replacement, entity("manual-history")
    )

    assert revised.id == first.id
    assert revised.revision == 2
    assert revised.supersedes_revision_id == first.revision_id
    assert revised.provenance.manual_history_id == entity("manual-history")
    assert first.members[0].transform != replacement
    with pytest.raises(FrozenInstanceError):
        first.status = FragmentAssemblyStatus.REVIEWED  # type: ignore[misc]


def point_correspondence() -> JoinCorrespondence:
    return JoinCorrespondence(
        entity("correspondence"),
        CorrespondenceKind.POINT,
        entity("a"),
        entity("b"),
        Point3D(0.0, 0.0, 0.0),
        Point3D(1.0, 0.0, 0.0),
        None,
        None,
        (entity("pick-a"), entity("pick-b")),
    )


def join_candidate():
    return FragmentJoinService(clock=lambda: NOW, id_factory=ids("join")).create_candidate(
        entity("a"),
        entity("b"),
        transform("join-transform", "a-frame", "b-frame"),
        (point_correspondence(),),
        method_id="manual-points",
        backend_id="manual",
        backend_version="1.0",
        score=0.8,
        uncertainty=Uncertainty(confidence=0.7, standard_deviation=0.1),
    )


def test_join_workflow_requires_explicit_researcher_confirmation_or_rejection() -> None:
    candidate = join_candidate()
    service = FragmentJoinService(clock=lambda: NOW, id_factory=ids("decision"))

    probable = service.decide(candidate, FragmentJoinStatus.PROBABLE, entity("review-1"))
    confirmed = service.decide(probable, FragmentJoinStatus.CONFIRMED, entity("review-2"))
    rejected = service.decide(candidate, FragmentJoinStatus.REJECTED, entity("review-3"))

    assert candidate.status is FragmentJoinStatus.CANDIDATE
    assert candidate.decision_source is JoinDecisionSource.AUTOMATED
    assert confirmed.status is FragmentJoinStatus.CONFIRMED
    assert confirmed.decision_source is JoinDecisionSource.RESEARCHER
    assert rejected.status is FragmentJoinStatus.REJECTED
    with pytest.raises(ValueError, match="Automated"):
        replace(
            candidate,
            status=FragmentJoinStatus.CONFIRMED,
            decision_source=JoinDecisionSource.AUTOMATED,
        )


def test_point_and_region_correspondences_are_typed_and_provenanced() -> None:
    point = point_correspondence()
    region = JoinCorrespondence(
        entity("region-correspondence"),
        CorrespondenceKind.REGION,
        entity("a"),
        entity("b"),
        None,
        None,
        entity("region-a"),
        entity("region-b"),
        (entity("segmentation"),),
    )
    join = FragmentJoinService(clock=lambda: NOW, id_factory=ids("typed-join")).create_candidate(
        entity("a"),
        entity("b"),
        transform("typed-transform", "a-frame", "b-frame"),
        (region, point),
        method_id="manual-evidence",
        backend_id="manual",
        backend_version="1.0",
        score=None,
        uncertainty=Uncertainty(note="Researcher correspondence"),
    )

    assert {item.kind for item in join.correspondences} == {
        CorrespondenceKind.POINT,
        CorrespondenceKind.REGION,
    }
    assert {point.id, region.id} <= set(join.provenance.parent_ids)


def test_merged_mesh_export_is_explicit_derived_data_and_preserves_sources() -> None:
    service = FragmentAssemblyService(clock=lambda: NOW, id_factory=ids("merge-assembly"))
    first_member = member("a")
    second_member = replace(
        member("b"),
        transform=transform("b-offset", "b-frame", "assembly-frame", Point3D(3.0, 0.0, 0.0)),
    )
    assembly = service.create(entity("assembly-frame"), (first_member, second_member))
    source_geometry = cube_geometry()
    snapshots = tuple(
        AssemblyGeometrySnapshot(item.entity_id, item.revision_id, source_geometry, item.transform)
        for item in assembly.members
    )

    result = MergedMeshExportService(clock=lambda: NOW, id_factory=ids("export")).export(
        assembly, snapshots
    )

    assert len(result.geometry.vertices) == 2 * len(source_geometry.vertices)
    assert result.geometry.bounds.maximum.x == pytest.approx(4.0)
    assert source_geometry.bounds.maximum.x == pytest.approx(1.0)
    assert result.provenance.parent_ids == (assembly.revision_id,)


def test_section_definition_requires_selected_section_frame_and_physical_units() -> None:
    service = SectionDefinitionService(clock=lambda: NOW, id_factory=ids("gate"))
    invalid_context = replace(
        alignment_projection(), context_kind=AlignmentContextKind.REGISTRATION_SEED
    )
    with pytest.raises(ValueError, match="section-frame"):
        service.create(
            SectionSourceKind.MESH_OBJECT,
            entity("source"),
            entity("source-revision"),
            entity("orientation"),
            invalid_context,
            SectionPlane3D(Point3D(0.0, 0.0, 0.0), Point3D(0.0, 0.0, 1.0)),
            LengthUnit.MILLIMETRE,
            1e-8,
        )
    with pytest.raises(ValueError, match="physical units"):
        service.create(
            SectionSourceKind.MESH_OBJECT,
            entity("source"),
            entity("source-revision"),
            entity("orientation"),
            alignment_projection(),
            SectionPlane3D(Point3D(0.0, 0.0, 0.0), Point3D(0.0, 0.0, 1.0)),
            LengthUnit.UNITLESS,
            1e-8,
        )


def test_triangle_plane_extraction_builds_ordered_closed_profile_with_metrics() -> None:
    definition = section_definition()
    result = BaselineSectionExtractionService(clock=lambda: NOW, id_factory=ids("section")).extract(
        definition, extraction_input(cube_geometry())
    )

    assert result.definition_revision_id == definition.revision_id
    assert result.candidate.status is SectionCandidateStatus.VALID
    assert len(result.candidate.paths) == 1
    assert result.candidate.paths[0].closed
    assert result.candidate.paths[0].status is SectionPathStatus.CONTINUOUS
    assert result.candidate.total_length == pytest.approx(8.0)
    assert result.candidate.continuity == pytest.approx(1.0)
    assert result.candidate.root_mean_square_residual <= definition.intersection_tolerance
    assert result.candidate.provenance.parent_ids == (definition.revision_id,)


def test_assembly_section_applies_exact_member_transforms_without_merging_sources() -> None:
    definition = section_definition(source_kind=SectionSourceKind.FRAGMENT_ASSEMBLY)
    geometry = cube_geometry()
    meshes = (
        SectionMeshInput(
            entity("mesh-a"),
            entity("mesh-a-revision"),
            geometry,
            transform("mesh-a-transform", "a-frame", "source-frame", Point3D(-2.0, 0.0, 0.0)),
        ),
        SectionMeshInput(
            entity("mesh-b"),
            entity("mesh-b-revision"),
            geometry,
            transform("mesh-b-transform", "b-frame", "source-frame", Point3D(2.0, 0.0, 0.0)),
        ),
    )
    source = SectionExtractionInput(entity("source"), entity("source-revision"), meshes)

    result = BaselineSectionExtractionService(
        clock=lambda: NOW, id_factory=ids("assembly-section")
    ).extract(definition, source)

    assert len(result.candidate.paths) == 2
    assert all(path.closed for path in result.candidate.paths)
    assert geometry.bounds.minimum.x == pytest.approx(-1.0)


def test_hollow_section_keeps_outer_inner_boundaries_and_thickness_samples() -> None:
    geometry = merged_geometry(cube_geometry(4.0), cube_geometry(2.0))
    result = BaselineSectionExtractionService(clock=lambda: NOW, id_factory=ids("hollow")).extract(
        section_definition(), extraction_input(geometry)
    )

    roles = {item.role.value for item in result.candidate.boundaries}
    assert {"exterior", "interior"} <= roles
    assert result.candidate.thickness_samples
    assert all(
        item.status is ThicknessSampleStatus.OBSERVED for item in result.candidate.thickness_samples
    )
    assert all(
        item.value is not None and item.value > 0.0 for item in result.candidate.thickness_samples
    )


def test_gap_fracture_and_coplanar_conditions_remain_explicit_diagnostics() -> None:
    geometry = cube_geometry()
    fracture = BaselineSectionExtractionService(
        clock=lambda: NOW, id_factory=ids("fracture")
    ).extract(section_definition(), extraction_input(geometry, fracture_triangles=(4,)))
    assert "fracture_contamination" in fracture.candidate.reasons

    triangles_with_hole = geometry.triangles[:4] + geometry.triangles[6:]
    holed = MeshGeometry(geometry.vertices, triangles_with_hole, geometry.bounds)
    gap = BaselineSectionExtractionService(clock=lambda: NOW, id_factory=ids("gap")).extract(
        section_definition(), extraction_input(holed)
    )
    assert "open_gap" in gap.candidate.reasons

    coplanar_definition = replace(
        section_definition(),
        plane=SectionPlane3D(Point3D(0.0, 0.0, 1.0), Point3D(0.0, 0.0, 1.0)),
    )
    coplanar = BaselineSectionExtractionService(
        clock=lambda: NOW, id_factory=ids("coplanar")
    ).extract(coplanar_definition, extraction_input(geometry))
    assert "coplanar_triangles_ignored" in coplanar.candidate.reasons
    assert coplanar.candidate.status is SectionCandidateStatus.DEGENERATE


def family_definition(
    kind: SectionFamilyKind,
    *,
    maximum_sections: int = 10,
) -> SectionFamilyDefinition:
    evidence_id = entity("family-evidence")
    source_revision = entity("source-revision")
    orientation = entity("orientation")
    alignment = entity("section-alignment")
    return SectionFamilyDefinition(
        entity(f"family-{kind.value}"),
        SectionSourceKind.MESH_OBJECT,
        entity("source"),
        source_revision,
        orientation,
        alignment,
        entity("source-frame"),
        entity("section-frame"),
        kind,
        Point3D(0.0, 0.0, 0.0),
        Point3D(0.0, 0.0, 1.0),
        Point3D(1.0, 0.0, 0.0),
        0.0,
        pi,
        pi / 2.0 if kind is SectionFamilyKind.RADIAL else None,
        () if kind is SectionFamilyKind.RADIAL else (-1.0, 0.0, 1.0),
        False,
        LengthUnit.MILLIMETRE,
        1e-8,
        SectionResourceBudget(maximum_sections, 10_000),
        evidence_id,
        Provenance(
            "section-family.create",
            "test",
            parent_ids=(source_revision, orientation, alignment, evidence_id),
            created_at=NOW,
        ),
        NOW,
    )


def test_radial_and_concentric_families_are_reproducible_and_budgeted() -> None:
    service = SectionFamilyService(clock=lambda: NOW, id_factory=ids("family-item"))
    radial = service.expand(family_definition(SectionFamilyKind.RADIAL))
    concentric = service.expand(family_definition(SectionFamilyKind.CONCENTRIC))

    assert tuple(item.angle_radians for item in radial) == pytest.approx((0.0, pi / 2.0, pi))
    assert len(concentric) == 3
    assert tuple(item.plane.origin.z for item in concentric) == pytest.approx((-1.0, 0.0, 1.0))
    assert all(
        item.orientation_revision_id == entity("orientation") for item in radial + concentric
    )
    with pytest.raises(ValueError, match="budget"):
        service.expand(family_definition(SectionFamilyKind.RADIAL, maximum_sections=2))


def test_exact_source_revision_and_source_frame_are_hard_gates() -> None:
    definition = section_definition()
    source = extraction_input(cube_geometry())
    service = BaselineSectionExtractionService(clock=lambda: NOW, id_factory=ids("gate-result"))
    with pytest.raises(ValueError, match="exact source revision"):
        service.extract(
            definition,
            replace(source, source_revision_id=entity("other-revision")),
        )

    wrong_frame_mesh = replace(
        source.meshes[0],
        transform_to_source=transform("wrong-frame", "mesh-frame", "other-frame"),
    )
    with pytest.raises(ValueError, match="source frame"):
        service.extract(
            definition,
            SectionExtractionInput(
                source.source_entity_id, source.source_revision_id, (wrong_frame_mesh,)
            ),
        )


def scenario_geometry(name: str) -> tuple[MeshGeometry, tuple[int, ...]]:
    if name in {"curved_wall", "ring_base", "thick_to_thin_wall", "thickened_rim"}:
        return merged_geometry(cube_geometry(4.0), cube_geometry(2.0)), ()
    if name == "weakly_curved_wall":
        return cube_geometry(8.0), ()
    if name == "short_arc":
        geometry = cube_geometry()
        return MeshGeometry(geometry.vertices, geometry.triangles[:6], geometry.bounds), ()
    if name == "near_flat_base":
        geometry = cube_geometry()
        flattened = tuple(Point3D(point.x, point.y, point.z * 0.02) for point in geometry.vertices)
        return MeshGeometry(flattened, geometry.triangles, bounds_for_points(flattened)), ()
    if name == "noisy_mesh":
        geometry = cube_geometry()
        noisy = tuple(
            Point3D(point.x + (0.01 if index % 2 else -0.01), point.y, point.z)
            for index, point in enumerate(geometry.vertices)
        )
        return MeshGeometry(noisy, geometry.triangles, bounds_for_points(noisy)), ()
    if name == "holes":
        geometry = cube_geometry()
        return MeshGeometry(
            geometry.vertices,
            geometry.triangles[:4] + geometry.triangles[6:],
            geometry.bounds,
        ), ()
    if name == "fracture_contamination":
        return cube_geometry(), (4,)
    if name == "inverted_normals":
        geometry = cube_geometry()
        inverted = tuple((first, third, second) for first, second, third in geometry.triangles)
        return MeshGeometry(geometry.vertices, inverted, geometry.bounds), ()
    raise AssertionError(name)


@pytest.mark.parametrize(
    "scenario",
    (
        "curved_wall",
        "weakly_curved_wall",
        "short_arc",
        "near_flat_base",
        "ring_base",
        "thick_to_thin_wall",
        "thickened_rim",
        "noisy_mesh",
        "holes",
        "fracture_contamination",
        "inverted_normals",
    ),
)
def test_required_section_fixture_matrix_is_deterministic_and_inspectable(scenario: str) -> None:
    geometry, fracture = scenario_geometry(scenario)
    service = BaselineSectionExtractionService(
        clock=lambda: NOW, id_factory=ids(f"fixture-{scenario}")
    )

    first = service.extract(
        section_definition(), extraction_input(geometry, fracture_triangles=fracture)
    )
    second = service.extract(
        section_definition(), extraction_input(geometry, fracture_triangles=fracture)
    )

    assert tuple(path.points_2d for path in first.candidate.paths) == tuple(
        path.points_2d for path in second.candidate.paths
    )
    assert first.candidate.status in set(SectionCandidateStatus)
    assert first.candidate.reasons == tuple(sorted(set(first.candidate.reasons)))


def test_longest_section_remains_a_rankable_candidate_not_an_accepted_profile() -> None:
    result = BaselineSectionExtractionService(
        clock=lambda: NOW, id_factory=ids("candidate-only")
    ).extract(section_definition(), extraction_input(cube_geometry()))

    assert result.candidate.total_length > 0.0
    assert not hasattr(result, "accepted_profile")
    assert not hasattr(result.candidate, "accepted")


def test_manual_section_uses_shared_plane_and_axis_primitives() -> None:
    plane = AlignmentPrimitive3D(
        entity("plane-pick"),
        AlignmentPrimitiveKind.PLANE_NORMAL,
        entity("source-frame"),
        Point3D(0.0, 0.0, 0.0),
        Point3D(0.0, 0.0, 1.0),
        None,
        None,
        (entity("plane-evidence"),),
    )
    axis = AlignmentPrimitive3D(
        entity("axis-pick"),
        AlignmentPrimitiveKind.LINE_AXIS,
        entity("source-frame"),
        Point3D(0.0, 0.0, 0.0),
        Point3D(0.0, 1.0, 0.0),
        None,
        None,
        (entity("axis-evidence"),),
    )
    definition = SectionDefinitionService(
        clock=lambda: NOW, id_factory=ids("shared-pick")
    ).create_from_shared_primitives(
        SectionSourceKind.MESH_OBJECT,
        entity("source"),
        entity("source-revision"),
        entity("orientation"),
        alignment_projection(),
        plane,
        LengthUnit.MILLIMETRE,
        1e-8,
        axis_primitive=axis,
    )

    assert definition.plane.origin == plane.anchor
    assert definition.axis_direction == axis.primary_direction
    assert {plane.id, axis.id} <= set(definition.provenance.parent_ids)


def test_profile_series_preserves_every_family_result_without_auto_acceptance() -> None:
    family = family_definition(SectionFamilyKind.RADIAL)
    service = ProfileSeriesService(
        SectionFamilyService(clock=lambda: NOW, id_factory=ids("series-definition")),
        BaselineSectionExtractionService(clock=lambda: NOW, id_factory=ids("series-result")),
        clock=lambda: NOW,
        id_factory=ids("series"),
    )

    series, results = service.run(family, extraction_input(cube_geometry()))

    assert isinstance(series, ProfileSeries)
    assert len(series.entries) == len(results) == 3
    assert tuple(item.order for item in series.entries) == (1, 2, 3)
    assert all(entry.result_id == result.id for entry, result in zip(series.entries, results))
    assert not hasattr(series, "accepted_result_id")


def test_section_candidate_converts_to_shared_observed_profile_and_typed_evidence() -> None:
    definition = section_definition()
    alignment = alignment_projection()
    result = BaselineSectionExtractionService(
        clock=lambda: NOW, id_factory=ids("convert-result")
    ).extract(definition, extraction_input(cube_geometry()))

    observed, evidence = SectionProfileConversionService(
        clock=lambda: NOW, id_factory=ids("converted")
    ).convert(definition, result, alignment, path_index=0)

    assert observed.profile.unit is LengthUnit.MILLIMETRE
    assert observed.profile.coordinate_frame_id == definition.section_frame_id
    assert observed.evidence.evidence_id == evidence.id
    assert observed.evidence.kind.value == "section_profile"
    assert evidence.source_revision_id == definition.source_revision_id
    assert evidence.section_definition_revision_id == definition.revision_id
    assert evidence.coordinate_transform_id == alignment.transform.id
