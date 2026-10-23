from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from reconstellate_core.archaeology_context import (
    ChronologicalInterval,
    ConceptRef,
    ContextRecordCharacter,
    ContextStatus,
    GeographicRadiusFilter,
    PlaceRef,
    VocabularyQuery,
)
from reconstellate_core.archaeology_serialization import (
    archaeological_context_from_dict,
    archaeological_context_to_dict,
    vocabulary_snapshot_from_dict,
    vocabulary_snapshot_to_dict,
)
from reconstellate_core.combined_profile_matching import (
    CombinedContextComponent,
    CombinedPartFit,
    CombinedProfileInput,
    MaterialSectionPolicy,
    PlacedProfileInput,
    PlacementRole,
    PlacementValidationState,
    UnobservedProfileGap,
)
from reconstellate_core.combined_profile_matching_serialization import (
    combined_profile_fit_from_dict,
    combined_profile_fit_to_dict,
    combined_profile_group_from_dict,
    combined_profile_group_to_dict,
    combined_profile_hypothesis_from_dict,
    combined_profile_hypothesis_to_dict,
    combined_profile_pair_review_from_dict,
    combined_profile_pair_review_to_dict,
    profile_placement_alternative_from_dict,
    profile_placement_alternative_to_dict,
)
from reconstellate_core.combined_profile_workflow import (
    CombinedFitAttemptStatus,
    CombinedFitFreshnessStatus,
    CombinedFitStage,
    CombinedReviewStatus,
    PlacementAxisPolicy,
    PlacementEditInputMode,
    ReferenceProfilePresentationMode,
)
from reconstellate_core.combined_profile_workflow_serialization import (
    combined_fit_attempt_from_dict,
    combined_fit_attempt_to_dict,
    combined_fit_request_from_dict,
    combined_fit_request_to_dict,
)
from reconstellate_core.frames import (
    AxisOrientation2D,
    CoordinateFrame2D,
    CoordinateHandedness2D,
)
from reconstellate_core.geometry2d import Point2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import ProfileLibraryQuery
from reconstellate_core.library_serialization import (
    library_profile_metadata_from_dict,
    library_profile_metadata_to_dict,
    profile_collection_membership_from_dict,
    profile_collection_membership_to_dict,
    profile_collection_revision_from_dict,
    profile_collection_revision_to_dict,
)
from reconstellate_core.library_source_serialization import (
    external_attributed_assertion_from_dict,
    external_attributed_assertion_to_dict,
    external_record_change_proposal_from_dict,
    external_record_change_proposal_to_dict,
    external_record_link_from_dict,
    external_record_link_to_dict,
    external_record_snapshot_from_dict,
    external_record_snapshot_to_dict,
    profile_subject_assignment_from_dict,
    profile_subject_assignment_to_dict,
    reference_profile_record_from_dict,
    reference_profile_record_to_dict,
    subject_ref_revision_from_dict,
    subject_ref_revision_to_dict,
)
from reconstellate_core.library_sources import (
    AttributedField,
    ChangeDecisionOutcome,
    ExternalRecordLinkRole,
    LibraryOwnerKind,
    ReferenceProfileSourceKind,
)
from reconstellate_core.profile_descriptor_serialization import (
    profile_feature_descriptor_from_dict,
    profile_feature_descriptor_to_dict,
)
from reconstellate_core.profile_descriptors import (
    ContextConstraintMode,
    DescriptorValue,
    ReferenceCorpusQuery,
)
from reconstellate_core.profile_fitting import (
    FitAttemptStatus,
    FitScoreComponent,
    ProfileHeightDirection,
    ProfileInterval,
    ProfileSurfacePolicy,
    ResidualChannel,
    ResidualSample,
    ResidualSummary,
    RigidTransform2D,
    SurfaceFitMetrics,
)
from reconstellate_core.profile_fitting_serialization import (
    profile_fit_alternative_from_dict,
    profile_fit_alternative_to_dict,
    profile_fit_attempt_from_dict,
    profile_fit_attempt_to_dict,
    profile_fit_request_from_dict,
    profile_fit_request_to_dict,
)
from reconstellate_core.profile_match_review import PairReviewStatus
from reconstellate_core.profile_match_review_serialization import (
    profile_match_hypothesis_from_dict,
    profile_match_hypothesis_to_dict,
    profile_pair_review_from_dict,
    profile_pair_review_to_dict,
)
from reconstellate_core.profile_matching import (
    RetrievalAttemptStatus,
)
from reconstellate_core.profile_matching_serialization import (
    profile_retrieval_attempt_from_dict,
    profile_retrieval_attempt_to_dict,
    profile_retrieval_candidate_from_dict,
    profile_retrieval_candidate_to_dict,
    profile_retrieval_request_from_dict,
    profile_retrieval_request_to_dict,
)
from reconstellate_core.provenance import Parameter, Uncertainty
from reconstellate_core.raster import PixelPoint, RasterRegionRevision, RasterRegionRole
from reconstellate_core.serialization import (
    calibration_revision_from_dict,
    coordinate_frame2d_from_dict,
    coordinate_transform2d_from_dict,
    external_source_from_dict,
    raster_digitisation_run_from_dict,
    raster_page_reference_from_dict,
    raster_profile_axis_evidence_from_dict,
    raster_profile_candidate_from_dict,
    raster_profile_evidence_from_dict,
    raster_region_revision_from_dict,
    reference_profile_v2_from_dict,
)
from reconstellate_core.units import LengthUnit
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.accepted_profile_workflow import AcceptedProfileWorkflowService
from reconstellate_services.combined_profile_matching import (
    CombinedProfileMatchingService,
)
from reconstellate_services.combined_profile_workflow import (
    CombinedProfileWorkflowService,
)
from reconstellate_services.library_sources import (
    ExternalRecordService,
    ReferenceProfileImportService,
)
from reconstellate_services.profile_context import ProfileContextService, VocabularyService
from reconstellate_services.profile_editing import ProfileEditingService
from reconstellate_services.profile_fitting import (
    FitAlternativeDraft,
    ProfileFittingService,
)
from reconstellate_services.profile_match_review import ProfileMatchReviewService
from reconstellate_services.profile_retrieval import (
    MeanAbsoluteDescriptorScorer,
    ProfileEligibilityMode,
    ProfileRetrievalService,
)
from reconstellate_services.profile_review import ProfileReviewService
from reconstellate_services.reference_corpus import (
    LibrarySubjectService,
    ProfileDescriptorService,
    ReferenceCorpusService,
)
from reconstellate_storage.migrations import apply_migrations
from reconstellate_storage.repositories import (
    RevisionConflictError,
    SQLiteCombinedProfileMatchingRepository,
    SQLiteExternalSourceRepository,
    SQLiteProfileFitRepository,
    SQLiteProfileGraphRepository,
    SQLiteProfileLibraryRepository,
    SQLiteProfileRetrievalRepository,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def populate_accepted_graph(
    connection: sqlite3.Connection,
):
    source = external_source_from_dict(load("external_source.json"))
    page = raster_page_reference_from_dict(load("raster_page_reference_v1.json"))
    profile_region = raster_region_revision_from_dict(load("raster_region_revision_v1.json"))
    profile_region = replace(
        profile_region,
        top_left=PixelPoint(profile_region.top_left.x, 10.0),
        bottom_right=PixelPoint(profile_region.bottom_right.x, 200.0),
    )
    scale_region = RasterRegionRevision(
        region_id=EntityId("region-v2-02"),
        revision_id=EntityId("region-v2-02-revision-01"),
        page_id=page.id,
        role=RasterRegionRole.SCALE,
        top_left=PixelPoint(20.0, 30.0),
        bottom_right=PixelPoint(150.0, 60.0),
        revision=1,
        label="Scale",
    )
    calibration = calibration_revision_from_dict(load("calibration_revision_v1.json"))
    axis = raster_profile_axis_evidence_from_dict(load("raster_profile_axis_evidence_v1.json"))
    image_frame = CoordinateFrame2D(
        id=EntityId("image-frame-v2-01"),
        unit=LengthUnit.PIXEL,
        axis_orientation=AxisOrientation2D.IMAGE_Y_DOWN,
        handedness=CoordinateHandedness2D.RIGHT_HANDED,
    )
    profile_frame = coordinate_frame2d_from_dict(load("coordinate_frame2d_v1.json"))
    transform = coordinate_transform2d_from_dict(load("coordinate_transform2d_v1.json"))
    evidence = raster_profile_evidence_from_dict(load("raster_profile_evidence_v1.json"))
    run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
    candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))

    SQLiteExternalSourceRepository(connection).save(source)
    graph = SQLiteProfileGraphRepository(connection)
    graph.save_page(page)
    graph.append_region_revision(profile_region, None)
    graph.append_region_revision(scale_region, None)
    graph.append_calibration_revision(calibration, None)
    graph.append_axis_revision(axis, None)
    graph.save_frame(image_frame)
    graph.save_frame(profile_frame)
    graph.save_coordinate_transform(transform)
    graph.save_raster_evidence(evidence)
    graph.save_run_with_candidates(run, (candidate,))
    accepted = ProfileReviewService().accept(candidate, graph)
    assert accepted.observed is not None
    return source, accepted.observed, accepted.decision


