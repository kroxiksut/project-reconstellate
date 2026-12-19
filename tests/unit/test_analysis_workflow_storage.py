from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from math import pi

import pytest
from reconstellate_core.fragment_assembly import (
    AssemblyMember,
    AssemblyMemberKind,
    CorrespondenceKind,
    JoinCorrespondence,
)
from reconstellate_core.geometry2d import CurveChain2D, Point2D
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_approximation import (
    ApproximationMethod,
    ApproximationTolerance,
    BoundaryObservation,
    ProfileApproximationRequest,
    ProfileBoundaryRole,
)
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.section_extraction import (
    ProfileSeries,
    ProfileSeriesEntry,
    SectionCandidate,
    SectionCandidateStatus,
    SectionDefinition,
    SectionExtractionResult,
    SectionFamilyDefinition,
    SectionFamilyKind,
    SectionPath,
    SectionPathStatus,
    SectionPlane3D,
    SectionResourceBudget,
    SectionSourceKind,
)
from reconstellate_core.units import LengthUnit
from reconstellate_services.fragment_assembly import (
    FragmentAssemblyService,
    FragmentJoinService,
)
from reconstellate_services.profile_approximation import ProfileApproximationService
from reconstellate_storage.migrations import MIGRATIONS, apply_migrations
from reconstellate_storage.repositories import SQLiteAnalysisWorkflowRepository

NOW = datetime(2026, 10, 5, 9, 0, tzinfo=UTC)


def eid(value: str) -> EntityId:
    return EntityId(value)


def id_factory(prefix: str):
    index = 0

    def create() -> EntityId:
        nonlocal index
        index += 1
        return eid(f"{prefix}-{index}")

    return create


def connection() -> sqlite3.Connection:
    result = sqlite3.connect(":memory:")
    result.row_factory = sqlite3.Row
    apply_migrations(result)
    return result


def transform(name: str, source: str, target: str) -> Transform3D:
    return Transform3D(
        eid(name), eid(source), eid(target), Point3D(0.0, 0.0, 0.0), Quaternion.identity()
    )


def join_and_assembly():
    correspondence = JoinCorrespondence(
        eid("correspondence"),
        CorrespondenceKind.POINT,
        eid("fragment-a"),
        eid("fragment-b"),
        Point3D(0.0, 0.0, 0.0),
        Point3D(0.0, 0.0, 0.0),
        None,
        None,
        (eid("evidence"),),
    )
    join = FragmentJoinService(clock=lambda: NOW, id_factory=id_factory("join")).create_candidate(
        eid("fragment-a"),
        eid("fragment-b"),
        transform("join-transform", "fragment-b-frame", "fragment-a-frame"),
        (correspondence,),
        method_id="manual-correspondence",
        backend_id="baseline",
        backend_version="1",
        score=0.8,
        uncertainty=Uncertainty(confidence=0.8, standard_deviation=0.1),
    )
    members = tuple(
        AssemblyMember(
            eid(name),
            eid(f"{name}-revision"),
            AssemblyMemberKind.MESH_OBJECT,
            transform(f"{name}-transform", f"{name}-frame", "assembly-frame"),
        )
        for name in ("fragment-a", "fragment-b")
    )
    assembly = FragmentAssemblyService(clock=lambda: NOW, id_factory=id_factory("assembly")).create(
        eid("assembly-frame"), members, joins=(join,)
    )
    return join, assembly


def section_entities():
    source_revision = eid("source-r1")
    orientation = eid("orientation-r1")
    alignment = eid("alignment-r1")
    definition = SectionDefinition(
        eid("section"),
        eid("section-r1"),
        1,
        None,
        SectionSourceKind.MESH_OBJECT,
        eid("source"),
        source_revision,
        eid("source-frame"),
        eid("section-frame"),
        orientation,
        alignment,
        SectionPlane3D(Point3D(0.0, 0.0, 0.0), Point3D(0.0, 0.0, 1.0)),
        Point3D(0.0, 0.0, 0.0),
        Point3D(0.0, 0.0, 1.0),
        0.0,
        LengthUnit.MILLIMETRE,
        0.01,
        (Parameter("policy", "baseline"),),
        Provenance(
            "section.create",
            "test",
            parent_ids=(source_revision, orientation, alignment),
            created_at=NOW,
        ),
        NOW,
    )
    path = SectionPath(
        (Point3D(0.0, 0.0, 0.0), Point3D(1.0, 0.0, 0.0)),
        (Point2D(0.0, 0.0), Point2D(1.0, 0.0)),
        False,
        1.0,
        SectionPathStatus.CONTINUOUS,
        (0,),
    )
    candidate = SectionCandidate(
        eid("candidate"),
        definition.revision_id,
        (path,),
        (),
        (),
        1.0,
        0.5,
        1.0,
        None,
        0.0,
        Uncertainty(confidence=0.9, standard_deviation=0.0),
        SectionCandidateStatus.VALID,
        (),
        Provenance(
            "section.extract",
            "test",
            parent_ids=(definition.revision_id,),
            created_at=NOW,
        ),
    )
    result = SectionExtractionResult(
        eid("result"),
        definition.revision_id,
        candidate,
        "baseline",
        "1",
        Provenance(
            "section.result",
            "test",
            parent_ids=(definition.revision_id, candidate.id),
            created_at=NOW,
        ),
        NOW,
    )
    evidence = eid("family-evidence")
    family = SectionFamilyDefinition(
        eid("family"),
        SectionSourceKind.MESH_OBJECT,
        eid("source"),
        source_revision,
        orientation,
        alignment,
        eid("source-frame"),
        eid("section-frame"),
        SectionFamilyKind.RADIAL,
        Point3D(0.0, 0.0, 0.0),
        Point3D(0.0, 0.0, 1.0),
        Point3D(1.0, 0.0, 0.0),
        0.0,
        pi,
        pi,
        (),
        False,
        LengthUnit.MILLIMETRE,
        0.01,
        SectionResourceBudget(2, 100),
        evidence,
        Provenance(
            "section.family",
            "test",
            parent_ids=(source_revision, orientation, alignment, evidence),
            created_at=NOW,
        ),
        NOW,
    )
    series = ProfileSeries(
        eid("series"),
        family.id,
        (
            ProfileSeriesEntry(
                1, definition.revision_id, 0.0, result.id, candidate.id, candidate.status
            ),
        ),
        Provenance("series", "test", parent_ids=(family.id,), created_at=NOW),
        NOW,
    )
    return definition, result, family, series


