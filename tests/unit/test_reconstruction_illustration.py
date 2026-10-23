from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from reconstellate_core.geometry2d import (
    Axis2D,
    Curve2D,
    CurveChain2D,
    CurveLoop2D,
    Point2D,
    Profile2D,
    ProfileContour2D,
    ProfileExtent,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_descriptors import ContextConstraintMode
from reconstellate_core.profile_lifecycle import EvidenceKind, EvidenceRef, ObservedProfileV2
from reconstellate_core.profile_matching import ComponentWeight, ReferenceSearchContext
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.reconstruction import (
    ReconstructionConstraintStatus,
    ReconstructionHypothesisStatus,
    ReconstructionMethodKind,
    ReconstructionPreviewStatus,
)
from reconstellate_core.technical_illustration import (
    ContourPrimitive,
    DimensionPrimitive,
    DrawingScale,
    HatchingPrimitive,
    IllustrationSheet,
    IllustrationStyle,
    LabelPrimitive,
    SectionPrimitive,
)
from reconstellate_core.units import LengthUnit
from reconstellate_domains import reference_archaeological_style
from reconstellate_services.reconstruction import (
    SURFACE_OF_REVOLUTION_V1,
    ReconstructionService,
    SurfaceOfRevolutionBackend,
)
from reconstellate_services.technical_illustration import TechnicalIllustrationService
from reconstellate_storage.migrations import MIGRATIONS, apply_migrations
from reconstellate_storage.repositories import SQLiteDerivedWorkflowRepository

NOW = datetime(2026, 10, 5, 5, 0, tzinfo=UTC)


def entity(value: str) -> EntityId:
    return EntityId(value)


def id_sequence(prefix: str):
    values = iter(entity(f"{prefix}-{index}") for index in range(100))
    return lambda: next(values)


def loop_points() -> tuple[Point2D, ...]:
    return (
        Point2D(2.0, 0.0),
        Point2D(3.0, 0.0),
        Point2D(3.0, 5.0),
        Point2D(2.0, 5.0),
    )


def observed(points: tuple[Point2D, ...] | None = None, *, unit=LengthUnit.MILLIMETRE):
    points = points or loop_points()
    profile = Profile2D(
        entity("profile-geometry"),
        Curve2D(points, closed=True),
        unit,
        entity("profile-frame"),
    )
    return ObservedProfileV2(
        entity("observed-profile"),
        profile,
        EvidenceRef(EvidenceKind.IMPORTED_PROFILE, entity("profile-evidence")),
        Provenance("profile.accept", "test", parent_ids=(profile.id,), created_at=NOW),
    )


def complete_contour(points: tuple[Point2D, ...] | None = None) -> ProfileContour2D:
    return ProfileContour2D(
        CurveLoop2D(points or loop_points()),
        ProfileExtent.COMPLETE_MATERIAL_SECTION,
    )


def setup(service: ReconstructionService, **changes):
    base = service.create_setup(
        observed(),
        entity("profile-revision"),
        entity("acceptance-revision"),
        complete_contour(),
        entity("axis"),
        entity("axis-revision"),
        Axis2D(Point2D(0.0, 0.0), Point2D(0.0, 1.0)),
        radial_samples=8,
        parameters=(Parameter("weld_tolerance", 1e-9),),
    )
    return replace(base, **changes)


def reconstruction_service(prefix: str = "reconstruction") -> ReconstructionService:
    return ReconstructionService(
        clock=lambda: NOW,
        id_factory=id_sequence(prefix),
    )


def test_method_contract_reports_capabilities_without_restricting_future_methods() -> None:
    assert SURFACE_OF_REVOLUTION_V1.kind is ReconstructionMethodKind.SURFACE_OF_REVOLUTION
    assert SURFACE_OF_REVOLUTION_V1.requires_axis is True
    assert "closed_material_section" in SURFACE_OF_REVOLUTION_V1.supported_topologies
    assert "derived_triangle_mesh" in SURFACE_OF_REVOLUTION_V1.capabilities


def test_preflight_requires_accepted_metric_closed_geometry_and_exact_axis_revision() -> None:
    service = reconstruction_service("preflight")
    report = service.preflight(setup(service))

    assert report.ready
    assert {item.status for item in report.checks} == {ReconstructionConstraintStatus.SATISFIED}
    assert {item.code for item in report.checks} >= {
        "accepted_geometry",
        "axis_revision",
        "closed_material_section",
        "no_axis_to_rim_mouth_cap",
        "physical_scale",
    }


def test_surface_of_revolution_generates_deterministic_profile_mesh() -> None:
    service = reconstruction_service("mesh")
    draft = setup(service)
    preview = service.preview(draft)

    assert preview.status is ReconstructionPreviewStatus.SUCCEEDED
    assert preview.geometry is not None
    assert len(preview.geometry.vertices) == 32
    assert len(preview.geometry.triangles) == 64
    assert preview.geometry.bounds.minimum.z == pytest.approx(0.0)
    assert preview.geometry.bounds.maximum.z == pytest.approx(5.0)


def test_confirm_creates_derived_reference_and_candidate_only_after_review() -> None:
    service = reconstruction_service("confirm")
    draft = setup(service)
    preview = service.preview(draft)
    result = service.confirm(draft, preview, uncertainty=Uncertainty(confidence=0.9))

    assert result.hypothesis.status is ReconstructionHypothesisStatus.CANDIDATE
    assert result.geometry_reference.input_snapshot_id == result.input_snapshot.id
    assert result.geometry_reference.content_sha256
    assert result.geometry_reference.storage_key.startswith("derived/reconstruction/")
    assert result.hypothesis.generated_geometry_id == result.geometry_reference.id
    assert result.input_snapshot.profile_revision_id == entity("profile-revision")
    assert result.input_snapshot.axis_revision_id == entity("axis-revision")


def test_incomplete_profile_and_axis_to_rim_cap_are_rejected_by_preflight() -> None:
    service = reconstruction_service("invalid")
    incomplete = ProfileContour2D(
        CurveChain2D(loop_points()[:-1]),
        ProfileExtent.PARTIAL,
    )
    incomplete_report = service.preflight(setup(service, contour=incomplete))
    cap_points = (
        Point2D(0.0, 5.0),
        Point2D(2.0, 5.0),
        Point2D(2.0, 0.0),
        Point2D(0.0, 0.0),
    )
    capped = service.create_setup(
        observed(cap_points),
        entity("capped-profile-revision"),
        entity("capped-acceptance-revision"),
        complete_contour(cap_points),
        entity("axis"),
        entity("axis-revision"),
        Axis2D(Point2D(0.0, 0.0), Point2D(0.0, 1.0)),
        radial_samples=8,
    )
    cap_report = service.preflight(capped)

    assert not incomplete_report.ready
    assert (
        next(
            item for item in incomplete_report.checks if item.code == "closed_material_section"
        ).status
        is ReconstructionConstraintStatus.VIOLATED
    )
    assert (
        next(item for item in cap_report.checks if item.code == "no_axis_to_rim_mouth_cap").status
        is ReconstructionConstraintStatus.VIOLATED
    )


def test_cancel_and_failed_preview_create_no_persistent_entities() -> None:
    calls = 0

    def next_id() -> EntityId:
        nonlocal calls
        calls += 1
        return entity(f"unexpected-{calls}")

    service = ReconstructionService(clock=lambda: NOW, id_factory=next_id)
    draft = setup(service, length_unit=LengthUnit.PIXEL)
    preview = service.preview(draft)

    assert preview.status is ReconstructionPreviewStatus.FAILED
    assert preview.geometry is None
    assert service.cancel(draft) is None
    assert calls == 0
    with pytest.raises(ValueError, match="successful preview"):
        service.confirm(draft, preview, uncertainty=Uncertainty(confidence=0.1))


def test_backend_preview_failure_keeps_setup_and_creates_no_derived_reference() -> None:
    class FailingBackend(SurfaceOfRevolutionBackend):
        backend_id = "failing-reconstruction"

        def generate(self, setup):
            raise RuntimeError("controlled failure")

    service = ReconstructionService(
        FailingBackend(), clock=lambda: NOW, id_factory=id_sequence("failure")
    )
    draft = setup(service)
    preview = service.preview(draft)

    assert preview.status is ReconstructionPreviewStatus.FAILED
    assert preview.geometry is None
    assert preview.diagnostics is not None and "controlled failure" in preview.diagnostics
    assert draft.radial_samples == 8


def test_preview_must_match_effective_review_snapshot_and_backend_identity() -> None:
    service = reconstruction_service("snapshot")
    draft = setup(service)
    preview = service.preview(draft)

    with pytest.raises(ValueError, match="no longer matches"):
        service.confirm(
            replace(draft, radial_samples=12),
            preview,
            uncertainty=Uncertainty(confidence=0.8),
        )
    with pytest.raises(ValueError, match="backend or method"):
        service.confirm(
            draft,
            replace(preview, backend_version="other"),
            uncertainty=Uncertainty(confidence=0.8),
        )


def test_reference_context_is_frozen_but_does_not_modify_generated_geometry() -> None:
    service = reconstruction_service("context")
    context = ReferenceSearchContext(
        entity("search-context"),
        (),
        (),
        None,
        None,
        ContextConstraintMode.SOFT,
        (ComponentWeight("geometry", 1.0),),
        NOW,
    )
    plain = setup(service)
    contextual = replace(
        plain,
        search_context=context,
        analogue_reference_ids=(entity("analogue-a"), entity("analogue-b")),
    )
    plain_preview = service.preview(plain)
    contextual_preview = service.preview(contextual)
    result = service.confirm(
        contextual,
        contextual_preview,
        uncertainty=Uncertainty(confidence=0.75),
    )

    assert plain_preview.geometry == contextual_preview.geometry
    assert result.input_snapshot.search_context_id == context.id
    assert result.input_snapshot.analogue_reference_ids == (
        entity("analogue-a"),
        entity("analogue-b"),
    )


def generic_style() -> IllustrationStyle:
    return IllustrationStyle(
        entity("generic-style"),
        "Generic technical section",
        "test-provider",
        "1.0",
        0.3,
        "section-fill",
        0.15,
        1.0,
        0.15,
        1.0,
        "Sans",
        3.0,
    )


def test_technical_illustration_generates_all_generic_vector_primitives() -> None:
    service = TechnicalIllustrationService(clock=lambda: NOW, id_factory=id_sequence("drawing"))
    scene = service.create_profile_scene(
        entity("source-profile"),
        entity("source-profile-revision"),
        entity("profile-frame"),
        complete_contour(),
        LengthUnit.MILLIMETRE,
        generic_style(),
        IllustrationSheet("A4", 210.0, 297.0, 10.0, LengthUnit.MILLIMETRE),
        DrawingScale(1.0, 1.0),
        title="Profile section",
    )

    assert any(isinstance(item, SectionPrimitive) for item in scene.primitives)
    assert any(isinstance(item, ContourPrimitive) for item in scene.primitives)
    assert any(isinstance(item, HatchingPrimitive) for item in scene.primitives)
    assert any(isinstance(item, DimensionPrimitive) for item in scene.primitives)
    assert any(isinstance(item, LabelPrimitive) for item in scene.primitives)
    assert tuple(item.ordinal for item in scene.primitives) == tuple(range(1, 8))


def test_scene_preserves_sheet_scale_source_style_and_export_provenance() -> None:
    service = TechnicalIllustrationService(clock=lambda: NOW, id_factory=id_sequence("metadata"))
    style = generic_style()
    sheet = IllustrationSheet("A3", 297.0, 420.0, 12.0, LengthUnit.MILLIMETRE)
    scale = DrawingScale(1.0, 2.0)
    scene = service.create_profile_scene(
        entity("source-profile"),
        entity("source-profile-revision"),
        entity("profile-frame"),
        complete_contour(),
        LengthUnit.MILLIMETRE,
        style,
        sheet,
        scale,
        title="Profile section",
        export_parameters=(Parameter("target", "svg"),),
    )

    assert scene.sheet == sheet
    assert scene.scale.label == "1:2"
    assert scene.style_id == style.id
    assert scene.export_parameters == (Parameter("target", "svg"),)
    assert {entity("source-profile-revision"), style.id} <= set(scene.provenance.parent_ids)


def test_archaeological_style_is_an_explicit_domain_preset() -> None:
    style = reference_archaeological_style()

    assert style.provider_id == "reconstellate-domain-archaeology"
    assert style.name == "Reference archaeological section"
    assert {item.name for item in style.extension_parameters} == {
        "hatch_convention",
        "preset_scope",
    }


def workflow_connection(version: int = 8) -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection, MIGRATIONS[:version])
    return connection