def test_profile_library_round_trip_collections_filters_and_revisions(tmp_path: Path) -> None:
    database_path = tmp_path / "library.sqlite3"
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    try:
        source, observed, decision = populate_accepted_graph(connection)
        repository = SQLiteProfileLibraryRepository(connection)
        library = AcceptedProfileLibraryService(repository)

        metadata = library.register_accepted(
            observed,
            decision,
            source.id,
            "Bowl profile 12",
            tags=("Publication", "Bowl", "bowl"),
            notes="Reviewed against the source drawing",
        )
        second_run_source = raster_digitisation_run_from_dict(
            load("raster_digitisation_run_v1.json")
        )
        second_candidate_source = raster_profile_candidate_from_dict(
            load("raster_profile_candidate_v1.json")
        )
        second_candidate_id = EntityId("candidate-v2-02")
        second_run = replace(
            second_run_source,
            id=EntityId("digitisation-run-v2-02"),
            candidate_ids=(second_candidate_id,),
        )
        second_candidate = replace(
            second_candidate_source,
            id=second_candidate_id,
            run_id=second_run.id,
            profile=replace(
                second_candidate_source.profile,
                id=EntityId("candidate-profile-v2-02"),
            ),
            provenance=replace(
                second_candidate_source.provenance,
                parent_ids=(second_run.id, second_candidate_source.evidence_id),
            ),
        )
        graph = SQLiteProfileGraphRepository(connection)
        graph.save_run_with_candidates(second_run, (second_candidate,))
        edit_session = ProfileEditingService().begin(
            second_candidate.profile,
            parent_entity_id=second_candidate.id,
        )
        point_before = edit_session.current_points[1]
        point_after = Point2D(point_before.x + 0.25, point_before.y)
        edit_session.replace_point(1, point_after)
        edit_session.undo()
        assert edit_session.current_points[1] == point_before
        edit_session.redo()
        assert edit_session.current_points[1] == point_after
        edited = edit_session.commit()
        second_acceptance = AcceptedProfileWorkflowService(graph, library).accept_and_register(
            second_candidate,
            source.id,
            "Cup profile 3",
            edited=edited,
            tags=("cup",),
        )
        assert second_acceptance.review.observed is not None
        assert second_acceptance.review.observed.profile.geometry.points[1] == point_after
        assert second_acceptance.review.observed.provenance.manual_history_id == edited.history.id
        second_metadata = second_acceptance.metadata
        collection = library.create_collection("Working set", "Profiles for comparison")
        membership = library.set_membership(collection.collection_id, observed.id, active=True)

        assert (
            library_profile_metadata_from_dict(library_profile_metadata_to_dict(metadata))
            == metadata
        )
        assert (
            profile_collection_revision_from_dict(profile_collection_revision_to_dict(collection))
            == collection
        )
        assert (
            profile_collection_membership_from_dict(
                profile_collection_membership_to_dict(membership)
            )
            == membership
        )
        assert metadata.tags == ("bowl", "publication")
        assert library.query(ProfileLibraryQuery(text="source drawing"))[0].observed == observed
        assert (
            library.query(ProfileLibraryQuery(required_tags=frozenset({"bowl"})))[0].metadata
            == metadata
        )
        assert len(library.query(ProfileLibraryQuery(source_ids=frozenset({source.id})))) == 2
        assert library.query(
            ProfileLibraryQuery(collection_ids=frozenset({collection.collection_id}))
        )[0].collection_ids == (collection.collection_id,)
        assert library.query(ProfileLibraryQuery(units=frozenset({LengthUnit.METRE}))) == ()
        assert "geometry" not in library_profile_metadata_to_dict(second_metadata)

        revised = library.revise_metadata(
            observed.id,
            display_name="Bowl profile 12A",
            tags=("Bowl", "Revised"),
            notes=None,
        )
        assert revised.revision == 2
        assert revised.supersedes_revision_id == metadata.revision_id
        assert library.get(observed.id).metadata == revised  # type: ignore[union-attr]
        assert (
            library.set_membership(collection.collection_id, observed.id, active=True) == membership
        )

        removed = library.set_membership(collection.collection_id, observed.id, active=False)
        assert removed.revision == 2
        assert (
            library.query(ProfileLibraryQuery(collection_ids=frozenset({collection.collection_id})))
            == ()
        )

        with pytest.raises(ValueError, match="already registered"):
            library.register_accepted(observed, decision, source.id, "Duplicate")
        with pytest.raises(RevisionConflictError):
            repository.append_profile_metadata(revised, metadata.revision_id)
    finally:
        connection.close()

    reopened = sqlite3.connect(database_path)
    reopened.row_factory = sqlite3.Row
    try:
        library = AcceptedProfileLibraryService(SQLiteProfileLibraryRepository(reopened))
        item = library.get(observed.id)
        assert item is not None
        assert item.metadata.display_name == "Bowl profile 12A"
        assert item.collection_ids == ()
        assert library.list_collections()[0].name == "Working set"
        reopened_items = library.query()
        assert len(reopened_items) == 2
        reopened_edited = next(
            item
            for item in reopened_items
            if item.metadata.profile_id == second_metadata.profile_id
        )
        assert reopened_edited.observed.profile.geometry.points[1] == point_after
        assert reopened_edited.observed.provenance.manual_history_id == edited.history.id
        graph = SQLiteProfileGraphRepository(reopened)
        assert graph.get_candidate(second_candidate.id) == second_candidate
        assert graph.list_review_decisions(second_candidate.id) == (
            second_acceptance.review.decision,
        )
    finally:
        reopened.close()


def test_library_rejects_wrong_source_and_unknown_schema() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    try:
        source, observed, decision = populate_accepted_graph(connection)
        repository = SQLiteProfileLibraryRepository(connection)
        library = AcceptedProfileLibraryService(repository)
        with pytest.raises(ValueError, match="accepted profile graph"):
            library.register_accepted(
                observed,
                decision,
                EntityId("wrong-source"),
                "Wrong source",
            )

        metadata = library.register_accepted(observed, decision, source.id, "Valid")
        payload = library_profile_metadata_to_dict(metadata)
        payload["schema_version"] = 99
        with pytest.raises(ValueError, match="Unsupported"):
            library_profile_metadata_from_dict(payload)
    finally:
        connection.close()