def approximation_entities():
    outer = CurveChain2D((Point2D(10.0, 0.0), Point2D(10.2, 1.0), Point2D(10.0, 2.0)))
    inner = CurveChain2D((Point2D(8.0, 0.0), Point2D(8.4, 1.0), Point2D(8.0, 2.0)))
    request = ProfileApproximationRequest(
        eid("approx-request"),
        eid("observed"),
        eid("observed-r1"),
        eid("profile-frame"),
        LengthUnit.MILLIMETRE,
        BoundaryObservation(ProfileBoundaryRole.OUTER, outer),
        BoundaryObservation(ProfileBoundaryRole.INNER, inner),
        ApproximationMethod.MOVING_AVERAGE,
        ApproximationTolerance(0.5, 2),
        (),
        1.0,
        Provenance("request", "test", parent_ids=(eid("observed-r1"),), created_at=NOW),
        NOW,
    )
    result = ProfileApproximationService(
        clock=lambda: NOW, id_factory=id_factory("approx")
    ).approximate(request)
    return request, result


def test_migration_v9_preserves_v8_rows() -> None:
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    apply_migrations(db, MIGRATIONS[:8])
    db.execute(
        "INSERT INTO derived_workflow_entities VALUES (?, ?, ?, ?, ?)",
        ("fixture", "id", "parent", 1, '{"value":1}'),
    )
    db.commit()

    assert apply_migrations(db, MIGRATIONS[:9]) == 9
    assert (
        db.execute("SELECT payload_json FROM derived_workflow_entities WHERE id = 'id'").fetchone()[
            0
        ]
        == '{"value":1}'
    )


def test_join_and_assembly_revision_round_trip_and_conflict() -> None:
    db = connection()
    repository = SQLiteAnalysisWorkflowRepository(db)
    join, assembly = join_and_assembly()

    repository.append_join(join, None)
    repository.append_assembly(assembly, None)

    assert repository.get_join(join.id) == join
    assert repository.get_join_revision(join.revision_id) == join
    assert repository.get_assembly(assembly.id) == assembly
    with pytest.raises(ValueError, match="predecessor conflict"):
        repository.append_join(join, eid("wrong"))


def test_section_family_series_and_approximation_reopen_canonically() -> None:
    db = connection()
    repository = SQLiteAnalysisWorkflowRepository(db)
    definition, result, family, series = section_entities()
    request, approximation = approximation_entities()

    repository.save_section(definition, result)
    repository.save_profile_series(family, series)
    repository.save_approximation(request, approximation)

    assert repository.get_section_definition(definition.revision_id) == definition
    assert repository.get_section_result(result.id) == result
    assert repository.get_section_family(family.id) == family
    assert repository.get_profile_series(series.id) == series
    assert repository.get_approximation_request(request.id) == request
    assert repository.get_approximation_result(approximation.id) == approximation
    payloads = tuple(
        row[0]
        for row in db.execute(
            "SELECT payload_json FROM analysis_workflow_entities ORDER BY entity_kind"
        )
    )
    assert all(
        json.dumps(json.loads(item), sort_keys=True, separators=(",", ":")) == item
        for item in payloads
    )
    assert not any("vertices" in item or "triangles" in item for item in payloads)


def test_section_aggregate_failure_rolls_back_definition() -> None:
    db = connection()
    repository = SQLiteAnalysisWorkflowRepository(db)
    definition, result, _, _ = section_entities()
    db.execute(
        "INSERT INTO analysis_workflow_entities VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("section_result", str(result.id), "existing", None, 1, 1, "{}"),
    )
    db.commit()

    with pytest.raises(sqlite3.IntegrityError):
        repository.save_section(definition, result)

    assert repository.get_section_definition(definition.revision_id) is None