def illustration_scene():
    return TechnicalIllustrationService(
        clock=lambda: NOW, id_factory=id_sequence("stored-drawing")
    ).create_profile_scene(
        entity("source-profile"),
        entity("source-profile-revision"),
        entity("profile-frame"),
        complete_contour(),
        LengthUnit.MILLIMETRE,
        generic_style(),
        IllustrationSheet("A4", 210.0, 297.0, 10.0, LengthUnit.MILLIMETRE),
        DrawingScale(1.0, 1.0),
        title="Stored profile section",
    )


def test_migration_v8_preserves_v7_3d_metadata() -> None:
    connection = workflow_connection(version=7)
    try:
        connection.execute(
            """
            INSERT INTO three_d_entities(
                entity_kind, revision_id, stable_id, parent_id,
                ordinal, schema_version, payload_json
            ) VALUES ('common_frame', 'frame-r1', 'frame', NULL, 1, 1, '{}')
            """
        )
        connection.commit()
        assert apply_migrations(connection, MIGRATIONS[:8]) == 8
        assert (
            connection.execute(
                "SELECT payload_json FROM three_d_entities WHERE revision_id = 'frame-r1'"
            ).fetchone()[0]
            == "{}"
        )
        assert (
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name = 'derived_workflow_entities'"
            ).fetchone()
            is not None
        )
    finally:
        connection.close()