def test_offline_vocabulary_context_filters_and_reopen(tmp_path: Path) -> None:
    database_path = tmp_path / "contexts.sqlite3"
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    try:
        source, observed, decision = populate_accepted_graph(connection)
        repository = SQLiteProfileLibraryRepository(connection)
        library = AcceptedProfileLibraryService(repository)
        library.register_accepted(observed, decision, source.id, "Contextual bowl")
        culture_id = EntityId("concept-culture-baikal")
        period_id = EntityId("concept-period-bronze-age")
        concepts = (
            ConceptRef(
                id=culture_id,
                preferred_label="Baikal culture",
                synonyms=("Local Baikal tradition",),
                concept_type="culture",
                vocabulary_source="project-local",
                vocabulary_version="2026-10-03",
                language="en",
                is_local_only=True,
            ),
            ConceptRef(
                id=period_id,
                preferred_label="Bronze Age",
                synonyms=(),
                concept_type="period",
                vocabulary_source="project-local",
                vocabulary_version="2026-10-03",
                language="en",
                is_local_only=True,
            ),
        )
        vocabularies = VocabularyService(repository)
        snapshot = vocabularies.create_snapshot(
            "project-local",
            "2026-10-03",
            concepts,
        )
        assert vocabulary_snapshot_from_dict(vocabulary_snapshot_to_dict(snapshot)) == snapshot
        assert vocabularies.query(VocabularyQuery(snapshot.id, text="tradition")) == (concepts[0],)

        contexts = ProfileContextService(repository)
        hypothesis = contexts.create(
            observed.id,
            culture_concept_ids=(culture_id,),
            chronology=ChronologicalInterval(-1200, -800, period_id),
            place=PlaceRef(
                "Lake Baikal",
                53.5,
                108.0,
                "EPSG:4326",
                spatial_uncertainty_km=20.0,
            ),
            character=ContextRecordCharacter.RESEARCH_HYPOTHESIS,
            source="Research notebook p. 12",
            author_or_method="K. Researcher",
            status=ContextStatus.PROBABLE,
            confidence=0.72,
            uncertainty_note="Typological attribution remains provisional",
            is_default_search_context=True,
        )
        assert (
            archaeological_context_from_dict(archaeological_context_to_dict(hypothesis))
            == hypothesis
        )
        by_culture = library.query(ProfileLibraryQuery(culture_concept_ids=frozenset({culture_id})))
        assert by_culture[0].contexts == (hypothesis,)
        assert by_culture[0].contexts[0].status is ContextStatus.PROBABLE
        assert library.query(
            ProfileLibraryQuery(
                chronological_overlap=ChronologicalInterval(-900, -700),
                geographic_radius=GeographicRadiusFilter(53.6, 108.1, 5.0),
            )
        )
        assert (
            library.query(
                ProfileLibraryQuery(
                    chronological_overlap=ChronologicalInterval(500, 600),
                )
            )
            == ()
        )

        revised = contexts.revise(
            hypothesis.id,
            culture_concept_ids=(culture_id,),
            chronology=hypothesis.chronology,
            place=hypothesis.place,
            character=hypothesis.character,
            source=hypothesis.source,
            author_or_method=hypothesis.author_or_method,
            status=ContextStatus.CONFIRMED,
            confidence=0.9,
            uncertainty_note=None,
            is_default_search_context=True,
        )
        assert revised.revision == 2
        with pytest.raises(ValueError, match="unknown vocabulary concept"):
            contexts.create(
                observed.id,
                culture_concept_ids=(EntityId("unknown-concept"),),
                source="Local assertion",
                author_or_method="Researcher",
            )
    finally:
        connection.close()

    reopened = sqlite3.connect(database_path)
    reopened.row_factory = sqlite3.Row
    try:
        repository = SQLiteProfileLibraryRepository(reopened)
        item = AcceptedProfileLibraryService(repository).get(observed.id)
        assert item is not None
        assert item.contexts[0].status is ContextStatus.CONFIRMED
        assert repository.get_vocabulary_snapshot(snapshot.id) == snapshot
    finally:
        reopened.close()


def test_accept_and_register_workflow_is_retryable_after_library_failure() -> None:
    class FailOnceRepository(SQLiteProfileLibraryRepository):
        def __init__(self, connection: sqlite3.Connection) -> None:
            super().__init__(connection)
            self.fail_once = True

        def append_profile_metadata(self, metadata, expected_predecessor_id) -> None:
            if self.fail_once:
                self.fail_once = False
                raise RuntimeError("library unavailable")
            super().append_profile_metadata(metadata, expected_predecessor_id)

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    try:
        source, observed, _ = populate_accepted_graph(connection)
        graph = SQLiteProfileGraphRepository(connection)
        repository = FailOnceRepository(connection)
        workflow = AcceptedProfileWorkflowService(
            graph,
            AcceptedProfileLibraryService(repository),
        )
        candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
        with pytest.raises(RuntimeError, match="library unavailable"):
            workflow.accept_and_register(candidate, source.id, "Retryable profile")
        assert len(graph.list_review_decisions(candidate.id)) == 1

        result = workflow.accept_and_register(candidate, source.id, "Retryable profile")
        assert result.review.observed == observed
        assert result.metadata_created
        repeated = workflow.accept_and_register(candidate, source.id, "Ignored duplicate name")
        assert not repeated.metadata_created
        assert repeated.metadata == result.metadata
        assert len(graph.list_review_decisions(candidate.id)) == 1
    finally:
        connection.close()


def test_reference_import_and_external_record_recheck_are_non_destructive(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "reference-library.sqlite3"
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    try:
        source, observed, decision = populate_accepted_graph(connection)
        repository = SQLiteProfileLibraryRepository(connection)
        AcceptedProfileLibraryService(repository).register_accepted(
            observed,
            decision,
            source.id,
            "Observed source profile",
        )
        reference_fixture = reference_profile_v2_from_dict(load("reference_profile_v2.json"))
        reference = replace(
            reference_fixture,
            id=EntityId("reference-profile-imported-01"),
            observed_profile_id=observed.id,
            provenance=replace(
                reference_fixture.provenance,
                parent_ids=(observed.id,),
            ),
        )
        imports = ReferenceProfileImportService(repository)
        record = imports.import_profile(
            reference,
            display_name="Published bowl type 12",
            source_kind=ReferenceProfileSourceKind.PUBLICATION,
            source_namespace="doi:10.0000/example",
            source_record_id="plate-4-profile-12",
            source_citation="Example 2026, plate 4:12",
            source_uri="https://doi.org/10.0000/example",
            origin_fingerprint="a" * 64,
            licence_statement="CC BY 4.0",
            importer_id="manual.reference-import",
            importer_version="1.0",
            tags=("Bowl", "Publication"),
        )
        assert (
            reference_profile_record_from_dict(reference_profile_record_to_dict(record)) == record
        )
        assert record.reference.observed_profile_id == observed.id
        assert repository.get_profile_metadata(record.id) is None
        assert imports.list() == (record,)

        duplicate = replace(
            reference,
            id=EntityId("reference-profile-imported-02"),
            provenance=replace(reference.provenance, parent_ids=(observed.id,)),
        )
        with pytest.raises(ValueError, match="fingerprint already exists"):
            imports.import_profile(
                duplicate,
                display_name="Duplicate",
                source_kind=ReferenceProfileSourceKind.PUBLICATION,
                source_namespace="another-corpus",
                source_record_id="different-record",
                source_citation="Duplicate source",
                origin_fingerprint="a" * 64,
                licence_statement="CC BY 4.0",
                importer_id="manual.reference-import",
                importer_version="1.0",
            )

        subjects = LibrarySubjectService(repository)
        subject = subjects.create(
            "Vessel represented by plate 4:12",
            subject_kind="published-object",
            note="Thin identity shell; catalogue data remain external",
        )
        assignment = subjects.set_profile_subject(
            record.id,
            LibraryOwnerKind.REFERENCE_PROFILE,
            subject.subject_id,
        )
        assert assignment is not None
        assert subject_ref_revision_from_dict(subject_ref_revision_to_dict(subject)) == subject
        assert (
            profile_subject_assignment_from_dict(profile_subject_assignment_to_dict(assignment))
            == assignment
        )
        revised_subject = subjects.revise(
            subject.subject_id,
            display_name="Vessel, plate 4:12",
            subject_kind="published-object",
            note=subject.note,
        )
        assert revised_subject.revision == 2

        context = ProfileContextService(repository).create(
            record.id,
            chronology=ChronologicalInterval(-1200, -800),
            place=PlaceRef("Lake Baikal", 53.5, 108.0, "EPSG:4326", 10.0),
            source="Example 2026, plate 4:12",
            author_or_method="Published attribution import review",
            status=ContextStatus.PROBABLE,
            confidence=0.7,
            uncertainty_note="Broad published attribution",
            is_default_search_context=True,
        )
        descriptor = ProfileDescriptorService(repository).register(
            record.id,
            LibraryOwnerKind.REFERENCE_PROFILE,
            descriptor_name="radial-height-summary",
            descriptor_version="1.0",
            values=(
                DescriptorValue("height", 0.12),
                DescriptorValue("maximum_radius", 0.08),
            ),
            provenance=replace(
                reference.provenance,
                method_id="descriptor.radial-height-summary",
                implementation_id="test-backend",
                implementation_version="1.0",
                parent_ids=(record.id,),
            ),
        )
        assert (
            profile_feature_descriptor_from_dict(profile_feature_descriptor_to_dict(descriptor))
            == descriptor
        )

        corpus = ReferenceCorpusService(repository)
        matching = corpus.query(
            ReferenceCorpusQuery(
                subject_ids=frozenset({subject.subject_id}),
                chronological_overlap=ChronologicalInterval(-1000, -900),
                geographic_radius=GeographicRadiusFilter(53.6, 108.1, 5.0),
                descriptor_name="radial-height-summary",
                descriptor_version="1.0",
                context_mode=ContextConstraintMode.STRICT,
            )
        )
        assert len(matching) == 1
        assert matching[0].record == record
        assert matching[0].geometry == observed.profile
        assert matching[0].descriptor == descriptor
        assert matching[0].contexts == (context,)
        assert matching[0].subject == revised_subject
        assert matching[0].context_compatibility.satisfies_all
        soft_mismatch = corpus.query(
            ReferenceCorpusQuery(
                chronological_overlap=ChronologicalInterval(500, 600),
                context_mode=ContextConstraintMode.SOFT,
            )
        )
        assert len(soft_mismatch) == 1
        assert soft_mismatch[0].context_compatibility.chronology is False
        assert (
            corpus.query(
                ReferenceCorpusQuery(
                    chronological_overlap=ChronologicalInterval(500, 600),
                    context_mode=ContextConstraintMode.STRICT,
                )
            )
            == ()
        )

        second_reference = replace(
            reference,
            id=EntityId("reference-profile-imported-03"),
            provenance=replace(reference.provenance, parent_ids=(observed.id,)),
        )
        second_record = imports.import_profile(
            second_reference,
            display_name="Distant descriptor analogue",
            source_kind=ReferenceProfileSourceKind.REFERENCE_CORPUS,
            source_namespace="example-secondary-corpus",
            source_record_id="profile-99",
            source_citation="Secondary corpus, profile 99",
            origin_fingerprint="b" * 64,
            licence_statement="CC BY 4.0",
            importer_id="manual.reference-import",
            importer_version="1.0",
        )
        second_descriptor = ProfileDescriptorService(repository).register(
            second_record.id,
            LibraryOwnerKind.REFERENCE_PROFILE,
            descriptor_name="radial-height-summary",
            descriptor_version="1.0",
            values=(
                DescriptorValue("height", 0.5),
                DescriptorValue("maximum_radius", 0.4),
            ),
            provenance=replace(
                second_reference.provenance,
                method_id="descriptor.radial-height-summary",
                implementation_id="test-backend",
                implementation_version="1.0",
                parent_ids=(second_record.id,),
            ),
        )

        target_descriptor = ProfileDescriptorService(repository).register(
            observed.id,
            LibraryOwnerKind.ACCEPTED_PROFILE,
            descriptor_name="radial-height-summary",
            descriptor_version="1.0",
            values=(
                DescriptorValue("height", 0.125),
                DescriptorValue("maximum_radius", 0.075),
            ),
            provenance=replace(
                observed.provenance,
                method_id="descriptor.radial-height-summary",
                implementation_id="test-backend",
                implementation_version="1.0",
                parent_ids=(observed.id,),
            ),
        )
        retrieval_repository = SQLiteProfileRetrievalRepository(connection)
        retrieval = ProfileRetrievalService(retrieval_repository, corpus)
        request = retrieval.create_request(
            observed.id,
            target_descriptor.id,
            descriptor_name="radial-height-summary",
            descriptor_version="1.0",
            idempotency_key="retrieval-observed-01",
            actor_id="researcher-01",
            chronological_interval=ChronologicalInterval(-1000, -900),
            geographic_radius=GeographicRadiusFilter(53.6, 108.1, 5.0),
            context_mode=ContextConstraintMode.SOFT,
        )
        assert (
            profile_retrieval_request_from_dict(profile_retrieval_request_to_dict(request))
            == request
        )
        assert (
            next(
                parameter.value
                for parameter in request.parameters
                if parameter.name == "eligibility_mode"
            )
            == ProfileEligibilityMode.ACCEPTED_ONLY.value
        )
        result = retrieval.run(request.id)
        assert result.attempt.status is RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES
        assert len(result.candidates) == 2
        candidate = result.candidates[0]
        assert candidate.rank == 1
        assert candidate.reference_profile_id == record.id
        assert tuple(component.name for component in candidate.components) == (
            "chronology",
            "culture",
            "geography",
            "geometry",
        )
        assert next(
            component.score for component in candidate.components if component.name == "geometry"
        ) == pytest.approx(1.0 / 1.005)
        assert result.candidates[1].reference_profile_id == second_record.id
        assert result.candidates[1].reference_descriptor_id == second_descriptor.id
        assert candidate.overall_score > result.candidates[1].overall_score
        assert (
            profile_retrieval_attempt_from_dict(profile_retrieval_attempt_to_dict(result.attempt))
            == result.attempt
        )
        assert (
            profile_retrieval_candidate_from_dict(profile_retrieval_candidate_to_dict(candidate))
            == candidate
        )
        repeated = retrieval.run(request.id)
        assert repeated == result
        repeated_request = retrieval.create_request(
            observed.id,
            target_descriptor.id,
            descriptor_name="radial-height-summary",
            descriptor_version="1.0",
            idempotency_key="retrieval-observed-01",
            actor_id="researcher-01",
            chronological_interval=ChronologicalInterval(-1000, -900),
            geographic_radius=GeographicRadiusFilter(53.6, 108.1, 5.0),
            context_mode=ContextConstraintMode.SOFT,
        )
        assert repeated_request == request
        with pytest.raises(ValueError, match="different inputs"):
            retrieval.create_request(
                observed.id,
                target_descriptor.id,
                descriptor_name="radial-height-summary",
                descriptor_version="1.0",
                idempotency_key="retrieval-observed-01",
                actor_id="researcher-01",
                required_tags=("different",),
            )

        empty_request = retrieval.create_request(
            observed.id,
            target_descriptor.id,
            descriptor_name="radial-height-summary",
            descriptor_version="1.0",
            idempotency_key="retrieval-empty-01",
            actor_id="researcher-01",
            source_namespaces=("missing-corpus",),
        )
        empty_result = retrieval.run(empty_request.id)
        assert empty_result.attempt.status is RetrievalAttemptStatus.COMPLETED_NO_CANDIDATES
        assert empty_result.candidates == ()

        cancelled_request = retrieval.create_request(
            observed.id,
            target_descriptor.id,
            descriptor_name="radial-height-summary",
            descriptor_version="1.0",
            idempotency_key="retrieval-cancelled-01",
            actor_id="researcher-01",
        )
        cancelled = retrieval.cancel(cancelled_request.id)
        assert cancelled.attempt.status is RetrievalAttemptStatus.CANCELLED

        class FailingScorer(MeanAbsoluteDescriptorScorer):
            def score(self, target, reference) -> float:
                raise RuntimeError("descriptor backend unavailable")

        failed_request = retrieval.create_request(
            observed.id,
            target_descriptor.id,
            descriptor_name="radial-height-summary",
            descriptor_version="1.0",
            idempotency_key="retrieval-failed-01",
            actor_id="researcher-01",
        )
        failed = ProfileRetrievalService(
            retrieval_repository,
            corpus,
            scorer=FailingScorer(),
        ).run(failed_request.id)
        assert failed.attempt.status is RetrievalAttemptStatus.FAILED
        assert failed.attempt.error_code == "RuntimeError"
        assert failed.attempt.diagnostics == "descriptor backend unavailable"
        assert failed.candidates == ()

        residual_metrics = SurfaceFitMetrics(
            channel=ResidualChannel.PROFILE_CURVE,
            target_interval=ProfileInterval(0.1, 0.9),
            reference_interval=ProfileInterval(0.2, 0.8),
            samples=(
                ResidualSample(0.1, 0.2, 0.02),
                ResidualSample(0.9, 0.8, -0.01),
            ),
            summary=ResidualSummary(2, 0.8, 0.015, 0.016, 0.02),
        )

        class DeterministicFitBackend:
            backend_id = "test-exact-fit"
            backend_version = "1.0"

            def fit(self, request, target, reference):
                assert target == observed.profile
                assert reference == observed.profile
                return (
                    FitAlternativeDraft(
                        transform=RigidTransform2D(0.0, 0.1, 0.01),
                        metrics=(residual_metrics,),
                        combined_score=0.96,
                        uncertainty=Uncertainty(0.8, 0.02, "Overlapping solutions"),
                        within_uncertainty_of_best=True,
                        height_direction=ProfileHeightDirection.SAME_AS_REFERENCE,
                        reference_height_offset=0.2,
                        score_components=(
                            FitScoreComponent(
                                "geometry",
                                0.96,
                                1.0,
                                "Exact curve residual score",
                            ),
                        ),
                    ),
                    FitAlternativeDraft(
                        transform=RigidTransform2D(0.0, 0.2, 0.02),
                        metrics=(residual_metrics,),
                        combined_score=0.95,
                        uncertainty=Uncertainty(0.78, 0.02, "Overlapping solutions"),
                        within_uncertainty_of_best=True,
                        warnings=("near-equal interval",),
                        height_direction=ProfileHeightDirection.OPPOSITE_REFERENCE,
                        reference_height_offset=0.3,
                        score_components=(
                            FitScoreComponent(
                                "geometry",
                                0.95,
                                1.0,
                                "Exact curve residual score",
                            ),
                        ),
                    ),
                )

        fit_repository = SQLiteProfileFitRepository(connection)
        fitting = ProfileFittingService(fit_repository, DeterministicFitBackend())
        fit_request = fitting.create_request(
            candidate.id,
            idempotency_key="fit-observed-01",
            actor_id="researcher-01",
            target_interval=ProfileInterval(0.1, 0.9),
            reference_interval=ProfileInterval(0.2, 0.8),
        )
        assert (
            profile_fit_request_from_dict(profile_fit_request_to_dict(fit_request)) == fit_request
        )
        fit_result = fitting.run(fit_request.id)
        assert fit_result.attempt.status is FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES
        assert tuple(item.rank for item in fit_result.alternatives) == (1, 2)
        assert all(item.within_uncertainty_of_best for item in fit_result.alternatives)
        assert fit_result.alternatives[0].transform.scale == 1.0
        assert (
            fit_result.alternatives[0].height_direction is ProfileHeightDirection.SAME_AS_REFERENCE
        )
        assert fit_result.alternatives[1].height_direction is (
            ProfileHeightDirection.OPPOSITE_REFERENCE
        )
        assert (
            profile_fit_attempt_from_dict(profile_fit_attempt_to_dict(fit_result.attempt))
            == fit_result.attempt
        )
        assert (
            profile_fit_alternative_from_dict(
                profile_fit_alternative_to_dict(fit_result.alternatives[0])
            )
            == fit_result.alternatives[0]
        )
        legacy_fit_payload = profile_fit_alternative_to_dict(fit_result.alternatives[0])
        legacy_fit_payload["schema_version"] = 1
        legacy_fit_payload.pop("height_direction")
        legacy_fit_payload.pop("reference_height_offset")
        legacy_fit_payload.pop("score_components")
        legacy_fit = profile_fit_alternative_from_dict(legacy_fit_payload)
        assert legacy_fit.schema_version == 1
        assert legacy_fit.height_direction is ProfileHeightDirection.UNDETERMINED
        assert legacy_fit.score_components == ()
        assert fitting.run(fit_request.id) == fit_result
        assert (
            fitting.create_request(
                candidate.id,
                idempotency_key="fit-observed-01",
                actor_id="researcher-01",
                target_interval=ProfileInterval(0.1, 0.9),
                reference_interval=ProfileInterval(0.2, 0.8),
            )
            == fit_request
        )

        class EmptyFitBackend(DeterministicFitBackend):
            def fit(self, request, target, reference):
                return ()

        empty_fitting = ProfileFittingService(fit_repository, EmptyFitBackend())
        no_fit_request = empty_fitting.create_request(
            candidate.id,
            idempotency_key="fit-empty-01",
            actor_id="researcher-01",
        )
        no_fit = empty_fitting.run(no_fit_request.id)
        assert no_fit.attempt.status is FitAttemptStatus.COMPLETED_NO_FIT
        assert no_fit.alternatives == ()

        def material_metrics(channel: ResidualChannel) -> SurfaceFitMetrics:
            return replace(residual_metrics, channel=channel)

        class MaterialFitBackend(DeterministicFitBackend):
            def fit(self, request, target, reference):
                return (
                    FitAlternativeDraft(
                        transform=RigidTransform2D(0.0, 0.4, 0.0),
                        metrics=tuple(
                            material_metrics(channel)
                            for channel in (
                                ResidualChannel.INNER,
                                ResidualChannel.OUTER,
                                ResidualChannel.THICKNESS,
                            )
                        ),
                        combined_score=0.9,
                        uncertainty=Uncertainty(0.7, 0.04, "Thickness transition"),
                        within_uncertainty_of_best=True,
                        height_direction=ProfileHeightDirection.SAME_AS_REFERENCE,
                        reference_height_offset=0.4,
                        score_components=(
                            FitScoreComponent("geometry", 0.94, 1.0, "Outer and inner fit"),
                            FitScoreComponent(
                                "thickness_continuity",
                                0.4,
                                0.35,
                                "Soft local thickness compatibility",
                            ),
                            FitScoreComponent(
                                "thickness_gradient",
                                0.8,
                                0.2,
                                "Soft local thickness-gradient agreement",
                            ),
                        ),
                    ),
                )

        material_fitting = ProfileFittingService(fit_repository, MaterialFitBackend())
        material_request = material_fitting.create_request(
            candidate.id,
            idempotency_key="fit-material-01",
            actor_id="researcher-01",
            surface_policy=ProfileSurfacePolicy.MATERIAL_SECTION,
        )
        material_result = material_fitting.run(material_request.id)
        assert material_result.attempt.status is (FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES)
        assert {item.name for item in material_result.alternatives[0].score_components} == {
            "geometry",
            "thickness_continuity",
            "thickness_gradient",
        }
        assert (
            next(
                item.score
                for item in material_result.alternatives[0].score_components
                if item.name == "thickness_continuity"
            )
            == 0.4
        )

        cancelled_fit_request = fitting.create_request(
            candidate.id,
            idempotency_key="fit-cancelled-01",
            actor_id="researcher-01",
        )
        cancelled_fit = fitting.cancel(cancelled_fit_request.id)
        assert cancelled_fit.attempt.status is FitAttemptStatus.CANCELLED

        class RecoveringFitBackend(DeterministicFitBackend):
            fail = True

            def fit(self, request, target, reference):
                if self.fail:
                    raise RuntimeError("exact fitting unavailable")
                return super().fit(request, target, reference)

        recovering_backend = RecoveringFitBackend()
        recovering_fitting = ProfileFittingService(fit_repository, recovering_backend)
        failed_fit_request = recovering_fitting.create_request(
            candidate.id,
            idempotency_key="fit-failed-01",
            actor_id="researcher-01",
        )
        failed_fit = recovering_fitting.run(failed_fit_request.id)
        assert failed_fit.attempt.status is FitAttemptStatus.FAILED
        assert failed_fit.attempt.error_code == "RuntimeError"
        assert failed_fit.attempt.diagnostics == "exact fitting unavailable"
        recovering_backend.fail = False
        retried_fit = recovering_fitting.retry(failed_fit_request.id)
        assert retried_fit.attempt.id != failed_fit.attempt.id
        assert retried_fit.attempt.status is FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES

        match_review = ProfileMatchReviewService(fit_repository)
        comparison = match_review.compare(fit_result.alternatives[0].id)
        assert comparison.target == observed.profile
        assert comparison.reference == observed.profile
        assert comparison.review is None
        assert comparison.hypotheses == ()
        assert comparison.normalized_target == comparison.normalized_reference
        assert min(point.x for point in comparison.normalized_target.points) == 0.0
        rejected_review = match_review.record_review(
            fit_result.alternatives[0].id,
            PairReviewStatus.REJECTED,
            actor_id="researcher-01",
            researcher_confidence=0.3,
            decision_note="Inspect another interval first",
        )
        assert (
            profile_pair_review_from_dict(profile_pair_review_to_dict(rejected_review))
            == rejected_review
        )
        with pytest.raises(ValueError, match="not accepted"):
            match_review.create_hypothesis(
                rejected_review.revision_id,
                idempotency_key="match-hypothesis-01",
                actor_id="researcher-01",
            )
        accepted_review = match_review.record_review(
            fit_result.alternatives[0].id,
            PairReviewStatus.ACCEPTED_FOR_HYPOTHESIS,
            actor_id="researcher-01",
            researcher_confidence=0.72,
            decision_note="Accept as a plausible analogue",
        )
        assert accepted_review.id == rejected_review.id
        assert accepted_review.revision == 2
        with pytest.raises(ValueError, match="current pair review"):
            match_review.create_hypothesis(
                rejected_review.revision_id,
                idempotency_key="match-hypothesis-stale",
                actor_id="researcher-01",
            )
        hypothesis = match_review.create_hypothesis(
            accepted_review.revision_id,
            idempotency_key="match-hypothesis-01",
            actor_id="researcher-01",
        )
        assert hypothesis.algorithmic_score == 0.96
        assert hypothesis.researcher_confidence == 0.72
        assert hypothesis.height_direction is ProfileHeightDirection.SAME_AS_REFERENCE
        assert hypothesis.search_context_id == request.search_context.id
        assert (
            profile_match_hypothesis_from_dict(profile_match_hypothesis_to_dict(hypothesis))
            == hypothesis
        )
        assert (
            match_review.create_hypothesis(
                accepted_review.revision_id,
                idempotency_key="match-hypothesis-01",
                actor_id="researcher-01",
            )
            == hypothesis
        )
        deferred_review = match_review.record_review(
            fit_result.alternatives[0].id,
            PairReviewStatus.DEFERRED,
            actor_id="researcher-01",
            decision_note="Keep the immutable hypothesis but revisit the pair",
        )
        assert deferred_review.revision == 3
        assert fit_repository.get_match_hypothesis(hypothesis.id) == hypothesis

        second_review = match_review.record_review(
            fit_result.alternatives[1].id,
            PairReviewStatus.ACCEPTED_FOR_HYPOTHESIS,
            actor_id="researcher-01",
            researcher_confidence=0.65,
            decision_note="Keep the second ambiguous direction too",
        )

        class FailOnceHypothesisRepository(SQLiteProfileFitRepository):
            fail_next_save = True

            def save_match_hypothesis(self, value) -> None:
                if self.fail_next_save:
                    self.fail_next_save = False
                    raise OSError("simulated hypothesis storage failure")
                super().save_match_hypothesis(value)

        retry_repository = FailOnceHypothesisRepository(connection)
        retry_review = ProfileMatchReviewService(retry_repository)
        with pytest.raises(OSError, match="storage failure"):
            retry_review.create_hypothesis(
                second_review.revision_id,
                idempotency_key="match-hypothesis-02",
                actor_id="researcher-01",
            )
        assert retry_repository.get_pair_review(second_review.id) == second_review
        second_hypothesis = retry_review.create_hypothesis(
            second_review.revision_id,
            idempotency_key="match-hypothesis-02",
            actor_id="researcher-01",
        )
        assert second_hypothesis.id != hypothesis.id
        assert second_hypothesis.height_direction is (ProfileHeightDirection.OPPOSITE_REFERENCE)
        assert retry_repository.get_pair_review(rejected_review.id) == deferred_review

        combined_repository = SQLiteCombinedProfileMatchingRepository(connection)
        combined = CombinedProfileMatchingService(combined_repository)
        lower_id = EntityId("combined-input-lower-01")
        rim_id = EntityId("combined-input-rim-01")
        lower_input = CombinedProfileInput(
            profile_id=lower_id,
            profile_revision_id=lower_id,
            evidence_id=EntityId("combined-evidence-lower-01"),
            evidence_kind=observed.evidence.kind,
            coordinate_frame_id=observed.profile.coordinate_frame_id,
            axis_revision_id=EntityId("combined-axis-lower-01"),
            calibration_revision_id=EntityId("combined-calibration-lower-01"),
            unit=LengthUnit.MILLIMETRE,
            material_section_policy=MaterialSectionPolicy.CLOSED_FRAGMENT_LOOP,
            provenance=replace(observed.provenance, parent_ids=(lower_id,)),
        )
        rim_input = CombinedProfileInput(
            profile_id=rim_id,
            profile_revision_id=rim_id,
            evidence_id=EntityId("combined-evidence-rim-01"),
            evidence_kind=observed.evidence.kind,
            coordinate_frame_id=observed.profile.coordinate_frame_id,
            axis_revision_id=EntityId("combined-axis-rim-01"),
            calibration_revision_id=EntityId("combined-calibration-rim-01"),
            unit=LengthUnit.MILLIMETRE,
            material_section_policy=MaterialSectionPolicy.RIM_SECTION_OPEN_MOUTH,
            provenance=replace(observed.provenance, parent_ids=(rim_id,)),
            axis_to_rim_cap=False,
        )
        combined_group = combined.create_group(
            (rim_input, lower_input),
            relationship_basis=(
                "Researcher proposes that both partial profiles represent one vessel"
            ),
            idempotency_key="combined-group-01",
            actor_id="researcher-01",
        )
        assert (
            combined_profile_group_from_dict(combined_profile_group_to_dict(combined_group))
            == combined_group
        )
        assert (
            combined.create_group(
                (lower_input, rim_input),
                relationship_basis=(
                    "Researcher proposes that both partial profiles represent one vessel"
                ),
                idempotency_key="combined-group-01",
                actor_id="researcher-01",
            )
            == combined_group
        )

        def placed(
            revision_id: EntityId,
            role: PlacementRole,
            order: int,
            height: float,
        ) -> PlacedProfileInput:
            return PlacedProfileInput(
                profile_revision_id=revision_id,
                transform=RigidTransform2D(0.0, height, 0.0),
                role=role,
                order=order,
                uncertainty=Uncertainty(0.7, 0.05, "Manual placement range"),
                provenance=replace(
                    observed.provenance,
                    method_id="combined-profile.manual-placement",
                    implementation_id="manual",
                    implementation_version="1.0",
                    parent_ids=(revision_id,),
                ),
            )

        lower_placement = placed(lower_id, PlacementRole.BASAL, 1, 0.0)
        rim_placement = placed(rim_id, PlacementRole.RIM, 2, 12.0)
        gap = UnobservedProfileGap(
            id=EntityId("combined-gap-01"),
            lower_profile_revision_id=lower_id,
            upper_profile_revision_id=rim_id,
            start_height=4.0,
            end_height=11.0,
        )
        placement = combined.create_placement(
            combined_group.id,
            observed.profile.coordinate_frame_id,
            (lower_placement, rim_placement),
            (gap,),
            backend_id="manual-placement",
            backend_version="1.0",
        )
        assert placement.validation_state is PlacementValidationState.VALID
        assert placement.gaps[0].excluded_from_fit
        assert (
            profile_placement_alternative_from_dict(
                profile_placement_alternative_to_dict(placement)
            )
            == placement
        )
        alternative_placement = combined.create_placement(
            combined_group.id,
            observed.profile.coordinate_frame_id,
            (
                placed(lower_id, PlacementRole.BASAL, 1, 0.0),
                placed(rim_id, PlacementRole.RIM, 2, 13.0),
            ),
            (replace(gap, id=EntityId("combined-gap-02"), end_height=12.0),),
            backend_id="manual-placement",
            backend_version="1.0",
        )
        assert alternative_placement.id != placement.id
        assert len(combined_repository.list_placement_alternatives(combined_group.id)) == 2

        def combined_part(
            revision_id: EntityId,
            transform: RigidTransform2D,
            score: float,
            warning: str | None = None,
        ) -> CombinedPartFit:
            return CombinedPartFit(
                profile_revision_id=revision_id,
                transform=transform,
                reference_interval=ProfileInterval(0.2, 0.5),
                metrics=tuple(
                    replace(residual_metrics, channel=channel)
                    for channel in (ResidualChannel.INNER, ResidualChannel.OUTER)
                ),
                geometry_score=score,
                uncertainty=Uncertainty(0.68, 0.04, "Per-part fit uncertainty"),
                warnings=() if warning is None else (warning,),
            )

        lower_fit = combined_part(
            lower_id,
            lower_placement.transform,
            0.91,
        )
        rim_fit = combined_part(
            rim_id,
            rim_placement.transform,
            0.45,
            "Rim part has weak outer-surface agreement",
        )
        combined_fit = combined.record_fit(
            placement.id,
            record.id,
            (rim_fit, lower_fit),
            combined_geometry_score=0.78,
            warnings=("Combined score does not hide the weak rim part",),
            backend_id="test-combined-fit",
            backend_version="1.0",
        )
        assert combined_fit.part_fits[0].profile_revision_id == lower_id
        assert combined_fit.part_fits[1].warnings
        assert (
            combined_profile_fit_from_dict(combined_profile_fit_to_dict(combined_fit))
            == combined_fit
        )

        alternative_lower_fit = combined_part(
            lower_id,
            alternative_placement.placements[0].transform,
            0.88,
        )
        alternative_rim_fit = combined_part(
            rim_id,
            alternative_placement.placements[1].transform,
            0.82,
        )
        alternative_combined_fit = combined.record_fit(
            alternative_placement.id,
            record.id,
            (alternative_rim_fit, alternative_lower_fit),
            combined_geometry_score=0.85,
            backend_id="test-combined-fit",
            backend_version="1.0",
        )
        assert alternative_combined_fit.id != combined_fit.id
        assert combined_repository.get_combined_fit(combined_fit.id) == combined_fit

        rejected_combined_review = combined.record_review(
            combined_fit.id,
            CombinedReviewStatus.REJECTED,
            actor_id="researcher-01",
            researcher_confidence=0.25,
            decision_note="Weak rim surface needs another placement",
        )
        assert (
            combined_profile_pair_review_from_dict(
                combined_profile_pair_review_to_dict(rejected_combined_review)
            )
            == rejected_combined_review
        )
        with pytest.raises(ValueError, match="not accepted"):
            combined.create_hypothesis(
                rejected_combined_review.revision_id,
                search_context_id=request.search_context.id,
                idempotency_key="combined-hypothesis-rejected",
                actor_id="researcher-01",
            )
        accepted_combined_review = combined.record_review(
            combined_fit.id,
            CombinedReviewStatus.ACCEPTED_FOR_HYPOTHESIS,
            actor_id="researcher-01",
            researcher_confidence=0.62,
            decision_note="Accept while retaining the weak-part warning",
        )
        combined_hypothesis = combined.create_hypothesis(
            accepted_combined_review.revision_id,
            search_context_id=request.search_context.id,
            archaeological_context_revision_ids=(context.revision_id,),
            context_components=(
                CombinedContextComponent(
                    "culture",
                    1.0,
                    "Context remains separate from geometry score",
                ),
            ),
            idempotency_key="combined-hypothesis-01",
            actor_id="researcher-01",
        )
        assert combined_hypothesis.combined_geometry_score == 0.78
        assert combined_hypothesis.context_components[0].score == 1.0
        assert combined_hypothesis.researcher_confidence == 0.62
        assert (
            combined_profile_hypothesis_from_dict(
                combined_profile_hypothesis_to_dict(combined_hypothesis)
            )
            == combined_hypothesis
        )
        assert (
            combined.create_hypothesis(
                accepted_combined_review.revision_id,
                search_context_id=request.search_context.id,
                archaeological_context_revision_ids=(context.revision_id,),
                context_components=(
                    CombinedContextComponent(
                        "culture",
                        1.0,
                        "Context remains separate from geometry score",
                    ),
                ),
                idempotency_key="combined-hypothesis-01",
                actor_id="researcher-01",
            )
            == combined_hypothesis
        )

        second_combined_review = combined.record_review(
            alternative_combined_fit.id,
            CombinedReviewStatus.ACCEPTED_FOR_HYPOTHESIS,
            actor_id="researcher-01",
            researcher_confidence=0.7,
            decision_note="Alternative placement remains independently plausible",
        )

        class FailOnceCombinedHypothesisRepository(SQLiteCombinedProfileMatchingRepository):
            fail_next_save = True

            def save_combined_hypothesis(self, value) -> None:
                if self.fail_next_save:
                    self.fail_next_save = False
                    raise OSError("simulated combined hypothesis storage failure")
                super().save_combined_hypothesis(value)

        retry_combined_repository = FailOnceCombinedHypothesisRepository(connection)
        retry_combined = CombinedProfileMatchingService(retry_combined_repository)
        with pytest.raises(OSError, match="storage failure"):
            retry_combined.create_hypothesis(
                second_combined_review.revision_id,
                search_context_id=request.search_context.id,
                idempotency_key="combined-hypothesis-02",
                actor_id="researcher-01",
            )
        assert (
            retry_combined_repository.get_combined_pair_review(second_combined_review.id)
            == second_combined_review
        )
        second_combined_hypothesis = retry_combined.create_hypothesis(
            second_combined_review.revision_id,
            search_context_id=request.search_context.id,
            idempotency_key="combined-hypothesis-02",
            actor_id="researcher-01",
        )
        assert second_combined_hypothesis.id != combined_hypothesis.id
        assert (
            retry_combined_repository.get_combined_hypothesis(combined_hypothesis.id)
            == combined_hypothesis
        )

        workflow = CombinedProfileWorkflowService(combined_repository)
        constraint_snapshot = workflow.create_constraint_snapshot(
            axis_policy=PlacementAxisPolicy.REQUIRED,
            axis_tolerance=0.2,
            role_order_required=True,
            minimum_gap=0.5,
            material_loop_overlap_tolerance=0.1,
        )
        edit_session = workflow.start_edit(placement.id, constraint_snapshot.id)
        gesture_session = workflow.begin_gesture(edit_session, rim_id)
        cancelled_gesture = workflow.cancel_gesture(gesture_session)
        assert cancelled_gesture.commands == ()
        pointer_transform = RigidTransform2D(0.0, 12.4, 0.01)
        edit_session = workflow.apply_edit(
            edit_session,
            rim_id,
            pointer_transform,
            PlacementEditInputMode.POINTER,
        )
        assert len(edit_session.commands) == 1
        edit_session = workflow.apply_edit(
            edit_session,
            rim_id,
            RigidTransform2D(0.0, 12.5, 0.01),
            PlacementEditInputMode.KEYBOARD,
        )
        edit_session = workflow.apply_edit(
            edit_session,
            rim_id,
            RigidTransform2D(0.0, 12.6, 0.02),
            PlacementEditInputMode.NUMERIC,
        )
        undone_session = workflow.undo(edit_session)
        assert len(undone_session.commands) == 2
        edit_session = workflow.redo(undone_session)
        assert len(edit_session.commands) == 3
        preview = workflow.preview_nearest_valid(
            edit_session,
            rim_id,
            RigidTransform2D(0.0, 12.8, 0.02),
        )
        assert combined_repository.list_placement_alternatives(combined_group.id) == (
            placement,
            alternative_placement,
        )
        edit_session = workflow.apply_preview(edit_session, preview)
        committed_session, committed_placement = workflow.commit_edit(edit_session)
        assert committed_session.committed_placement_alternative_id == (committed_placement.id)
        assert committed_placement.constraint_snapshot_id == constraint_snapshot.id
        assert combined_repository.get_placement_alternative(placement.id) == placement

        fit_snapshot = workflow.create_fit_request(
            committed_placement.id,
            record.id,
            backend_id="test-combined-refit",
            backend_version="1.0",
            idempotency_key="combined-refit-request-01",
            actor_id="researcher-01",
            parameters=(Parameter("sampling_step", 0.5),),
        )
        assert fit_snapshot.gaps_excluded
        assert fit_snapshot.surface_policy == "outer_inner_separate"
        assert (
            combined_fit_request_from_dict(combined_fit_request_to_dict(fit_snapshot))
            == fit_snapshot
        )

        cancelled_attempt = workflow.start_attempt(fit_snapshot.id)
        cancelled_attempt = workflow.report_progress(
            cancelled_attempt.id,
            CombinedFitStage.VALIDATING,
            0.1,
            "Validating frozen input snapshot",
        )
        cancelled_attempt = workflow.cancel_attempt(cancelled_attempt.id)
        assert cancelled_attempt.status is CombinedFitAttemptStatus.CANCELLED
        assert cancelled_attempt.result_id is None

        failed_attempt = workflow.start_attempt(fit_snapshot.id)
        assert failed_attempt.id != cancelled_attempt.id
        failed_attempt = workflow.report_progress(
            failed_attempt.id,
            CombinedFitStage.ALIGNING,
            0.25,
            "Aligning placed inputs",
        )
        failed_attempt = workflow.fail_attempt(
            failed_attempt.id,
            "BackendUnavailable",
            "Combined fitting backend stopped before publishing residuals",
        )
        assert failed_attempt.status is CombinedFitAttemptStatus.FAILED
        assert failed_attempt.result_id is None

        completed_attempt = workflow.start_attempt(fit_snapshot.id)
        completed_attempt = workflow.report_progress(
            completed_attempt.id,
            CombinedFitStage.SAMPLING_SURFACES,
            0.55,
            "Sampling outer and inner surfaces",
        )
        committed_transforms = {
            item.profile_revision_id: item.transform for item in committed_placement.placements
        }
        refit_result = combined.record_fit(
            committed_placement.id,
            record.id,
            (
                combined_part(lower_id, committed_transforms[lower_id], 0.89),
                combined_part(rim_id, committed_transforms[rim_id], 0.84),
            ),
            combined_geometry_score=0.86,
            backend_id="test-combined-refit",
            backend_version="1.0",
        )
        completed_attempt = workflow.complete_attempt(
            completed_attempt.id,
            refit_result.id,
        )
        assert completed_attempt.status is CombinedFitAttemptStatus.COMPLETED
        assert completed_attempt.result_id == refit_result.id
        assert combined_repository.get_combined_fit(combined_fit.id) == combined_fit
        assert (
            combined_fit_attempt_from_dict(combined_fit_attempt_to_dict(completed_attempt))
            == completed_attempt
        )
        summary = workflow.operation_summary(completed_attempt.id)
        detail = workflow.operation_detail(completed_attempt.id)
        assert summary.output_id == refit_result.id
        assert summary.backend_id == "test-combined-refit"
        assert detail.frozen_request == fit_snapshot
        assert detail.progress == completed_attempt.progress

        current_freshness = workflow.evaluate_staleness(
            refit_result.id,
            current_placement_alternative_id=committed_placement.id,
            current_reference_revision_id=record.id,
            current_input_revision_ids=(lower_id, rim_id),
        )
        assert current_freshness.status is CombinedFitFreshnessStatus.CURRENT
        stale_freshness = workflow.evaluate_staleness(
            refit_result.id,
            current_placement_alternative_id=placement.id,
            current_reference_revision_id=second_record.id,
            current_input_revision_ids=(lower_id, EntityId("replacement-rim")),
        )
        assert stale_freshness.status is CombinedFitFreshnessStatus.STALE
        assert stale_freshness.historical_result_valid
        assert stale_freshness.reasons == (
            "input_revisions_changed",
            "placement_changed",
            "reference_revision_changed",
        )

        available_reference = workflow.reference_availability(
            record.id,
            external_evidence_available=True,
        )
        assert available_reference.new_fit_allowed
        unavailable_evidence = workflow.reference_availability(
            record.id,
            external_evidence_available=False,
        )
        assert unavailable_evidence.historical_read_allowed
        assert not unavailable_evidence.new_fit_allowed
        with pytest.raises(ValueError, match="verified relink"):
            workflow.create_fit_request(
                committed_placement.id,
                record.id,
                backend_id="test-combined-refit",
                backend_version="1.0",
                idempotency_key="combined-refit-unavailable-evidence",
                actor_id="researcher-01",
                external_evidence_verified=False,
            )

        surface_conflict = combined.record_review(
            refit_result.id,
            CombinedReviewStatus.SURFACE_CONFLICT,
            actor_id="researcher-01",
            decision_note="Outer and inner surfaces support different placements",
        )
        with pytest.raises(ValueError, match="not accepted"):
            combined.create_hypothesis(
                surface_conflict.revision_id,
                search_context_id=request.search_context.id,
                idempotency_key="combined-surface-conflict",
                actor_id="researcher-01",
            )

        comparison_projection = workflow.compare(
            (combined_fit.id, alternative_combined_fit.id, refit_result.id),
            bilateral_mirroring_view=True,
        )
        assert comparison_projection.presentation_mode is (
            ReferenceProfilePresentationMode.RADIAL_HALF_SECTION
        )
        assert comparison_projection.bilateral_mirroring_view
        assert comparison_projection.persisted_winner_id is None

        conflict_group = combined.create_group(
            (
                lower_input,
                replace(rim_input, unit=LengthUnit.CENTIMETRE),
            ),
            relationship_basis="Explicit incompatible-unit validation fixture",
            idempotency_key="combined-group-unit-conflict",
            actor_id="researcher-01",
        )
        conflict_placement = combined.create_placement(
            conflict_group.id,
            observed.profile.coordinate_frame_id,
            (lower_placement, rim_placement),
            (gap,),
            backend_id="manual-placement",
            backend_version="1.0",
        )
        assert conflict_placement.validation_state is PlacementValidationState.UNIT_CONFLICT
        with pytest.raises(ValueError, match="Invalid placement"):
            combined.record_fit(
                conflict_placement.id,
                record.id,
                (lower_fit, rim_fit),
                combined_geometry_score=0.7,
                backend_id="test-combined-fit",
                backend_version="1.0",
            )

        external = ExternalRecordService(repository)
        link = external.link(
            record.id,
            LibraryOwnerKind.REFERENCE_PROFILE,
            role=ExternalRecordLinkRole.PUBLICATION_RECORD,
            system_id="example-corpus",
            system_name="Example Corpus",
            record_id="object-42",
            persistent_uri="https://example.test/objects/42",
            record_type="catalogue-object",
            created_method="manual-link",
        )
        assert external_record_link_from_dict(external_record_link_to_dict(link)) == link
        initial, proposal = external.snapshot(
            link.id,
            (
                AttributedField("culture", "Glazkovo", "en"),
                AttributedField("period", "Early Bronze Age", "en"),
            ),
            display_label="Object 42",
            external_version="1",
            mapping_profile_id="example-corpus-minimal",
            mapping_profile_version="1",
        )
        assert proposal is None
        assertion = external.import_selected_fields(initial.id, ("culture",))
        assert (
            external_record_snapshot_from_dict(external_record_snapshot_to_dict(initial)) == initial
        )
        assert (
            external_attributed_assertion_from_dict(
                external_attributed_assertion_to_dict(assertion)
            )
            == assertion
        )

        changed, proposal = external.snapshot(
            link.id,
            (
                AttributedField("culture", "Glazkovo?", "en"),
                AttributedField("period", "Early Bronze Age", "en"),
            ),
            display_label="Object 42 revised",
            external_version="2",
            mapping_profile_id="example-corpus-minimal",
            mapping_profile_version="1",
        )
        assert proposal is not None
        assert proposal.previous_snapshot_id == initial.id
        assert proposal.proposed_snapshot_id == changed.id
        assert proposal.changed_field_keys == (
            "$display_label",
            "$external_version",
            "culture",
        )
        assert (
            external_record_change_proposal_from_dict(
                external_record_change_proposal_to_dict(proposal)
            )
            == proposal
        )
        decision_result = external.decide_change(
            proposal.id,
            ChangeDecisionOutcome.REJECTED,
            note="Keep the earlier attributed value",
        )
        assert decision_result.outcome is ChangeDecisionOutcome.REJECTED
        assert repository.list_external_attributed_assertions(record.id) == (assertion,)
        assert assertion.snapshot_id == initial.id
        assert repository.list_context_hypotheses(record.id) == (context,)
    finally:
        connection.close()

    reopened = sqlite3.connect(database_path)
    reopened.row_factory = sqlite3.Row
    try:
        repository = SQLiteProfileLibraryRepository(reopened)
        assert repository.get_reference_profile(record.id) == record
        assert repository.get_external_record_link(link.id) == link
        assert len(repository.list_external_record_snapshots(link.id)) == 2
        assert repository.get_external_change_decision(proposal.id) == decision_result
        assert repository.list_external_attributed_assertions(record.id) == (assertion,)
        assert repository.get_subject(subject.subject_id) == revised_subject
        assert repository.get_profile_subject_assignment(record.id) == assignment
        assert repository.get_profile_descriptor(descriptor.id) == descriptor
        reopened_candidates = ReferenceCorpusService(repository).query(
            ReferenceCorpusQuery(
                descriptor_name="radial-height-summary",
                descriptor_version="1.0",
            )
        )
        reopened_primary = next(item for item in reopened_candidates if item.record.id == record.id)
        assert reopened_primary.descriptor == descriptor
        retrieval_repository = SQLiteProfileRetrievalRepository(reopened)
        reopened_request = retrieval_repository.get_retrieval_request(request.id)
        assert reopened_request == request
        reopened_attempt = retrieval_repository.get_retrieval_attempt_for_request(request.id)
        assert reopened_attempt == result.attempt
        assert (
            retrieval_repository.list_retrieval_candidates(result.attempt.id) == result.candidates
        )
        fit_repository = SQLiteProfileFitRepository(reopened)
        assert fit_repository.get_fit_request(fit_request.id) == fit_request
        assert fit_repository.get_fit_attempt_for_request(fit_request.id) == fit_result.attempt
        assert (
            fit_repository.list_fit_alternatives(fit_result.attempt.id) == fit_result.alternatives
        )
        assert fit_repository.get_pair_review(rejected_review.id) == deferred_review
        assert fit_repository.get_match_hypothesis(hypothesis.id) == hypothesis
        assert fit_repository.list_match_hypotheses(fit_result.alternatives[0].id) == (hypothesis,)
        assert fit_repository.list_match_hypotheses(fit_result.alternatives[1].id) == (
            second_hypothesis,
        )
        combined_repository = SQLiteCombinedProfileMatchingRepository(reopened)
        assert combined_repository.get_combined_group(combined_group.id) == combined_group
        assert combined_repository.get_placement_alternative(placement.id) == placement
        assert combined_repository.get_combined_fit(combined_fit.id) == combined_fit
        assert (
            combined_repository.get_combined_pair_review(accepted_combined_review.id)
            == accepted_combined_review
        )
        assert (
            combined_repository.get_combined_hypothesis(combined_hypothesis.id)
            == combined_hypothesis
        )
        assert combined_repository.list_combined_hypotheses() == (
            combined_hypothesis,
            second_combined_hypothesis,
        )
        assert (
            combined_repository.get_placement_constraint(constraint_snapshot.id)
            == constraint_snapshot
        )
        assert (
            combined_repository.get_placement_alternative(committed_placement.id)
            == committed_placement
        )
        assert combined_repository.get_combined_fit_request(fit_snapshot.id) == fit_snapshot
        assert (
            combined_repository.get_combined_fit_attempt(completed_attempt.id) == completed_attempt
        )
        assert combined_repository.get_combined_fit(refit_result.id) == refit_result
        assert combined_repository.get_combined_pair_review(surface_conflict.id) == surface_conflict
    finally:
        reopened.close()