def test_storage_reopens_reconstruction_metadata_and_illustration_without_mesh_bytes() -> None:
    connection = workflow_connection()
    try:
        service = reconstruction_service("stored-reconstruction")
        draft = setup(service)
        result = service.confirm(
            draft,
            service.preview(draft),
            uncertainty=Uncertainty(confidence=0.9),
        )
        scene = illustration_scene()
        repository = SQLiteDerivedWorkflowRepository(connection)
        repository.save_reconstruction(
            result.input_snapshot, result.geometry_reference, result.hypothesis
        )
        repository.save_illustration(scene)

        assert (
            repository.get_reconstruction_input(result.input_snapshot.id) == result.input_snapshot
        )
        assert (
            repository.get_generated_geometry(result.geometry_reference.id)
            == result.geometry_reference
        )
        assert repository.get_reconstruction_hypothesis(result.hypothesis.id) == result.hypothesis
        assert repository.get_illustration(scene.id) == scene
        payloads = " ".join(
            row[0]
            for row in connection.execute("SELECT payload_json FROM derived_workflow_entities")
        )
        assert '"vertices"' not in payloads
        assert '"triangles"' not in payloads
    finally:
        connection.close()


def test_reconstruction_metadata_aggregate_rolls_back_atomically() -> None:
    connection = workflow_connection()
    try:
        service = reconstruction_service("rollback-reconstruction")
        draft = setup(service)
        result = service.confirm(
            draft,
            service.preview(draft),
            uncertainty=Uncertainty(confidence=0.8),
        )
        connection.execute(
            """
            CREATE TRIGGER fail_reconstruction_hypothesis
            BEFORE INSERT ON derived_workflow_entities
            WHEN NEW.entity_kind = 'reconstruction_hypothesis'
            BEGIN SELECT RAISE(ABORT, 'controlled aggregate failure'); END
            """
        )
        with pytest.raises(sqlite3.IntegrityError, match="controlled aggregate failure"):
            SQLiteDerivedWorkflowRepository(connection).save_reconstruction(
                result.input_snapshot, result.geometry_reference, result.hypothesis
            )
        assert (
            connection.execute("SELECT COUNT(*) FROM derived_workflow_entities").fetchone()[0] == 0
        )
    finally:
        connection.close()
