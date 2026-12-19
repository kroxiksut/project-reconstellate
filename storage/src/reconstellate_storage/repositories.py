"""SQLite implementations of application repository ports."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.analysis_workflow_serialization import (
    analysis_entity_from_dict,
    analysis_entity_to_dict,
)
from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    VocabularySnapshot,
)
from reconstellate_core.archaeology_serialization import (
    archaeological_context_from_dict,
    archaeological_context_to_dict,
    vocabulary_snapshot_from_dict,
    vocabulary_snapshot_to_dict,
)
from reconstellate_core.combined_profile_matching import (
    CombinedProfileFitResult,
    CombinedProfileGroupRequest,
    CombinedProfileMatchHypothesis,
    CombinedProfilePairReview,
    ProfilePlacementAlternative,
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
    CombinedFitAttempt,
    CombinedFitAttemptStatus,
    CombinedFitRequestSnapshot,
    PlacementConstraintSnapshot,
)
from reconstellate_core.combined_profile_workflow_serialization import (
    combined_fit_attempt_from_dict,
    combined_fit_attempt_to_dict,
    combined_fit_request_from_dict,
    combined_fit_request_to_dict,
    placement_constraint_from_dict,
    placement_constraint_to_dict,
)
from reconstellate_core.derived_workflow_serialization import (
    generated_geometry_from_dict,
    generated_geometry_to_dict,
    illustration_scene_from_dict,
    illustration_scene_to_dict,
    reconstruction_hypothesis_from_dict,
    reconstruction_hypothesis_to_dict,
    reconstruction_input_from_dict,
    reconstruction_input_to_dict,
)
from reconstellate_core.digitisation import (
    RasterDigitisationRun,
    RasterProfileCandidate,
    validate_candidate_set,
)
from reconstellate_core.evidence import RasterProfileEvidence
from reconstellate_core.fragment_assembly import FragmentAssembly, FragmentJoin
from reconstellate_core.fragment_placement import (
    CommonReferenceFrame,
    FragmentPlacement,
    PlacementPolicySnapshot,
)
from reconstellate_core.fragment_placement_serialization import (
    common_reference_frame_from_dict,
    common_reference_frame_to_dict,
    fragment_placement_from_dict,
    fragment_placement_to_dict,
    placement_policy_from_dict,
    placement_policy_to_dict,
)
from reconstellate_core.frames import CoordinateFrame2D, CoordinateTransform2D
from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.geometry3d import Transform3D
from reconstellate_core.hypothesis_engine import HypothesisRunStatus, HypothesisSearchRun
from reconstellate_core.hypothesis_engine_serialization import (
    HYPOTHESIS_RUN_SERIALIZATION_VERSION,
    hypothesis_run_from_dict,
    hypothesis_run_to_dict,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import (
    LibraryProfileMetadata,
    ProfileCollectionMembershipRevision,
    ProfileCollectionRevision,
)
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
    external_record_change_decision_from_dict,
    external_record_change_decision_to_dict,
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
    ExternalAttributedAssertion,
    ExternalRecordChangeDecision,
    ExternalRecordChangeProposal,
    ExternalRecordLink,
    ExternalRecordSnapshot,
    LibraryOwnerKind,
    ProfileSubjectAssignmentRevision,
    ReferenceProfileRecord,
    SubjectRefRevision,
)
from reconstellate_core.lifecycle_validation import validate_acceptance, validate_review_chain
from reconstellate_core.material import MaterialBoundaryRevision, ThicknessMeasurement
from reconstellate_core.pages import RasterPageReference
from reconstellate_core.profile_approximation import (
    ProfileApproximationRequest,
    ProfileApproximationResult,
)
from reconstellate_core.profile_descriptor_serialization import (
    profile_feature_descriptor_from_dict,
    profile_feature_descriptor_to_dict,
)
from reconstellate_core.profile_descriptors import ProfileFeatureDescriptor
from reconstellate_core.profile_fitting import (
    FitAttemptStatus,
    ProfileFitAlternative,
    ProfileFitAttempt,
    ProfileFitRequest,
    ProfileSurfacePolicy,
    ResidualChannel,
)
from reconstellate_core.profile_fitting_serialization import (
    profile_fit_alternative_from_dict,
    profile_fit_alternative_to_dict,
    profile_fit_attempt_from_dict,
    profile_fit_attempt_to_dict,
    profile_fit_request_from_dict,
    profile_fit_request_to_dict,
)
from reconstellate_core.profile_lifecycle import ManualEditHistory, ObservedProfileV2
from reconstellate_core.profile_match_review import (
    ProfileMatchHypothesis,
    ProfilePairReview,
)
from reconstellate_core.profile_match_review_serialization import (
    profile_match_hypothesis_from_dict,
    profile_match_hypothesis_to_dict,
    profile_pair_review_from_dict,
    profile_pair_review_to_dict,
)
from reconstellate_core.profile_matching import (
    ProfileRetrievalAttempt,
    ProfileRetrievalCandidate,
    ProfileRetrievalRequest,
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
from reconstellate_core.raster import (
    CalibrationRevision,
    RasterProfileAxisEvidence,
    RasterRegionRevision,
    RasterRegionRole,
)
from reconstellate_core.reconstruction import (
    GeneratedGeometryReference,
    ReconstructionHypothesis,
    ReconstructionInputSnapshot,
)
from reconstellate_core.review import (
    ProfileReviewDecision,
    ProfileReviewOutcome,
)
from reconstellate_core.section_extraction import (
    ProfileSeries,
    SectionDefinition,
    SectionExtractionResult,
    SectionFamilyDefinition,
)
from reconstellate_core.serialization import (
    calibration_revision_from_dict,
    calibration_revision_to_dict,
    coordinate_frame2d_from_dict,
    coordinate_frame2d_to_dict,
    coordinate_transform2d_from_dict,
    coordinate_transform2d_to_dict,
    external_source_from_dict,
    external_source_to_dict,
    manual_edit_history_to_dict,
    material_boundary_revision_from_dict,
    material_boundary_revision_to_dict,
    observed_profile_v2_from_dict,
    observed_profile_v2_to_dict,
    profile2d_from_dict,
    profile2d_to_dict,
    profile_review_decision_from_dict,
    profile_review_decision_to_dict,
    raster_digitisation_run_from_dict,
    raster_digitisation_run_to_dict,
    raster_page_reference_from_dict,
    raster_page_reference_to_dict,
    raster_profile_axis_evidence_from_dict,
    raster_profile_axis_evidence_to_dict,
    raster_profile_candidate_from_dict,
    raster_profile_candidate_to_dict,
    raster_profile_evidence_from_dict,
    raster_profile_evidence_to_dict,
    raster_region_revision_from_dict,
    raster_region_revision_to_dict,
    thickness_measurement_to_dict,
    transform3d_from_dict,
    transform3d_to_dict,
)
from reconstellate_core.sources import ExternalSource
from reconstellate_core.technical_illustration import TechnicalIllustrationScene
from reconstellate_core.units import LengthUnit
from reconstellate_services.repositories import (
    AnalysisWorkflowRepository,
    CombinedProfileMatchingRepository,
    DerivedWorkflowRepository,
    ExternalRecordRepository,
    ExternalSourceRepository,
    FragmentPlacementRepository,
    HypothesisRunRepository,
    ProfileGraphRepository,
    ProfileLibraryRepository,
    ProfileMatchRepository,
    ProfileRepository,
    ProfileRetrievalRepository,
    ReferenceCorpusRepository,
    SourceDocumentRepository,
    TransformRepository,
)


class _SQLiteJsonRepository[EntityT]:
    def __init__(
        self,
        connection: sqlite3.Connection,
        table: str,
        serialise: Callable[[EntityT], Mapping[str, Any]],
        deserialise: Callable[[Mapping[str, Any]], EntityT],
    ) -> None:
        if table not in {"external_sources", "profiles", "transforms"}:
            raise ValueError(f"Unsupported repository table: {table}")
        self._connection = connection
        self._table = table
        self._serialise = serialise
        self._deserialise = deserialise

    def save(self, entity: EntityT) -> None:
        payload = self._serialise(entity)
        entity_id = str(payload["id"])
        schema_version = int(payload["schema_version"])
        encoded_payload = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        self._connection.execute(
            f"""
            INSERT INTO {self._table}(id, schema_version, payload_json)
            VALUES (?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                schema_version = excluded.schema_version,
                payload_json = excluded.payload_json
            """,
            (entity_id, schema_version, encoded_payload),
        )
        self._connection.commit()

    def get(self, entity_id: EntityId) -> EntityT | None:
        row = self._connection.execute(
            f"SELECT payload_json FROM {self._table} WHERE id = ?",
            (str(entity_id),),
        ).fetchone()
        if row is None:
            return None
        payload = json.loads(str(row["payload_json"]))
        if not isinstance(payload, dict):
            raise ValueError(f"Invalid persisted payload in {self._table}")
        return self._deserialise(payload)

    def list_ids(self) -> tuple[EntityId, ...]:
        rows = self._connection.execute(f"SELECT id FROM {self._table} ORDER BY id").fetchall()
        return tuple(EntityId(str(row["id"])) for row in rows)


class SQLiteProfileRepository(_SQLiteJsonRepository[Profile2D], ProfileRepository):
    def __init__(self, connection: sqlite3.Connection) -> None:
        super().__init__(connection, "profiles", profile2d_to_dict, profile2d_from_dict)


class SQLiteTransformRepository(_SQLiteJsonRepository[Transform3D], TransformRepository):
    def __init__(self, connection: sqlite3.Connection) -> None:
        super().__init__(connection, "transforms", transform3d_to_dict, transform3d_from_dict)


class SQLiteExternalSourceRepository(
    _SQLiteJsonRepository[ExternalSource], ExternalSourceRepository
):
    def __init__(self, connection: sqlite3.Connection) -> None:
        super().__init__(
            connection,
            "external_sources",
            external_source_to_dict,
            external_source_from_dict,
        )


class SQLiteDerivedWorkflowRepository(DerivedWorkflowRepository):
    """Atomic metadata persistence for reconstruction and illustration v1."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def save_reconstruction(
        self,
        input_snapshot: ReconstructionInputSnapshot,
        geometry: GeneratedGeometryReference,
        hypothesis: ReconstructionHypothesis,
    ) -> None:
        if geometry.input_snapshot_id != input_snapshot.id:
            raise ValueError("Generated geometry references another reconstruction input")
        if (
            hypothesis.input_snapshot_id != input_snapshot.id
            or hypothesis.generated_geometry_id != geometry.id
        ):
            raise ValueError("Reconstruction hypothesis aggregate references differ")
        rows = (
            (
                "reconstruction_input",
                input_snapshot.id,
                input_snapshot.accepted_profile_id,
                input_snapshot.schema_version,
                reconstruction_input_to_dict(input_snapshot),
            ),
            (
                "generated_geometry",
                geometry.id,
                input_snapshot.id,
                geometry.schema_version,
                generated_geometry_to_dict(geometry),
            ),
            (
                "reconstruction_hypothesis",
                hypothesis.id,
                input_snapshot.id,
                hypothesis.schema_version,
                reconstruction_hypothesis_to_dict(hypothesis),
            ),
        )
        with self._connection:
            for kind, identity, parent, version, payload in rows:
                self._insert(kind, identity, parent, version, payload)

    def get_reconstruction_input(self, input_id: EntityId) -> ReconstructionInputSnapshot | None:
        payload = self._get("reconstruction_input", input_id)
        return None if payload is None else reconstruction_input_from_dict(payload)

    def get_generated_geometry(self, geometry_id: EntityId) -> GeneratedGeometryReference | None:
        payload = self._get("generated_geometry", geometry_id)
        return None if payload is None else generated_geometry_from_dict(payload)

    def get_reconstruction_hypothesis(
        self, hypothesis_id: EntityId
    ) -> ReconstructionHypothesis | None:
        payload = self._get("reconstruction_hypothesis", hypothesis_id)
        return None if payload is None else reconstruction_hypothesis_from_dict(payload)

    def save_illustration(self, scene: TechnicalIllustrationScene) -> None:
        with self._connection:
            self._insert(
                "technical_illustration",
                scene.id,
                scene.source_revision_id,
                scene.schema_version,
                illustration_scene_to_dict(scene),
            )

    def get_illustration(self, scene_id: EntityId) -> TechnicalIllustrationScene | None:
        payload = self._get("technical_illustration", scene_id)
        return None if payload is None else illustration_scene_from_dict(payload)

    def _insert(
        self,
        kind: str,
        identity: EntityId,
        parent_id: EntityId,
        schema_version: int,
        payload: Mapping[str, Any],
    ) -> None:
        self._connection.execute(
            """
            INSERT INTO derived_workflow_entities(
                entity_kind, id, parent_id, schema_version, payload_json
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                kind,
                str(identity),
                str(parent_id),
                schema_version,
                json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            ),
        )

    def _get(self, kind: str, identity: EntityId) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM derived_workflow_entities
            WHERE entity_kind = ? AND id = ?
            """,
            (kind, str(identity)),
        ).fetchone()
        return None if row is None else _decoded(row["payload_json"])


class SQLiteAnalysisWorkflowRepository(AnalysisWorkflowRepository):
    """Versioned canonical metadata for assembly, section and approximation workflows."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def append_join(self, join: FragmentJoin, expected_predecessor_id: EntityId | None) -> None:
        self._append_revision(
            "fragment_join",
            join.revision_id,
            join.id,
            join.supersedes_revision_id,
            join.revision,
            join.schema_version,
            join,
            expected_predecessor_id,
        )

    def get_join(self, join_id: EntityId) -> FragmentJoin | None:
        payload = self._current_payload("fragment_join", join_id)
        return None if payload is None else analysis_entity_from_dict(payload, FragmentJoin)

    def get_join_revision(self, revision_id: EntityId) -> FragmentJoin | None:
        payload = self._payload("fragment_join", revision_id)
        return None if payload is None else analysis_entity_from_dict(payload, FragmentJoin)

    def append_assembly(
        self, assembly: FragmentAssembly, expected_predecessor_id: EntityId | None
    ) -> None:
        missing = tuple(join_id for join_id in assembly.join_ids if self.get_join(join_id) is None)
        if missing:
            raise ValueError("Assembly references an unknown fragment join")
        self._append_revision(
            "fragment_assembly",
            assembly.revision_id,
            assembly.id,
            assembly.supersedes_revision_id,
            assembly.revision,
            assembly.schema_version,
            assembly,
            expected_predecessor_id,
        )

    def get_assembly(self, assembly_id: EntityId) -> FragmentAssembly | None:
        payload = self._current_payload("fragment_assembly", assembly_id)
        return None if payload is None else analysis_entity_from_dict(payload, FragmentAssembly)

    def get_assembly_revision(self, revision_id: EntityId) -> FragmentAssembly | None:
        payload = self._payload("fragment_assembly", revision_id)
        return None if payload is None else analysis_entity_from_dict(payload, FragmentAssembly)

    def save_section(self, definition: SectionDefinition, result: SectionExtractionResult) -> None:
        if result.definition_revision_id != definition.revision_id:
            raise ValueError("Section result references another definition revision")
        with self._connection:
            self._insert(
                "section_definition",
                definition.revision_id,
                definition.id,
                definition.supersedes_revision_id,
                definition.revision,
                definition.schema_version,
                definition,
            )
            self._insert(
                "section_result",
                result.id,
                result.id,
                definition.revision_id,
                1,
                result.schema_version,
                result,
            )

    def get_section_definition(self, revision_id: EntityId) -> SectionDefinition | None:
        payload = self._payload("section_definition", revision_id)
        return None if payload is None else analysis_entity_from_dict(payload, SectionDefinition)

    def get_section_result(self, result_id: EntityId) -> SectionExtractionResult | None:
        payload = self._payload("section_result", result_id)
        return (
            None if payload is None else analysis_entity_from_dict(payload, SectionExtractionResult)
        )

    def save_profile_series(self, family: SectionFamilyDefinition, series: ProfileSeries) -> None:
        if series.family_id != family.id:
            raise ValueError("Profile series references another section family")
        with self._connection:
            self._insert(
                "section_family", family.id, family.id, family.source_revision_id, 1, 1, family
            )
            self._insert(
                "profile_series",
                series.id,
                series.id,
                family.id,
                1,
                series.schema_version,
                series,
            )

    def get_section_family(self, family_id: EntityId) -> SectionFamilyDefinition | None:
        payload = self._payload("section_family", family_id)
        return (
            None if payload is None else analysis_entity_from_dict(payload, SectionFamilyDefinition)
        )

    def get_profile_series(self, series_id: EntityId) -> ProfileSeries | None:
        payload = self._payload("profile_series", series_id)
        return None if payload is None else analysis_entity_from_dict(payload, ProfileSeries)

    def save_approximation(
        self,
        request: ProfileApproximationRequest,
        result: ProfileApproximationResult,
    ) -> None:
        if result.request_id != request.id:
            raise ValueError("Approximation result references another request")
        with self._connection:
            self._insert(
                "approximation_request",
                request.id,
                request.id,
                request.observed_revision_id,
                1,
                request.schema_version,
                request,
            )
            self._insert(
                "approximation_result",
                result.id,
                result.id,
                request.id,
                1,
                result.schema_version,
                result,
            )

    def get_approximation_request(self, request_id: EntityId) -> ProfileApproximationRequest | None:
        payload = self._payload("approximation_request", request_id)
        return (
            None
            if payload is None
            else analysis_entity_from_dict(payload, ProfileApproximationRequest)
        )

    def get_approximation_result(self, result_id: EntityId) -> ProfileApproximationResult | None:
        payload = self._payload("approximation_result", result_id)
        return (
            None
            if payload is None
            else analysis_entity_from_dict(payload, ProfileApproximationResult)
        )

    def _append_revision(
        self,
        kind: str,
        revision_id: EntityId,
        stable_id: EntityId,
        parent_id: EntityId | None,
        ordinal: int,
        schema_version: int,
        value: object,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        current = self._current_revision_id(kind, stable_id)
        if current != expected_predecessor_id or parent_id != expected_predecessor_id:
            raise ValueError("Analysis workflow revision predecessor conflict")
        with self._connection:
            self._insert(kind, revision_id, stable_id, parent_id, ordinal, schema_version, value)

    def _insert(
        self,
        kind: str,
        revision_id: EntityId,
        stable_id: EntityId,
        parent_id: EntityId | None,
        ordinal: int,
        schema_version: int,
        value: object,
    ) -> None:
        payload = analysis_entity_to_dict(value)
        self._connection.execute(
            """
            INSERT INTO analysis_workflow_entities(
                entity_kind, revision_id, stable_id, parent_id,
                ordinal, schema_version, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                kind,
                str(revision_id),
                str(stable_id),
                None if parent_id is None else str(parent_id),
                ordinal,
                schema_version,
                json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            ),
        )

    def _payload(self, kind: str, revision_id: EntityId) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM analysis_workflow_entities
            WHERE entity_kind = ? AND revision_id = ?
            """,
            (kind, str(revision_id)),
        ).fetchone()
        return None if row is None else _decoded(row["payload_json"])

    def _current_payload(self, kind: str, stable_id: EntityId) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM analysis_workflow_entities
            WHERE entity_kind = ? AND stable_id = ?
            ORDER BY ordinal DESC LIMIT 1
            """,
            (kind, str(stable_id)),
        ).fetchone()
        return None if row is None else _decoded(row["payload_json"])

    def _current_revision_id(self, kind: str, stable_id: EntityId) -> EntityId | None:
        row = self._connection.execute(
            """
            SELECT revision_id FROM analysis_workflow_entities
            WHERE entity_kind = ? AND stable_id = ?
            ORDER BY ordinal DESC LIMIT 1
            """,
            (kind, str(stable_id)),
        ).fetchone()
        return None if row is None else EntityId(str(row["revision_id"]))


class SQLiteHypothesisRunRepository(HypothesisRunRepository):
    """Append-only run revisions with one payload per node (migration v10).

    Every save appends a run revision without nodes and inserts the nodes it adds in
    the same transaction, so an interrupted checkpoint leaves the previous revision
    and its nodes untouched. A revision must extend the saved nodes in their stored
    order; listing runs decodes run headers only.
    """

    _KIND = "hypothesis_run"

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def save_run(self, run: HypothesisSearchRun) -> None:
        payload = hypothesis_run_to_dict(run)
        nodes = payload.pop("nodes")
        run_id = str(run.id)
        revision = 1
        saved_count = 0
        current = self._latest_revision(run_id)
        if current is not None:
            stored = current["payload"]
            stored_graph = stored.get("graph")
            if HypothesisRunStatus(str(stored.get("status"))).terminal:
                raise RevisionConflictError("A terminal hypothesis run cannot be revised")
            if (
                stored.get("started_at") != payload["started_at"]
                or not isinstance(stored_graph, dict)
                or stored_graph.get("id") != payload["graph"]["id"]
                or stored.get("resumed_from_run_id") != payload["resumed_from_run_id"]
                or stored_graph.get("parameter_snapshot", {}).get("content_hash")
                != payload["graph"]["parameter_snapshot"]["content_hash"]
            ):
                raise RevisionConflictError(
                    "Hypothesis run revisions must preserve frozen identity"
                )
            saved_ids = self._node_ids(run_id)
            if [node["id"] for node in nodes][: len(saved_ids)] != saved_ids:
                raise RevisionConflictError(
                    "A hypothesis run checkpoint must extend the saved nodes"
                )
            revision = current["ordinal"] + 1
            saved_count = len(saved_ids)
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO hypothesis_run_entities(
                    entity_kind, revision_id, stable_id, parent_id,
                    ordinal, schema_version, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self._KIND,
                    f"{run_id}:{revision}",
                    run_id,
                    None if run.resumed_from_run_id is None else str(run.resumed_from_run_id),
                    revision,
                    run.schema_version,
                    json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                ),
            )
            for ordinal, node in enumerate(nodes, start=1):
                if ordinal > saved_count:
                    self._insert_node(run_id, ordinal, node)
            stored_count = int(
                self._connection.execute(
                    "SELECT COUNT(*) FROM hypothesis_run_nodes WHERE run_id = ?", (run_id,)
                ).fetchone()[0]
            )
            if stored_count != len(nodes):
                raise RevisionConflictError("Hypothesis run nodes changed under the checkpoint")

    def get_run(self, run_id: EntityId) -> HypothesisSearchRun | None:
        current = self._latest_revision(str(run_id))
        return None if current is None else self._load(str(run_id), current["payload"])

    def list_runs(self) -> tuple[HypothesisSearchRun, ...]:
        return self._ordered(self._current_payloads())

    def list_unfinished_runs(self) -> tuple[HypothesisSearchRun, ...]:
        return self._ordered(
            payload
            for payload in self._current_payloads()
            if not HypothesisRunStatus(str(payload.get("status"))).terminal
        )

    def _ordered(self, payloads: Iterable[dict[str, Any]]) -> tuple[HypothesisSearchRun, ...]:
        runs = [self._load(str(payload["id"]), payload) for payload in payloads]
        return tuple(sorted(runs, key=lambda item: (item.started_at, str(item.id))))

    def _load(self, run_id: str, payload: dict[str, Any]) -> HypothesisSearchRun:
        rows = self._connection.execute(
            """
            SELECT payload_json FROM hypothesis_run_nodes
            WHERE run_id = ? ORDER BY ordinal
            """,
            (run_id,),
        ).fetchall()
        checkpoint = payload.get("checkpoint")
        counted = checkpoint.get("candidate_count") if isinstance(checkpoint, dict) else None
        if len(rows) != counted:
            raise ValueError(
                f"Persisted hypothesis run {run_id} is missing nodes: "
                f"its checkpoint counts {counted}, storage returned {len(rows)}"
            )
        return hypothesis_run_from_dict(
            {**payload, "nodes": [self._decode(row["payload_json"]) for row in rows]}
        )

    def _latest_revision(self, run_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT ordinal, payload_json FROM hypothesis_run_entities
            WHERE entity_kind = ? AND stable_id = ?
            ORDER BY ordinal DESC LIMIT 1
            """,
            (self._KIND, run_id),
        ).fetchone()
        if row is None:
            return None
        return {"ordinal": int(row["ordinal"]), "payload": self._checked(row["payload_json"])}

    def _current_payloads(self) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT entity.payload_json
            FROM hypothesis_run_entities AS entity
            WHERE entity.entity_kind = ?
              AND entity.ordinal = (
                  SELECT MAX(latest.ordinal)
                  FROM hypothesis_run_entities AS latest
                  WHERE latest.entity_kind = entity.entity_kind
                    AND latest.stable_id = entity.stable_id
              )
            ORDER BY entity.stable_id
            """,
            (self._KIND,),
        ).fetchall()
        return [self._checked(row["payload_json"]) for row in rows]

    def _node_ids(self, run_id: str) -> list[str]:
        rows = self._connection.execute(
            "SELECT node_id FROM hypothesis_run_nodes WHERE run_id = ? ORDER BY ordinal",
            (run_id,),
        ).fetchall()
        return [str(row["node_id"]) for row in rows]

    def _insert_node(self, run_id: str, ordinal: int, node: dict[str, Any]) -> None:
        self._connection.execute(
            """
            INSERT INTO hypothesis_run_nodes(run_id, node_id, ordinal, schema_version, payload_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                run_id,
                node["id"],
                ordinal,
                node["schema_version"],
                json.dumps(node, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            ),
        )

    def _checked(self, raw_payload: object) -> dict[str, Any]:
        payload = self._decode(raw_payload)
        version = payload.get("serialization_version")
        if version != HYPOTHESIS_RUN_SERIALIZATION_VERSION:
            raise ValueError(f"Unsupported hypothesis-run serialization version: {version!r}")
        return payload

    @staticmethod
    def _decode(raw_payload: object) -> dict[str, Any]:
        try:
            payload = json.loads(str(raw_payload))
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError("Invalid hypothesis run JSON payload") from error
        if not isinstance(payload, dict):
            raise ValueError("Hypothesis run payload must be a JSON object")
        return payload


class SQLiteFragmentPlacementRepository(FragmentPlacementRepository):
    """Append-only v7 persistence for common frames, policies and placements."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def save_common_frame(self, frame: CommonReferenceFrame) -> None:
        self._save_immutable(
            "common_frame",
            frame.revision_id,
            frame.id,
            frame.coordinate_frame_id,
            frame.schema_version,
            common_reference_frame_to_dict(frame),
        )

    def get_common_frame(self, frame_id: EntityId) -> CommonReferenceFrame | None:
        payload = self._current_payload("common_frame", frame_id)
        return None if payload is None else common_reference_frame_from_dict(payload)

    def save_policy(self, policy: PlacementPolicySnapshot) -> None:
        self._save_immutable(
            "placement_policy",
            policy.id,
            policy.id,
            None,
            policy.schema_version,
            placement_policy_to_dict(policy),
        )

    def get_policy(self, policy_id: EntityId) -> PlacementPolicySnapshot | None:
        payload = self._current_payload("placement_policy", policy_id)
        return None if payload is None else placement_policy_from_dict(payload)

    def append_placement(
        self,
        placement: FragmentPlacement,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        if self.get_common_frame(placement.common_frame_id) is None:
            raise MissingGraphReferenceError("Placement common frame does not exist")
        if self.get_policy(placement.policy_snapshot_id) is None:
            raise MissingGraphReferenceError("Placement policy does not exist")
        current = self.get_placement(placement.id)
        actual = None if current is None else current.revision_id
        if actual != expected_predecessor_id:
            raise RevisionConflictError(
                f"Expected placement predecessor {expected_predecessor_id}, found {actual}"
            )
        if placement.supersedes_revision_id != expected_predecessor_id:
            raise ValueError("Placement predecessor does not match optimistic append")
        self._insert(
            "fragment_placement",
            placement.revision_id,
            placement.id,
            placement.subject_revision_id,
            placement.revision,
            placement.schema_version,
            fragment_placement_to_dict(placement),
        )

    def get_placement(self, placement_id: EntityId) -> FragmentPlacement | None:
        payload = self._current_payload("fragment_placement", placement_id)
        return None if payload is None else fragment_placement_from_dict(payload)

    def get_placement_revision(self, revision_id: EntityId) -> FragmentPlacement | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM three_d_entities
            WHERE entity_kind = 'fragment_placement' AND revision_id = ?
            """,
            (str(revision_id),),
        ).fetchone()
        return None if row is None else fragment_placement_from_dict(_decoded(row["payload_json"]))

    def list_placements(self) -> tuple[FragmentPlacement, ...]:
        rows = self._connection.execute(
            """
            SELECT payload_json FROM three_d_entities AS entity
            WHERE entity_kind = 'fragment_placement'
              AND ordinal = (
                SELECT MAX(current.ordinal) FROM three_d_entities AS current
                WHERE current.entity_kind = entity.entity_kind
                  AND current.stable_id = entity.stable_id
              )
            ORDER BY stable_id
            """
        ).fetchall()
        return tuple(fragment_placement_from_dict(_decoded(row["payload_json"])) for row in rows)

    def _save_immutable(
        self,
        kind: str,
        revision_id: EntityId,
        stable_id: EntityId,
        parent_id: EntityId | None,
        schema_version: int,
        payload: Mapping[str, Any],
    ) -> None:
        existing = self._revision_payload(kind, revision_id)
        if existing is not None:
            if existing != dict(payload):
                raise ValueError(f"Immutable {kind} revision already exists with other payload")
            return
        self._insert(kind, revision_id, stable_id, parent_id, 1, schema_version, payload)

    def _insert(
        self,
        kind: str,
        revision_id: EntityId,
        stable_id: EntityId,
        parent_id: EntityId | None,
        ordinal: int,
        schema_version: int,
        payload: Mapping[str, Any],
    ) -> None:
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO three_d_entities(
                    entity_kind, revision_id, stable_id, parent_id,
                    ordinal, schema_version, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    kind,
                    str(revision_id),
                    str(stable_id),
                    None if parent_id is None else str(parent_id),
                    ordinal,
                    schema_version,
                    encoded,
                ),
            )

    def _current_payload(self, kind: str, stable_id: EntityId) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM three_d_entities
            WHERE entity_kind = ? AND stable_id = ?
            ORDER BY ordinal DESC LIMIT 1
            """,
            (kind, str(stable_id)),
        ).fetchone()
        return None if row is None else _decoded(row["payload_json"])

    def _revision_payload(self, kind: str, revision_id: EntityId) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM three_d_entities
            WHERE entity_kind = ? AND revision_id = ?
            """,
            (kind, str(revision_id)),
        ).fetchone()
        return None if row is None else _decoded(row["payload_json"])


def _decoded(value: object) -> dict[str, Any]:
    payload = json.loads(str(value))
    if not isinstance(payload, dict):
        raise ValueError("Persisted 3D workflow payload must be an object")
    return payload


class RevisionConflictError(RuntimeError):
    """Raised when an immutable revision append loses its optimistic check."""


class MissingGraphReferenceError(ValueError):
    """Raised when an aggregate references an entity absent from the project."""


class SQLiteProfileGraphRepository(ProfileGraphRepository):
    """SQLite persistence for immutable Profile Core v2 entities and aggregates."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def save_page(self, page: RasterPageReference) -> None:
        source = SQLiteExternalSourceRepository(self._connection).get(page.source_id)
        if source is None:
            raise MissingGraphReferenceError("Raster page source does not exist")
        if not source.fingerprint.matches_content(page.source_fingerprint):
            raise ValueError("Raster page fingerprint does not match its registered source")
        self._save_one(
            "raster_page",
            page.id,
            page.schema_version,
            raster_page_reference_to_dict(page),
            parent_id=page.source_id,
            ordinal=page.page_index + 1,
        )

    def list_pages(self, source_id: EntityId) -> tuple[RasterPageReference, ...]:
        return tuple(
            raster_page_reference_from_dict(payload)
            for payload in self._list_payloads("raster_page", parent_id=source_id)
        )

    def get_page(self, page_id: EntityId) -> RasterPageReference | None:
        payload = self._get_payload("raster_page", page_id)
        return None if payload is None else raster_page_reference_from_dict(payload)

    def append_region_revision(
        self,
        region: RasterRegionRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        page = self._require_page(region.page_id)
        if not (
            0.0 <= region.top_left.x < region.bottom_right.x <= page.pixel_width
            and 0.0 <= region.top_left.y < region.bottom_right.y <= page.pixel_height
        ):
            raise ValueError("Raster region must be within its page dimensions")
        self._append_revision(
            "raster_region",
            region.revision_id,
            region.region_id,
            region.revision,
            region.supersedes_revision_id,
            expected_predecessor_id,
            region.schema_version,
            raster_region_revision_to_dict(region),
            parent_id=region.page_id,
        )

    def append_calibration_revision(
        self,
        calibration: CalibrationRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        self._require_page(calibration.page_id)
        scale_region = self._require_region(calibration.scale_region_revision_id)
        if scale_region.region_id != calibration.scale_region_id:
            raise ValueError("Calibration scale-region identities are inconsistent")
        if scale_region.page_id != calibration.page_id:
            raise ValueError("Calibration and scale region must use the same page")
        if scale_region.role is not RasterRegionRole.SCALE:
            raise ValueError("Calibration requires a scale region")
        for point in (calibration.pixel_start, calibration.pixel_end):
            if not (
                scale_region.top_left.x <= point.x <= scale_region.bottom_right.x
                and scale_region.top_left.y <= point.y <= scale_region.bottom_right.y
            ):
                raise ValueError("Calibration segment must remain within its scale region")
        self._append_revision(
            "calibration",
            calibration.revision_id,
            calibration.calibration_id,
            calibration.revision,
            calibration.supersedes_revision_id,
            expected_predecessor_id,
            calibration.schema_version,
            calibration_revision_to_dict(calibration),
            parent_id=calibration.page_id,
        )

    def get_region_revision(self, revision_id: EntityId) -> RasterRegionRevision | None:
        payload = self._get_payload("raster_region", revision_id)
        return None if payload is None else raster_region_revision_from_dict(payload)

    def list_region_revisions(self, region_id: EntityId) -> tuple[RasterRegionRevision, ...]:
        return tuple(
            raster_region_revision_from_dict(payload)
            for payload in self._list_stable_payloads("raster_region", region_id)
        )

    def get_calibration_revision(self, revision_id: EntityId) -> CalibrationRevision | None:
        payload = self._get_payload("calibration", revision_id)
        return None if payload is None else calibration_revision_from_dict(payload)

    def list_calibration_revisions(
        self, calibration_id: EntityId
    ) -> tuple[CalibrationRevision, ...]:
        return tuple(
            calibration_revision_from_dict(payload)
            for payload in self._list_stable_payloads("calibration", calibration_id)
        )

    def append_axis_revision(
        self,
        axis: RasterProfileAxisEvidence,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        self._require_page(axis.page_id)
        region = self._require_region(axis.profile_region_revision_id)
        if region.region_id != axis.profile_region_id or region.page_id != axis.page_id:
            raise ValueError("Axis and profile-region identities are inconsistent")
        if region.role is not RasterRegionRole.PROFILE:
            raise ValueError("Raster profile axis requires a profile region")
        for point in (axis.pixel_start, axis.pixel_end):
            if not (
                region.top_left.x <= point.x <= region.bottom_right.x
                and region.top_left.y <= point.y <= region.bottom_right.y
            ):
                raise ValueError("Raster profile axis must remain within its profile region")
        self._append_revision(
            "raster_axis",
            axis.revision_id,
            axis.axis_id,
            axis.revision,
            axis.supersedes_revision_id,
            expected_predecessor_id,
            axis.schema_version,
            raster_profile_axis_evidence_to_dict(axis),
            parent_id=axis.page_id,
        )

    def save_frame(self, frame: CoordinateFrame2D) -> None:
        if (
            frame.parent_frame_id is not None
            and self._get_payload("coordinate_frame", frame.parent_frame_id) is None
        ):
            raise MissingGraphReferenceError("Coordinate parent frame does not exist")
        self._save_one(
            "coordinate_frame",
            frame.id,
            frame.schema_version,
            coordinate_frame2d_to_dict(frame),
        )

    def get_frame(self, frame_id: EntityId) -> CoordinateFrame2D | None:
        payload = self._get_payload("coordinate_frame", frame_id)
        return None if payload is None else coordinate_frame2d_from_dict(payload)

    def get_axis_revision(self, revision_id: EntityId) -> RasterProfileAxisEvidence | None:
        payload = self._get_payload("raster_axis", revision_id)
        return None if payload is None else raster_profile_axis_evidence_from_dict(payload)

    def list_axis_revisions(self, axis_id: EntityId) -> tuple[RasterProfileAxisEvidence, ...]:
        return tuple(
            raster_profile_axis_evidence_from_dict(payload)
            for payload in self._list_stable_payloads("raster_axis", axis_id)
        )

    def save_coordinate_transform(self, transform: CoordinateTransform2D) -> None:
        if self._get_payload("coordinate_frame", transform.source_frame_id) is None:
            raise MissingGraphReferenceError("Coordinate transform source frame does not exist")
        if self._get_payload("coordinate_frame", transform.target_frame_id) is None:
            raise MissingGraphReferenceError("Coordinate transform target frame does not exist")
        self._save_one(
            "coordinate_transform",
            transform.id,
            transform.schema_version,
            coordinate_transform2d_to_dict(transform),
        )

    def get_coordinate_transform(self, transform_id: EntityId) -> CoordinateTransform2D | None:
        payload = self._get_payload("coordinate_transform", transform_id)
        return None if payload is None else coordinate_transform2d_from_dict(payload)

    def save_raster_evidence(self, evidence: RasterProfileEvidence) -> None:
        self._validate_raster_evidence(evidence)
        self._save_one(
            "raster_evidence",
            evidence.id,
            evidence.schema_version,
            raster_profile_evidence_to_dict(evidence),
            parent_id=evidence.page_id,
        )

    def save_raster_execution_context(
        self,
        raster_frame: CoordinateFrame2D,
        profile_frame: CoordinateFrame2D,
        transform: CoordinateTransform2D,
        evidence: RasterProfileEvidence,
    ) -> None:
        if profile_frame.parent_frame_id != raster_frame.id:
            raise ValueError("Profile frame must name the raster frame as its parent")
        if (
            transform.source_frame_id != raster_frame.id
            or transform.target_frame_id != profile_frame.id
            or evidence.raster_frame_id != raster_frame.id
            or evidence.profile_frame_id != profile_frame.id
            or evidence.coordinate_transform_id != transform.id
        ):
            raise ValueError("Raster execution context coordinate identities are inconsistent")
        with self._connection:
            self._insert(
                "coordinate_frame",
                raster_frame.id,
                raster_frame.schema_version,
                coordinate_frame2d_to_dict(raster_frame),
            )
            self._insert(
                "coordinate_frame",
                profile_frame.id,
                profile_frame.schema_version,
                coordinate_frame2d_to_dict(profile_frame),
            )
            self._insert(
                "coordinate_transform",
                transform.id,
                transform.schema_version,
                coordinate_transform2d_to_dict(transform),
            )
            self._validate_raster_evidence(evidence)
            self._insert(
                "raster_evidence",
                evidence.id,
                evidence.schema_version,
                raster_profile_evidence_to_dict(evidence),
                parent_id=evidence.page_id,
            )

    def _validate_raster_evidence(self, evidence: RasterProfileEvidence) -> None:
        page = self._require_page(evidence.page_id)
        if page.source_id != evidence.source_id or not page.source_fingerprint.matches_content(
            evidence.source_fingerprint
        ):
            raise ValueError("Raster evidence source and page identities are inconsistent")
        region = self._require_region(evidence.profile_region_revision_id)
        axis = self._require_axis(evidence.axis_revision_id)
        if (
            region.region_id != evidence.profile_region_id
            or region.page_id != evidence.page_id
            or axis.axis_id != evidence.axis_id
            or axis.profile_region_revision_id != evidence.profile_region_revision_id
        ):
            raise ValueError("Raster evidence profile-region and axis links are inconsistent")
        raster_frame = self._require_frame(evidence.raster_frame_id)
        profile_frame = self._require_frame(evidence.profile_frame_id)
        transform = self._require_transform(evidence.coordinate_transform_id)
        if (
            transform.source_frame_id != raster_frame.id
            or transform.target_frame_id != profile_frame.id
        ):
            raise ValueError("Raster evidence transform does not connect its declared frames")
        if evidence.calibration_revision_id is not None:
            calibration = self._require_calibration(evidence.calibration_revision_id)
            if (
                calibration.calibration_id != evidence.calibration_id
                or calibration.page_id != evidence.page_id
                or calibration.scale_region_id != evidence.scale_region_id
                or calibration.scale_region_revision_id != evidence.scale_region_revision_id
            ):
                raise ValueError("Raster evidence calibration links are inconsistent")
            if profile_frame.unit != calibration.unit:
                raise ValueError("Calibrated evidence profile frame must use calibration units")

    def save_run_with_candidates(
        self,
        run: RasterDigitisationRun,
        candidates: tuple[RasterProfileCandidate, ...],
    ) -> None:
        validate_candidate_set(run, candidates)
        evidence = self._require_evidence(run.evidence_id)
        profile_frame = self._require_frame(evidence.profile_frame_id)
        for candidate in candidates:
            if candidate.profile.coordinate_frame_id != profile_frame.id:
                raise ValueError("Candidate profile must use its evidence profile frame")
            if candidate.profile.unit != profile_frame.unit:
                raise ValueError("Candidate profile unit must match its evidence profile frame")
        with self._connection:
            self._insert(
                "digitisation_run",
                run.id,
                run.schema_version,
                raster_digitisation_run_to_dict(run),
                parent_id=run.evidence_id,
            )
            for candidate in candidates:
                self._insert(
                    "raster_candidate",
                    candidate.id,
                    candidate.schema_version,
                    raster_profile_candidate_to_dict(candidate),
                    parent_id=run.id,
                    ordinal=candidate.rank,
                )

    def get_raster_evidence(self, evidence_id: EntityId) -> RasterProfileEvidence | None:
        payload = self._get_payload("raster_evidence", evidence_id)
        return None if payload is None else raster_profile_evidence_from_dict(payload)

    def list_raster_evidence(self, page_id: EntityId) -> tuple[RasterProfileEvidence, ...]:
        self._require_page(page_id)
        return tuple(
            raster_profile_evidence_from_dict(payload)
            for payload in self._list_payloads("raster_evidence", parent_id=page_id)
        )

    def save_review_result(
        self,
        decision: ProfileReviewDecision,
        observed: ObservedProfileV2 | None = None,
        history: ManualEditHistory | None = None,
    ) -> None:
        candidate = self._require_candidate(decision.candidate_id)
        decisions = (*self.list_review_decisions(candidate.id), decision)
        validate_review_chain(candidate.id, decisions)
        if decision.outcome is ProfileReviewOutcome.ACCEPTED:
            if observed is None:
                raise ValueError("Accepted review result requires an observed profile")
            validate_acceptance(candidate, observed, decision, history)
        elif observed is not None or history is not None:
            raise ValueError("Rejected review result must not persist acceptance entities")
        with self._connection:
            self._insert(
                "review_decision",
                decision.id,
                decision.schema_version,
                profile_review_decision_to_dict(decision),
                stable_id=candidate.id,
                parent_id=candidate.id,
                ordinal=decision.sequence,
            )
            if history is not None:
                self._insert(
                    "manual_edit_history",
                    history.id,
                    history.schema_version,
                    manual_edit_history_to_dict(history),
                    parent_id=candidate.id,
                )
            if observed is not None:
                self._insert(
                    "observed_profile",
                    observed.id,
                    observed.schema_version,
                    observed_profile_v2_to_dict(observed),
                    parent_id=candidate.id,
                )

    def save_material_boundary(self, boundary: MaterialBoundaryRevision) -> None:
        if self.get_observed_profile(boundary.profile_id) is None:
            raise MissingGraphReferenceError("Material boundary profile does not exist")
        self._append_revision(
            "material_boundary",
            boundary.revision_id,
            boundary.boundary_id,
            boundary.revision,
            boundary.supersedes_revision_id,
            boundary.supersedes_revision_id,
            boundary.schema_version,
            material_boundary_revision_to_dict(boundary),
            parent_id=boundary.profile_id,
        )

    def save_thickness_measurement(self, measurement: ThicknessMeasurement) -> None:
        exterior = self._require_material_boundary(measurement.exterior_boundary_revision_id)
        interior = self._require_material_boundary(measurement.interior_boundary_revision_id)
        if (
            exterior.profile_id != measurement.profile_id
            or interior.profile_id != measurement.profile_id
        ):
            raise ValueError("Thickness boundaries must belong to the measured profile")
        self._save_one(
            "thickness_measurement",
            measurement.id,
            measurement.schema_version,
            thickness_measurement_to_dict(measurement),
            parent_id=measurement.profile_id,
        )

    def get_run(self, run_id: EntityId) -> RasterDigitisationRun | None:
        payload = self._get_payload("digitisation_run", run_id)
        return None if payload is None else raster_digitisation_run_from_dict(payload)

    def list_runs(self, evidence_id: EntityId) -> tuple[RasterDigitisationRun, ...]:
        return tuple(
            raster_digitisation_run_from_dict(payload)
            for payload in self._list_payloads("digitisation_run", parent_id=evidence_id)
        )

    def get_candidate(self, candidate_id: EntityId) -> RasterProfileCandidate | None:
        payload = self._get_payload("raster_candidate", candidate_id)
        return None if payload is None else raster_profile_candidate_from_dict(payload)

    def list_candidates(self, run_id: EntityId) -> tuple[RasterProfileCandidate, ...]:
        return tuple(
            raster_profile_candidate_from_dict(payload)
            for payload in self._list_payloads("raster_candidate", parent_id=run_id)
        )

    def list_review_decisions(self, candidate_id: EntityId) -> tuple[ProfileReviewDecision, ...]:
        return tuple(
            profile_review_decision_from_dict(payload)
            for payload in self._list_payloads("review_decision", parent_id=candidate_id)
        )

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None:
        payload = self._get_payload("observed_profile", profile_id)
        return None if payload is None else observed_profile_v2_from_dict(payload)

    def _save_one(
        self,
        kind: str,
        entity_id: EntityId,
        schema_version: int,
        payload: Mapping[str, Any],
        *,
        parent_id: EntityId | None = None,
        ordinal: int | None = None,
    ) -> None:
        with self._connection:
            self._insert(
                kind,
                entity_id,
                schema_version,
                payload,
                parent_id=parent_id,
                ordinal=ordinal,
            )

    def _append_revision(
        self,
        kind: str,
        revision_id: EntityId,
        stable_id: EntityId,
        revision: int,
        predecessor_id: EntityId | None,
        expected_predecessor_id: EntityId | None,
        schema_version: int,
        payload: Mapping[str, Any],
        *,
        parent_id: EntityId,
    ) -> None:
        row = self._connection.execute(
            """
            SELECT id, ordinal FROM profile_core_entities
            WHERE entity_kind = ? AND stable_id = ?
            ORDER BY ordinal DESC LIMIT 1
            """,
            (kind, str(stable_id)),
        ).fetchone()
        current_id = None if row is None else EntityId(str(row["id"]))
        current_revision = 0 if row is None else int(row["ordinal"])
        if current_id != expected_predecessor_id or predecessor_id != expected_predecessor_id:
            raise RevisionConflictError("Revision predecessor does not match current state")
        if revision != current_revision + 1:
            raise RevisionConflictError("Revision number is not contiguous")
        with self._connection:
            self._insert(
                kind,
                revision_id,
                schema_version,
                payload,
                stable_id=stable_id,
                parent_id=parent_id,
                ordinal=revision,
            )

    def _insert(
        self,
        kind: str,
        entity_id: EntityId,
        schema_version: int,
        payload: Mapping[str, Any],
        *,
        stable_id: EntityId | None = None,
        parent_id: EntityId | None = None,
        ordinal: int | None = None,
    ) -> None:
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self._connection.execute(
            """
            INSERT INTO profile_core_entities(
                entity_kind, id, stable_id, parent_id, ordinal, schema_version, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                kind,
                str(entity_id),
                None if stable_id is None else str(stable_id),
                None if parent_id is None else str(parent_id),
                ordinal,
                schema_version,
                encoded,
            ),
        )

    def _get_payload(self, kind: str, entity_id: EntityId) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT payload_json FROM profile_core_entities WHERE entity_kind = ? AND id = ?",
            (kind, str(entity_id)),
        ).fetchone()
        if row is None:
            return None
        return self._decode_payload(row["payload_json"], kind)

    def _list_payloads(
        self,
        kind: str,
        *,
        parent_id: EntityId,
    ) -> tuple[dict[str, Any], ...]:
        rows = self._connection.execute(
            """
            SELECT payload_json FROM profile_core_entities
            WHERE entity_kind = ? AND parent_id = ?
            ORDER BY ordinal, id
            """,
            (kind, str(parent_id)),
        ).fetchall()
        return tuple(self._decode_payload(row["payload_json"], kind) for row in rows)

    def _list_stable_payloads(
        self,
        kind: str,
        stable_id: EntityId,
    ) -> tuple[dict[str, Any], ...]:
        rows = self._connection.execute(
            """
            SELECT payload_json FROM profile_core_entities
            WHERE entity_kind = ? AND stable_id = ?
            ORDER BY ordinal, id
            """,
            (kind, str(stable_id)),
        ).fetchall()
        return tuple(self._decode_payload(row["payload_json"], kind) for row in rows)

    @staticmethod
    def _decode_payload(raw_payload: object, kind: str) -> dict[str, Any]:
        payload = json.loads(str(raw_payload))
        if not isinstance(payload, dict):
            raise ValueError(f"Invalid persisted {kind} payload")
        return payload

    def _require_page(self, entity_id: EntityId) -> RasterPageReference:
        payload = self._get_payload("raster_page", entity_id)
        if payload is None:
            raise MissingGraphReferenceError("Raster page does not exist")
        return raster_page_reference_from_dict(payload)

    def _require_region(self, entity_id: EntityId) -> RasterRegionRevision:
        payload = self._get_payload("raster_region", entity_id)
        if payload is None:
            raise MissingGraphReferenceError("Raster region revision does not exist")
        return raster_region_revision_from_dict(payload)

    def _require_calibration(self, entity_id: EntityId) -> CalibrationRevision:
        payload = self._get_payload("calibration", entity_id)
        if payload is None:
            raise MissingGraphReferenceError("Calibration revision does not exist")
        return calibration_revision_from_dict(payload)

    def _require_axis(self, entity_id: EntityId) -> RasterProfileAxisEvidence:
        payload = self._get_payload("raster_axis", entity_id)
        if payload is None:
            raise MissingGraphReferenceError("Raster axis revision does not exist")
        return raster_profile_axis_evidence_from_dict(payload)

    def _require_frame(self, entity_id: EntityId) -> CoordinateFrame2D:
        payload = self._get_payload("coordinate_frame", entity_id)
        if payload is None:
            raise MissingGraphReferenceError("Coordinate frame does not exist")
        return coordinate_frame2d_from_dict(payload)

    def _require_transform(self, entity_id: EntityId) -> CoordinateTransform2D:
        payload = self._get_payload("coordinate_transform", entity_id)
        if payload is None:
            raise MissingGraphReferenceError("Coordinate transform does not exist")
        return coordinate_transform2d_from_dict(payload)

    def _require_evidence(self, entity_id: EntityId) -> RasterProfileEvidence:
        payload = self._get_payload("raster_evidence", entity_id)
        if payload is None:
            raise MissingGraphReferenceError("Raster evidence does not exist")
        return raster_profile_evidence_from_dict(payload)

    def _require_candidate(self, entity_id: EntityId) -> RasterProfileCandidate:
        payload = self._get_payload("raster_candidate", entity_id)
        if payload is None:
            raise MissingGraphReferenceError("Raster candidate does not exist")
        return raster_profile_candidate_from_dict(payload)

    def _require_material_boundary(self, entity_id: EntityId) -> MaterialBoundaryRevision:
        payload = self._get_payload("material_boundary", entity_id)
        if payload is None:
            raise MissingGraphReferenceError("Material boundary revision does not exist")
        return material_boundary_revision_from_dict(payload)


class SQLiteProfileLibraryRepository(
    ProfileLibraryRepository,
    ExternalRecordRepository,
    ReferenceCorpusRepository,
):
    """Revisioned accepted-profile metadata and local collection storage."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def append_profile_metadata(
        self,
        metadata: LibraryProfileMetadata,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        current = self.get_profile_metadata(metadata.profile_id)
        self._validate_predecessor(current, expected_predecessor_id, "profile metadata")
        if current is not None and (
            metadata.evidence_id != current.evidence_id
            or metadata.source_id != current.source_id
            or metadata.review_decision_id != current.review_decision_id
            or metadata.unit != current.unit
            or metadata.coordinate_frame_id != current.coordinate_frame_id
            or metadata.kind != current.kind
        ):
            raise ValueError("Profile metadata revisions must preserve accepted-profile identity")
        observed = self.get_observed_profile(metadata.profile_id)
        if observed is None:
            raise MissingGraphReferenceError("Accepted observed profile does not exist")
        decision = self.get_review_decision(metadata.review_decision_id)
        if decision is None:
            raise MissingGraphReferenceError("Accepted review decision does not exist")
        evidence_payload = self._core_payload("raster_evidence", metadata.evidence_id)
        if evidence_payload is None:
            raise MissingGraphReferenceError("Raster profile evidence does not exist")
        evidence = raster_profile_evidence_from_dict(evidence_payload)
        page_payload = self._core_payload("raster_page", evidence.page_id)
        if page_payload is None:
            raise MissingGraphReferenceError("Raster evidence page does not exist")
        page = raster_page_reference_from_dict(page_payload)
        if (
            decision.outcome is not ProfileReviewOutcome.ACCEPTED
            or decision.resulting_profile_id != observed.id
            or observed.evidence.evidence_id != metadata.evidence_id
            or observed.profile.unit != metadata.unit
            or observed.profile.coordinate_frame_id != metadata.coordinate_frame_id
            or page.source_id != metadata.source_id
        ):
            raise ValueError("Library metadata does not match its accepted profile graph")
        self._insert_revision(
            "profile_metadata",
            metadata.revision_id,
            metadata.profile_id,
            metadata.profile_id,
            metadata.revision,
            metadata.schema_version,
            library_profile_metadata_to_dict(metadata),
        )

    def get_profile_metadata(self, profile_id: EntityId) -> LibraryProfileMetadata | None:
        payload = self._current_payload("profile_metadata", profile_id)
        return None if payload is None else library_profile_metadata_from_dict(payload)

    def list_profile_metadata(self) -> tuple[LibraryProfileMetadata, ...]:
        return tuple(
            library_profile_metadata_from_dict(payload)
            for payload in self._list_current_payloads("profile_metadata")
        )

    def append_collection_revision(
        self,
        collection: ProfileCollectionRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        current = self.get_collection(collection.collection_id)
        self._validate_predecessor(current, expected_predecessor_id, "collection")
        self._insert_revision(
            "profile_collection",
            collection.revision_id,
            collection.collection_id,
            None,
            collection.revision,
            collection.schema_version,
            profile_collection_revision_to_dict(collection),
        )

    def get_collection(self, collection_id: EntityId) -> ProfileCollectionRevision | None:
        payload = self._current_payload("profile_collection", collection_id)
        return None if payload is None else profile_collection_revision_from_dict(payload)

    def list_collections(self) -> tuple[ProfileCollectionRevision, ...]:
        return tuple(
            profile_collection_revision_from_dict(payload)
            for payload in self._list_current_payloads("profile_collection")
        )

    def append_membership_revision(
        self,
        membership: ProfileCollectionMembershipRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        if self.get_collection(membership.collection_id) is None:
            raise MissingGraphReferenceError("Profile collection does not exist")
        if self.get_profile_metadata(membership.profile_id) is None:
            raise MissingGraphReferenceError("Library profile does not exist")
        current = self.get_membership(membership.collection_id, membership.profile_id)
        self._validate_predecessor(current, expected_predecessor_id, "membership")
        if current is not None and membership.membership_id != current.membership_id:
            raise ValueError("Membership revisions must preserve membership identity")
        self._insert_revision(
            "profile_collection_membership",
            membership.revision_id,
            membership.membership_id,
            membership.collection_id,
            membership.revision,
            membership.schema_version,
            profile_collection_membership_to_dict(membership),
        )

    def get_membership(
        self, collection_id: EntityId, profile_id: EntityId
    ) -> ProfileCollectionMembershipRevision | None:
        return next(
            (
                item
                for item in self.list_memberships()
                if item.collection_id == collection_id and item.profile_id == profile_id
            ),
            None,
        )

    def list_memberships(self) -> tuple[ProfileCollectionMembershipRevision, ...]:
        return tuple(
            profile_collection_membership_from_dict(payload)
            for payload in self._list_current_payloads("profile_collection_membership")
        )

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None:
        payload = self._core_payload("observed_profile", profile_id)
        return None if payload is None else observed_profile_v2_from_dict(payload)

    def get_review_decision(self, decision_id: EntityId) -> ProfileReviewDecision | None:
        payload = self._core_payload("review_decision", decision_id)
        return None if payload is None else profile_review_decision_from_dict(payload)

    def save_vocabulary_snapshot(self, snapshot: VocabularySnapshot) -> None:
        if self.get_vocabulary_snapshot(snapshot.id) is not None:
            raise ValueError("Vocabulary snapshot already exists")
        self._insert_revision(
            "vocabulary_snapshot",
            snapshot.id,
            snapshot.id,
            None,
            1,
            snapshot.schema_version,
            vocabulary_snapshot_to_dict(snapshot),
        )

    def get_vocabulary_snapshot(self, snapshot_id: EntityId) -> VocabularySnapshot | None:
        payload = self._current_payload("vocabulary_snapshot", snapshot_id)
        return None if payload is None else vocabulary_snapshot_from_dict(payload)

    def list_vocabulary_snapshots(self) -> tuple[VocabularySnapshot, ...]:
        return tuple(
            vocabulary_snapshot_from_dict(payload)
            for payload in self._list_current_payloads("vocabulary_snapshot")
        )

    def append_context_hypothesis(
        self,
        hypothesis: ArchaeologicalContextHypothesis,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        if (
            self.get_profile_metadata(hypothesis.profile_id) is None
            and self.get_reference_profile(hypothesis.profile_id) is None
        ):
            raise MissingGraphReferenceError("Context profile is not in the local library")
        current = self.get_context_hypothesis(hypothesis.id)
        self._validate_predecessor(current, expected_predecessor_id, "context hypothesis")
        if current is not None and hypothesis.profile_id != current.profile_id:
            raise ValueError("Context revisions must preserve profile identity")
        known_concepts = {
            concept.id
            for snapshot in self.list_vocabulary_snapshots()
            for concept in snapshot.concepts
        }
        referenced_concepts = set(hypothesis.culture_concept_ids)
        if (
            hypothesis.chronology is not None
            and hypothesis.chronology.named_period_concept_id is not None
        ):
            referenced_concepts.add(hypothesis.chronology.named_period_concept_id)
        if not referenced_concepts.issubset(known_concepts):
            raise MissingGraphReferenceError("Context references an unknown vocabulary concept")
        if hypothesis.is_default_search_context:
            duplicate_default = next(
                (
                    item
                    for item in self.list_context_hypotheses(hypothesis.profile_id)
                    if item.id != hypothesis.id and item.is_default_search_context
                ),
                None,
            )
            if duplicate_default is not None:
                raise ValueError("A profile already has a default context hypothesis")
        self._insert_revision(
            "archaeological_context",
            hypothesis.revision_id,
            hypothesis.id,
            hypothesis.profile_id,
            hypothesis.revision,
            hypothesis.schema_version,
            archaeological_context_to_dict(hypothesis),
        )

    def get_context_hypothesis(
        self, hypothesis_id: EntityId
    ) -> ArchaeologicalContextHypothesis | None:
        payload = self._current_payload("archaeological_context", hypothesis_id)
        return None if payload is None else archaeological_context_from_dict(payload)

    def list_context_hypotheses(
        self, profile_id: EntityId | None = None
    ) -> tuple[ArchaeologicalContextHypothesis, ...]:
        hypotheses = tuple(
            archaeological_context_from_dict(payload)
            for payload in self._list_current_payloads("archaeological_context")
        )
        if profile_id is not None:
            hypotheses = tuple(item for item in hypotheses if item.profile_id == profile_id)
        return hypotheses

    def save_reference_profile(self, record: ReferenceProfileRecord) -> None:
        if self.get_reference_profile(record.id) is not None:
            raise ValueError("Reference profile already exists")
        for existing in self.list_reference_profiles():
            if existing.origin_fingerprint == record.origin_fingerprint:
                raise ValueError("Reference profile origin fingerprint already exists")
            if (
                existing.source_namespace == record.source_namespace
                and existing.source_record_id == record.source_record_id
            ):
                raise ValueError("Reference profile source record already exists")
        reference = record.reference
        if reference.observed_profile_id is not None:
            if self.get_profile_metadata(reference.observed_profile_id) is None:
                raise MissingGraphReferenceError(
                    "Reference profile must link to a catalogued accepted profile"
                )
        else:
            assert reference.profile is not None
            if reference.profile.unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
                raise ValueError("Imported reference profile requires a physical length unit")
        self._insert_revision(
            "reference_profile",
            record.id,
            record.id,
            None,
            1,
            record.schema_version,
            reference_profile_record_to_dict(record),
        )

    def get_reference_profile(self, reference_id: EntityId) -> ReferenceProfileRecord | None:
        payload = self._current_payload("reference_profile", reference_id)
        return None if payload is None else reference_profile_record_from_dict(payload)

    def list_reference_profiles(self) -> tuple[ReferenceProfileRecord, ...]:
        return tuple(
            reference_profile_record_from_dict(payload)
            for payload in self._list_current_payloads("reference_profile")
        )

    def save_external_record_link(self, link: ExternalRecordLink) -> None:
        if self.get_external_record_link(link.id) is not None:
            raise ValueError("External record link already exists")
        self._validate_library_owner(link.owner_id, link.owner_kind)
        duplicate = next(
            (
                item
                for item in self.list_external_record_links(link.owner_id)
                if item.system_id == link.system_id
                and item.record_id == link.record_id
                and item.role == link.role
            ),
            None,
        )
        if duplicate is not None:
            raise ValueError("External record link already exists for this owner and role")
        self._insert_revision(
            "external_record_link",
            link.id,
            link.id,
            link.owner_id,
            1,
            link.schema_version,
            external_record_link_to_dict(link),
        )

    def get_external_record_link(self, link_id: EntityId) -> ExternalRecordLink | None:
        payload = self._current_payload("external_record_link", link_id)
        return None if payload is None else external_record_link_from_dict(payload)

    def list_external_record_links(
        self, owner_id: EntityId | None = None
    ) -> tuple[ExternalRecordLink, ...]:
        links = tuple(
            external_record_link_from_dict(payload)
            for payload in self._list_current_payloads("external_record_link")
        )
        if owner_id is not None:
            links = tuple(link for link in links if link.owner_id == owner_id)
        return links

    def save_external_record_snapshot(self, snapshot: ExternalRecordSnapshot) -> None:
        if self.get_external_record_snapshot(snapshot.id) is not None:
            raise ValueError("External record snapshot already exists")
        if self.get_external_record_link(snapshot.link_id) is None:
            raise MissingGraphReferenceError("External record link does not exist")
        self._insert_revision(
            "external_record_snapshot",
            snapshot.id,
            snapshot.id,
            snapshot.link_id,
            1,
            snapshot.schema_version,
            external_record_snapshot_to_dict(snapshot),
        )

    def get_external_record_snapshot(self, snapshot_id: EntityId) -> ExternalRecordSnapshot | None:
        payload = self._current_payload("external_record_snapshot", snapshot_id)
        return None if payload is None else external_record_snapshot_from_dict(payload)

    def list_external_record_snapshots(
        self, link_id: EntityId
    ) -> tuple[ExternalRecordSnapshot, ...]:
        snapshots = tuple(
            external_record_snapshot_from_dict(payload)
            for payload in self._list_current_payloads("external_record_snapshot")
        )
        return tuple(snapshot for snapshot in snapshots if snapshot.link_id == link_id)

    def save_external_change_proposal(self, proposal: ExternalRecordChangeProposal) -> None:
        if self.get_external_change_proposal(proposal.id) is not None:
            raise ValueError("External record change proposal already exists")
        previous = self.get_external_record_snapshot(proposal.previous_snapshot_id)
        proposed = self.get_external_record_snapshot(proposal.proposed_snapshot_id)
        if (
            previous is None
            or proposed is None
            or previous.link_id != proposal.link_id
            or proposed.link_id != proposal.link_id
        ):
            raise MissingGraphReferenceError("Change proposal snapshots do not match its link")
        self._insert_revision(
            "external_change_proposal",
            proposal.id,
            proposal.id,
            proposal.link_id,
            1,
            proposal.schema_version,
            external_record_change_proposal_to_dict(proposal),
        )

    def get_external_change_proposal(
        self, proposal_id: EntityId
    ) -> ExternalRecordChangeProposal | None:
        payload = self._current_payload("external_change_proposal", proposal_id)
        return None if payload is None else external_record_change_proposal_from_dict(payload)

    def save_external_change_decision(self, decision: ExternalRecordChangeDecision) -> None:
        if self.get_external_change_decision(decision.proposal_id) is not None:
            raise ValueError("External record change proposal is already decided")
        if self.get_external_change_proposal(decision.proposal_id) is None:
            raise MissingGraphReferenceError("External record change proposal does not exist")
        self._insert_revision(
            "external_change_decision",
            decision.id,
            decision.id,
            decision.proposal_id,
            1,
            decision.schema_version,
            external_record_change_decision_to_dict(decision),
        )

    def get_external_change_decision(
        self, proposal_id: EntityId
    ) -> ExternalRecordChangeDecision | None:
        decisions = tuple(
            external_record_change_decision_from_dict(payload)
            for payload in self._list_current_payloads("external_change_decision")
        )
        return next(
            (decision for decision in decisions if decision.proposal_id == proposal_id),
            None,
        )

    def save_external_attributed_assertion(self, assertion: ExternalAttributedAssertion) -> None:
        snapshot = self.get_external_record_snapshot(assertion.snapshot_id)
        if snapshot is None:
            raise MissingGraphReferenceError("Attributed assertion snapshot does not exist")
        link = self.get_external_record_link(snapshot.link_id)
        if link is None or link.owner_id != assertion.owner_id:
            raise ValueError("Attributed assertion owner does not match its external link")
        available = {field.key: field for field in snapshot.fields}
        if any(available.get(field.key) != field for field in assertion.fields):
            raise ValueError("Attributed assertion must copy exact fields from its snapshot")
        self._insert_revision(
            "external_attributed_assertion",
            assertion.id,
            assertion.id,
            assertion.owner_id,
            1,
            assertion.schema_version,
            external_attributed_assertion_to_dict(assertion),
        )

    def list_external_attributed_assertions(
        self, owner_id: EntityId
    ) -> tuple[ExternalAttributedAssertion, ...]:
        assertions = tuple(
            external_attributed_assertion_from_dict(payload)
            for payload in self._list_current_payloads("external_attributed_assertion")
        )
        return tuple(assertion for assertion in assertions if assertion.owner_id == owner_id)

    def append_subject_revision(
        self,
        subject: SubjectRefRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        current = self.get_subject(subject.subject_id)
        self._validate_predecessor(current, expected_predecessor_id, "subject")
        self._insert_revision(
            "library_subject",
            subject.revision_id,
            subject.subject_id,
            None,
            subject.revision,
            subject.schema_version,
            subject_ref_revision_to_dict(subject),
        )

    def get_subject(self, subject_id: EntityId) -> SubjectRefRevision | None:
        payload = self._current_payload("library_subject", subject_id)
        return None if payload is None else subject_ref_revision_from_dict(payload)

    def list_subjects(self) -> tuple[SubjectRefRevision, ...]:
        return tuple(
            subject_ref_revision_from_dict(payload)
            for payload in self._list_current_payloads("library_subject")
        )

    def append_profile_subject_assignment(
        self,
        assignment: ProfileSubjectAssignmentRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        self._validate_library_owner(assignment.profile_id, assignment.profile_kind)
        if self.get_subject(assignment.subject_id) is None:
            raise MissingGraphReferenceError("Assigned subject does not exist")
        current = self.get_profile_subject_assignment(assignment.profile_id)
        self._validate_predecessor(current, expected_predecessor_id, "subject assignment")
        if current is not None and (
            current.assignment_id != assignment.assignment_id
            or current.profile_kind != assignment.profile_kind
        ):
            raise ValueError("Subject assignment revisions must preserve profile identity")
        self._insert_revision(
            "profile_subject_assignment",
            assignment.revision_id,
            assignment.assignment_id,
            assignment.profile_id,
            assignment.revision,
            assignment.schema_version,
            profile_subject_assignment_to_dict(assignment),
        )

    def get_profile_subject_assignment(
        self, profile_id: EntityId
    ) -> ProfileSubjectAssignmentRevision | None:
        return next(
            (
                assignment
                for assignment in self.list_profile_subject_assignments()
                if assignment.profile_id == profile_id
            ),
            None,
        )

    def list_profile_subject_assignments(
        self,
    ) -> tuple[ProfileSubjectAssignmentRevision, ...]:
        return tuple(
            profile_subject_assignment_from_dict(payload)
            for payload in self._list_current_payloads("profile_subject_assignment")
        )

    def save_profile_descriptor(self, descriptor: ProfileFeatureDescriptor) -> None:
        if self.get_profile_descriptor(descriptor.id) is not None:
            raise ValueError("Profile feature descriptor already exists")
        self._validate_library_owner(descriptor.profile_id, descriptor.profile_kind)
        if descriptor.profile_revision_id != descriptor.profile_id:
            raise ValueError("Current profile corpus uses immutable profile identity as revision")
        self._insert_revision(
            "profile_feature_descriptor",
            descriptor.id,
            descriptor.id,
            descriptor.profile_id,
            1,
            descriptor.schema_version,
            profile_feature_descriptor_to_dict(descriptor),
        )

    def get_profile_descriptor(self, descriptor_id: EntityId) -> ProfileFeatureDescriptor | None:
        payload = self._current_payload("profile_feature_descriptor", descriptor_id)
        return None if payload is None else profile_feature_descriptor_from_dict(payload)

    def list_profile_descriptors(
        self, profile_id: EntityId | None = None
    ) -> tuple[ProfileFeatureDescriptor, ...]:
        descriptors = tuple(
            profile_feature_descriptor_from_dict(payload)
            for payload in self._list_current_payloads("profile_feature_descriptor")
        )
        if profile_id is not None:
            descriptors = tuple(
                descriptor for descriptor in descriptors if descriptor.profile_id == profile_id
            )
        return descriptors

    def _validate_library_owner(self, owner_id: EntityId, owner_kind: LibraryOwnerKind) -> None:
        if owner_kind is LibraryOwnerKind.ACCEPTED_PROFILE:
            exists = self.get_profile_metadata(owner_id) is not None
        elif owner_kind is LibraryOwnerKind.REFERENCE_PROFILE:
            exists = self.get_reference_profile(owner_id) is not None
        else:
            exists = self.get_subject(owner_id) is not None
        if not exists:
            raise MissingGraphReferenceError("External record owner does not exist")

    @staticmethod
    def _validate_predecessor(
        current: object | None,
        expected_predecessor_id: EntityId | None,
        label: str,
    ) -> None:
        actual = None if current is None else current.revision_id  # type: ignore[attr-defined]
        if actual != expected_predecessor_id:
            raise RevisionConflictError(
                f"Expected {label} predecessor {expected_predecessor_id}, found {actual}"
            )

    def _insert_revision(
        self,
        kind: str,
        revision_id: EntityId,
        stable_id: EntityId,
        parent_id: EntityId | None,
        ordinal: int,
        schema_version: int,
        payload: Mapping[str, Any],
    ) -> None:
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO profile_library_entities(
                    entity_kind, revision_id, stable_id, parent_id,
                    ordinal, schema_version, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    kind,
                    str(revision_id),
                    str(stable_id),
                    None if parent_id is None else str(parent_id),
                    ordinal,
                    schema_version,
                    json.dumps(payload, sort_keys=True, separators=(",", ":")),
                ),
            )

    def _current_payload(self, kind: str, stable_id: EntityId) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM profile_library_entities
            WHERE entity_kind = ? AND stable_id = ?
            ORDER BY ordinal DESC LIMIT 1
            """,
            (kind, str(stable_id)),
        ).fetchone()
        return None if row is None else self._decode_payload(row[0], kind)

    def _list_current_payloads(self, kind: str) -> tuple[dict[str, Any], ...]:
        rows = self._connection.execute(
            """
            SELECT entity.payload_json
            FROM profile_library_entities AS entity
            WHERE entity.entity_kind = ?
              AND entity.ordinal = (
                  SELECT MAX(latest.ordinal)
                  FROM profile_library_entities AS latest
                  WHERE latest.entity_kind = entity.entity_kind
                    AND latest.stable_id = entity.stable_id
              )
            ORDER BY entity.stable_id
            """,
            (kind,),
        ).fetchall()
        return tuple(self._decode_payload(row[0], kind) for row in rows)

    def _core_payload(self, kind: str, entity_id: EntityId) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM profile_core_entities
            WHERE entity_kind = ? AND id = ?
            """,
            (kind, str(entity_id)),
        ).fetchone()
        return None if row is None else self._decode_payload(row[0], kind)

    @staticmethod
    def _decode_payload(raw_payload: object, kind: str) -> dict[str, Any]:
        payload = json.loads(str(raw_payload))
        if not isinstance(payload, dict):
            raise ValueError(f"Invalid persisted {kind} payload")
        return payload


class SQLiteSourceDocumentRepository(SQLiteProfileGraphRepository, SourceDocumentRepository):
    """Atomic source/page repository used by Source Workspace workflows."""

    def save(self, source: ExternalSource) -> None:
        SQLiteExternalSourceRepository(self._connection).save(source)

    def get(self, source_id: EntityId) -> ExternalSource | None:
        return SQLiteExternalSourceRepository(self._connection).get(source_id)

    def list_ids(self) -> tuple[EntityId, ...]:
        return SQLiteExternalSourceRepository(self._connection).list_ids()

    def save_source_with_pages(
        self,
        source: ExternalSource,
        pages: tuple[RasterPageReference, ...],
    ) -> None:
        if not pages:
            raise ValueError("Source registration requires selected pages")
        self._validate_pages(source, pages)
        payload = external_source_to_dict(source)
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with self._connection:
            self._connection.execute(
                "INSERT INTO external_sources(id, schema_version, payload_json) VALUES (?, ?, ?)",
                (str(source.id), source.schema_version, encoded),
            )
            for page in pages:
                self._insert(
                    "raster_page",
                    page.id,
                    page.schema_version,
                    raster_page_reference_to_dict(page),
                    parent_id=source.id,
                    ordinal=page.page_index + 1,
                )

    def add_pages(
        self,
        source_id: EntityId,
        pages: tuple[RasterPageReference, ...],
    ) -> None:
        source = self.get(source_id)
        if source is None:
            raise MissingGraphReferenceError("External source does not exist")
        self._validate_pages(source, pages)
        existing_indexes = {page.page_index for page in self.list_pages(source_id)}
        if existing_indexes & {page.page_index for page in pages}:
            raise ValueError("Selected source page is already registered")
        with self._connection:
            for page in pages:
                self._insert(
                    "raster_page",
                    page.id,
                    page.schema_version,
                    raster_page_reference_to_dict(page),
                    parent_id=source.id,
                    ordinal=page.page_index + 1,
                )

    def retire_region(
        self,
        region_id: EntityId,
        revision_id: EntityId,
        retired_at: datetime,
    ) -> None:
        revision = self.get_region_revision(revision_id)
        if revision is None or revision.region_id != region_id:
            raise MissingGraphReferenceError("Raster region revision does not exist")
        current = self.list_region_revisions(region_id)
        if not current or current[-1].revision_id != revision_id:
            raise RevisionConflictError("Only the current raster region revision can be retired")
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO retired_raster_regions(region_id, revision_id, retired_at)
                VALUES (?, ?, ?)
                """,
                (str(region_id), str(revision_id), retired_at.isoformat()),
            )

    def is_region_retired(self, region_id: EntityId) -> bool:
        row = self._connection.execute(
            "SELECT 1 FROM retired_raster_regions WHERE region_id = ?",
            (str(region_id),),
        ).fetchone()
        return row is not None

    def list_active_regions(self, page_id: EntityId) -> tuple[RasterRegionRevision, ...]:
        self._require_page(page_id)
        rows = self._connection.execute(
            """
            SELECT entity.payload_json
            FROM profile_core_entities AS entity
            JOIN (
                SELECT stable_id, MAX(ordinal) AS latest_ordinal
                FROM profile_core_entities
                WHERE entity_kind = 'raster_region' AND parent_id = ?
                GROUP BY stable_id
            ) AS latest
              ON latest.stable_id = entity.stable_id
             AND latest.latest_ordinal = entity.ordinal
            LEFT JOIN retired_raster_regions AS retired
              ON retired.region_id = entity.stable_id
            WHERE entity.entity_kind = 'raster_region'
              AND entity.parent_id = ?
              AND retired.region_id IS NULL
            ORDER BY entity.stable_id
            """,
            (str(page_id), str(page_id)),
        ).fetchall()
        return tuple(
            raster_region_revision_from_dict(
                self._decode_payload(row["payload_json"], "raster_region")
            )
            for row in rows
        )

    def list_current_axes(self, page_id: EntityId) -> tuple[RasterProfileAxisEvidence, ...]:
        self._require_page(page_id)
        rows = self._connection.execute(
            """
            SELECT entity.payload_json
            FROM profile_core_entities AS entity
            JOIN (
                SELECT stable_id, MAX(ordinal) AS latest_ordinal
                FROM profile_core_entities
                WHERE entity_kind = 'raster_axis' AND parent_id = ?
                GROUP BY stable_id
            ) AS latest
              ON latest.stable_id = entity.stable_id
             AND latest.latest_ordinal = entity.ordinal
            WHERE entity.entity_kind = 'raster_axis' AND entity.parent_id = ?
            ORDER BY entity.stable_id
            """,
            (str(page_id), str(page_id)),
        ).fetchall()
        return tuple(
            raster_profile_axis_evidence_from_dict(
                self._decode_payload(row["payload_json"], "raster_axis")
            )
            for row in rows
        )

    def list_current_calibrations(self, page_id: EntityId) -> tuple[CalibrationRevision, ...]:
        self._require_page(page_id)
        rows = self._connection.execute(
            """
            SELECT entity.payload_json
            FROM profile_core_entities AS entity
            JOIN (
                SELECT stable_id, MAX(ordinal) AS latest_ordinal
                FROM profile_core_entities
                WHERE entity_kind = 'calibration' AND parent_id = ?
                GROUP BY stable_id
            ) AS latest
              ON latest.stable_id = entity.stable_id
             AND latest.latest_ordinal = entity.ordinal
            WHERE entity.entity_kind = 'calibration' AND entity.parent_id = ?
            ORDER BY entity.stable_id
            """,
            (str(page_id), str(page_id)),
        ).fetchall()
        return tuple(
            calibration_revision_from_dict(self._decode_payload(row["payload_json"], "calibration"))
            for row in rows
        )

    def region_dependency_counts(self, region_id: EntityId) -> Mapping[str, int]:
        """Summarise retained graph nodes that reference one logical ROI."""

        rows = self._connection.execute(
            """
            SELECT entity_kind, id, stable_id, parent_id, payload_json
            FROM profile_core_entities
            WHERE entity_kind IN (
                'raster_axis', 'calibration', 'raster_evidence', 'digitisation_run',
                'raster_candidate', 'review_decision', 'observed_profile',
                'manual_edit_history'
            )
            """
        ).fetchall()
        records = tuple(
            (
                str(row["entity_kind"]),
                str(row["id"]),
                None if row["stable_id"] is None else str(row["stable_id"]),
                None if row["parent_id"] is None else str(row["parent_id"]),
                self._decode_payload(row["payload_json"], str(row["entity_kind"])),
            )
            for row in rows
        )
        target = str(region_id)
        axis_ids = {
            stable_id
            for kind, _entity_id, stable_id, _parent_id, payload in records
            if kind == "raster_axis" and payload.get("profile_region_id") == target
        }
        calibration_ids = {
            stable_id
            for kind, _entity_id, stable_id, _parent_id, payload in records
            if kind == "calibration" and payload.get("scale_region_id") == target
        }
        evidence_ids = {
            entity_id
            for kind, entity_id, _stable_id, _parent_id, payload in records
            if kind == "raster_evidence"
            and target in {payload.get("profile_region_id"), payload.get("scale_region_id")}
        }
        run_ids = {
            entity_id
            for kind, entity_id, _stable_id, parent_id, _payload in records
            if kind == "digitisation_run" and parent_id in evidence_ids
        }
        candidate_ids = {
            entity_id
            for kind, entity_id, _stable_id, parent_id, _payload in records
            if kind == "raster_candidate" and parent_id in run_ids
        }

        def dependent_count(kind: str) -> int:
            return sum(
                1
                for item_kind, _entity_id, _stable_id, parent_id, _payload in records
                if item_kind == kind and parent_id in candidate_ids
            )

        return {
            "axes": len({identity for identity in axis_ids if identity is not None}),
            "calibrations": len({identity for identity in calibration_ids if identity is not None}),
            "evidence": len(evidence_ids),
            "runs": len(run_ids),
            "candidates": len(candidate_ids),
            "reviews": dependent_count("review_decision"),
            "accepted_profiles": dependent_count("observed_profile"),
            "manual_histories": dependent_count("manual_edit_history"),
        }

    def calibration_dependency_counts(self, calibration_id: EntityId) -> Mapping[str, int]:
        """Summarise immutable descendants of one logical calibration."""

        rows = self._connection.execute(
            """
            SELECT entity_kind, id, parent_id, payload_json
            FROM profile_core_entities
            WHERE entity_kind IN (
                'raster_evidence', 'digitisation_run', 'raster_candidate',
                'review_decision', 'observed_profile', 'manual_edit_history'
            )
            """
        ).fetchall()
        records = tuple(
            (
                str(row["entity_kind"]),
                str(row["id"]),
                None if row["parent_id"] is None else str(row["parent_id"]),
                self._decode_payload(row["payload_json"], str(row["entity_kind"])),
            )
            for row in rows
        )
        target = str(calibration_id)
        evidence_ids = {
            entity_id
            for kind, entity_id, _parent_id, payload in records
            if kind == "raster_evidence" and payload.get("calibration_id") == target
        }
        run_ids = {
            entity_id
            for kind, entity_id, parent_id, _payload in records
            if kind == "digitisation_run" and parent_id in evidence_ids
        }
        candidate_ids = {
            entity_id
            for kind, entity_id, parent_id, _payload in records
            if kind == "raster_candidate" and parent_id in run_ids
        }

        def dependent_count(kind: str) -> int:
            return sum(
                1
                for item_kind, _entity_id, parent_id, _payload in records
                if item_kind == kind and parent_id in candidate_ids
            )

        profile_region_ids = {
            payload.get("profile_region_id")
            for kind, _entity_id, _parent_id, payload in records
            if kind == "raster_evidence"
            and payload.get("calibration_id") == target
            and payload.get("profile_region_id") is not None
        }
        return {
            "profile_regions": len(profile_region_ids),
            "evidence": len(evidence_ids),
            "runs": len(run_ids),
            "candidates": len(candidate_ids),
            "reviews": dependent_count("review_decision"),
            "accepted_profiles": dependent_count("observed_profile"),
            "manual_histories": dependent_count("manual_edit_history"),
        }

    @staticmethod
    def _validate_pages(
        source: ExternalSource,
        pages: tuple[RasterPageReference, ...],
    ) -> None:
        indexes = tuple(page.page_index for page in pages)
        if len(indexes) != len(set(indexes)):
            raise ValueError("Selected source page indexes must be unique")
        for page in pages:
            if page.source_id != source.id:
                raise ValueError("Raster page must reference the registered source")
            if not source.fingerprint.matches_content(page.source_fingerprint):
                raise ValueError("Raster page fingerprint must match the registered source")


class SQLiteProfileRetrievalRepository(ProfileRetrievalRepository):
    """Profile-matching request, attempt and ranked-candidate persistence."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def save_retrieval_request(self, request: ProfileRetrievalRequest) -> None:
        if self.get_retrieval_request(request.id) is not None:
            raise ValueError("Profile retrieval request already exists")
        existing = self.get_retrieval_request_by_key(request.idempotency_key)
        if existing is not None:
            raise ValueError("Profile retrieval idempotency key already exists")
        library = SQLiteProfileLibraryRepository(self._connection)
        eligibility_mode = next(
            (item.value for item in request.parameters if item.name == "eligibility_mode"),
            "accepted_only",
        )
        if eligibility_mode == "research_raw_explicit":
            if library.get_observed_profile(request.target_profile_id) is None:
                raise MissingGraphReferenceError(
                    "Explicit research retrieval target must be an observed raw profile"
                )
        elif eligibility_mode == "accepted_only":
            if library.get_profile_metadata(request.target_profile_id) is None:
                raise MissingGraphReferenceError(
                    "Baseline retrieval target must be a catalogued accepted profile"
                )
        else:
            raise ValueError("Unsupported profile retrieval eligibility mode")
        descriptor = library.get_profile_descriptor(request.target_descriptor_id)
        if descriptor is None or (
            descriptor.profile_id != request.target_profile_id
            or descriptor.descriptor_name != request.descriptor_name
            or descriptor.descriptor_version != request.descriptor_version
        ):
            raise ValueError("Retrieval target descriptor does not match its frozen request")
        self._insert(
            "retrieval_request",
            request.id,
            request.id,
            request.target_profile_id,
            1,
            request.schema_version,
            profile_retrieval_request_to_dict(request),
        )

    def get_retrieval_request(self, request_id: EntityId) -> ProfileRetrievalRequest | None:
        payload = self._current_payload("retrieval_request", request_id)
        return None if payload is None else profile_retrieval_request_from_dict(payload)

    def get_retrieval_request_by_key(self, idempotency_key: str) -> ProfileRetrievalRequest | None:
        return next(
            (
                profile_retrieval_request_from_dict(payload)
                for payload in self._list_current_payloads("retrieval_request")
                if payload.get("idempotency_key") == idempotency_key
            ),
            None,
        )

    def append_retrieval_attempt(
        self,
        attempt: ProfileRetrievalAttempt,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        if self.get_retrieval_request(attempt.request_id) is None:
            raise MissingGraphReferenceError("Profile retrieval request does not exist")
        current = self.get_retrieval_attempt(attempt.id)
        actual = None if current is None else current.revision_id
        if actual != expected_predecessor_id:
            raise RevisionConflictError(
                f"Expected retrieval attempt predecessor {expected_predecessor_id}, found {actual}"
            )
        self._validate_attempt_transition(current, attempt)
        self._insert(
            "retrieval_attempt",
            attempt.revision_id,
            attempt.id,
            attempt.request_id,
            attempt.revision,
            attempt.schema_version,
            profile_retrieval_attempt_to_dict(attempt),
        )

    def get_retrieval_attempt(self, attempt_id: EntityId) -> ProfileRetrievalAttempt | None:
        payload = self._current_payload("retrieval_attempt", attempt_id)
        return None if payload is None else profile_retrieval_attempt_from_dict(payload)

    def get_retrieval_attempt_for_request(
        self, request_id: EntityId
    ) -> ProfileRetrievalAttempt | None:
        attempts = tuple(
            attempt
            for attempt in (
                profile_retrieval_attempt_from_dict(payload)
                for payload in self._list_current_payloads("retrieval_attempt")
            )
            if attempt.request_id == request_id
        )
        return max(
            attempts,
            key=lambda item: (item.started_at, str(item.id)),
            default=None,
        )

    def list_retrieval_attempts(self) -> tuple[ProfileRetrievalAttempt, ...]:
        return tuple(
            sorted(
                (
                    profile_retrieval_attempt_from_dict(payload)
                    for payload in self._list_current_payloads("retrieval_attempt")
                ),
                key=lambda item: (item.started_at, str(item.id)),
            )
        )

    def complete_retrieval(
        self,
        attempt: ProfileRetrievalAttempt,
        candidates: tuple[ProfileRetrievalCandidate, ...],
        expected_predecessor_id: EntityId,
    ) -> None:
        current = self.get_retrieval_attempt(attempt.id)
        if current is None or current.revision_id != expected_predecessor_id:
            raise RevisionConflictError("Retrieval completion predecessor changed")
        self._validate_attempt_transition(current, attempt)
        if attempt.status not in {
            RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES,
            RetrievalAttemptStatus.COMPLETED_NO_CANDIDATES,
        }:
            raise ValueError("Atomic retrieval completion requires a completed status")
        if attempt.candidate_ids != tuple(candidate.id for candidate in candidates):
            raise ValueError("Retrieval completion candidate identities do not agree")
        if tuple(candidate.rank for candidate in candidates) != tuple(
            range(1, len(candidates) + 1)
        ):
            raise ValueError("Retrieval candidate ranks must be contiguous")
        library = SQLiteProfileLibraryRepository(self._connection)
        for candidate in candidates:
            if candidate.attempt_id != attempt.id:
                raise ValueError("Retrieval candidate belongs to another attempt")
            reference = library.get_reference_profile(candidate.reference_profile_id)
            descriptor = library.get_profile_descriptor(candidate.reference_descriptor_id)
            if reference is None or descriptor is None or descriptor.profile_id != reference.id:
                raise MissingGraphReferenceError(
                    "Retrieval candidate reference or descriptor does not exist"
                )
        with self._connection:
            for candidate in candidates:
                self._insert_raw(
                    "retrieval_candidate",
                    candidate.id,
                    candidate.id,
                    candidate.attempt_id,
                    1,
                    candidate.schema_version,
                    profile_retrieval_candidate_to_dict(candidate),
                )
            self._insert_raw(
                "retrieval_attempt",
                attempt.revision_id,
                attempt.id,
                attempt.request_id,
                attempt.revision,
                attempt.schema_version,
                profile_retrieval_attempt_to_dict(attempt),
            )

    def list_retrieval_candidates(
        self, attempt_id: EntityId
    ) -> tuple[ProfileRetrievalCandidate, ...]:
        candidates = tuple(
            profile_retrieval_candidate_from_dict(payload)
            for payload in self._list_current_payloads("retrieval_candidate")
            if payload.get("attempt_id") == str(attempt_id)
        )
        return tuple(sorted(candidates, key=lambda item: item.rank))

    def get_retrieval_candidate(self, candidate_id: EntityId) -> ProfileRetrievalCandidate | None:
        payload = self._current_payload("retrieval_candidate", candidate_id)
        return None if payload is None else profile_retrieval_candidate_from_dict(payload)

    def get_profile_descriptor(self, descriptor_id: EntityId) -> ProfileFeatureDescriptor | None:
        return SQLiteProfileLibraryRepository(self._connection).get_profile_descriptor(
            descriptor_id
        )

    def list_profile_descriptors(
        self, profile_id: EntityId | None = None
    ) -> tuple[ProfileFeatureDescriptor, ...]:
        return SQLiteProfileLibraryRepository(self._connection).list_profile_descriptors(profile_id)

    def save_profile_descriptor(self, descriptor: ProfileFeatureDescriptor) -> None:
        SQLiteProfileLibraryRepository(self._connection).save_profile_descriptor(descriptor)

    def get_profile_metadata(self, profile_id: EntityId) -> LibraryProfileMetadata | None:
        return SQLiteProfileLibraryRepository(self._connection).get_profile_metadata(profile_id)

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None:
        return SQLiteProfileLibraryRepository(self._connection).get_observed_profile(profile_id)

    def list_context_hypotheses(
        self, profile_id: EntityId | None = None
    ) -> tuple[ArchaeologicalContextHypothesis, ...]:
        return SQLiteProfileLibraryRepository(self._connection).list_context_hypotheses(profile_id)

    @staticmethod
    def _validate_attempt_transition(
        current: ProfileRetrievalAttempt | None,
        proposed: ProfileRetrievalAttempt,
    ) -> None:
        if current is None:
            if proposed.revision != 1 or proposed.status is not RetrievalAttemptStatus.QUEUED:
                raise ValueError("A retrieval attempt must start in queued state")
            return
        if current.status.terminal:
            raise ValueError("A terminal retrieval attempt cannot be revised")
        allowed = {
            RetrievalAttemptStatus.QUEUED: {
                RetrievalAttemptStatus.RUNNING,
                RetrievalAttemptStatus.CANCELLED,
                RetrievalAttemptStatus.INTERRUPTED,
            },
            RetrievalAttemptStatus.RUNNING: {
                RetrievalAttemptStatus.COMPLETED_WITH_CANDIDATES,
                RetrievalAttemptStatus.COMPLETED_NO_CANDIDATES,
                RetrievalAttemptStatus.FAILED,
                RetrievalAttemptStatus.CANCELLED,
                RetrievalAttemptStatus.INTERRUPTED,
            },
        }
        if proposed.status not in allowed[current.status]:
            raise ValueError(f"Invalid retrieval transition: {current.status} -> {proposed.status}")
        if (
            proposed.id != current.id
            or proposed.request_id != current.request_id
            or proposed.started_at != current.started_at
            or proposed.correlation_id != current.correlation_id
        ):
            raise ValueError("Retrieval attempt revisions must preserve frozen identity")

    def _insert(
        self,
        kind: str,
        revision_id: EntityId,
        stable_id: EntityId,
        parent_id: EntityId | None,
        ordinal: int,
        schema_version: int,
        payload: Mapping[str, Any],
    ) -> None:
        with self._connection:
            self._insert_raw(
                kind,
                revision_id,
                stable_id,
                parent_id,
                ordinal,
                schema_version,
                payload,
            )

    def _insert_raw(
        self,
        kind: str,
        revision_id: EntityId,
        stable_id: EntityId,
        parent_id: EntityId | None,
        ordinal: int,
        schema_version: int,
        payload: Mapping[str, Any],
    ) -> None:
        self._connection.execute(
            """
            INSERT INTO profile_matching_entities(
                entity_kind, revision_id, stable_id, parent_id,
                ordinal, schema_version, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                kind,
                str(revision_id),
                str(stable_id),
                None if parent_id is None else str(parent_id),
                ordinal,
                schema_version,
                json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            ),
        )

    def _current_payload(self, kind: str, stable_id: EntityId) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM profile_matching_entities
            WHERE entity_kind = ? AND stable_id = ?
            ORDER BY ordinal DESC LIMIT 1
            """,
            (kind, str(stable_id)),
        ).fetchone()
        return None if row is None else self._decode_payload(row[0], kind)

    def _list_current_payloads(self, kind: str) -> tuple[dict[str, Any], ...]:
        rows = self._connection.execute(
            """
            SELECT entity.payload_json
            FROM profile_matching_entities AS entity
            WHERE entity.entity_kind = ?
              AND entity.ordinal = (
                  SELECT MAX(latest.ordinal)
                  FROM profile_matching_entities AS latest
                  WHERE latest.entity_kind = entity.entity_kind
                    AND latest.stable_id = entity.stable_id
              )
            ORDER BY entity.stable_id
            """,
            (kind,),
        ).fetchall()
        return tuple(self._decode_payload(row[0], kind) for row in rows)

    @staticmethod
    def _decode_payload(value: object, kind: str) -> dict[str, Any]:
        try:
            payload = json.loads(str(value))
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError(f"Invalid {kind} JSON payload") from error
        if not isinstance(payload, dict):
            raise ValueError(f"{kind} payload must be a JSON object")
        return payload


class SQLiteProfileFitRepository(SQLiteProfileRetrievalRepository, ProfileMatchRepository):
    """Exact-fit persistence in the versioned profile-matching entity store."""

    def save_fit_request(self, request: ProfileFitRequest) -> None:
        if self.get_fit_request(request.id) is not None:
            raise ValueError("Profile fit request already exists")
        if self.get_fit_request_by_key(request.idempotency_key) is not None:
            raise ValueError("Profile fit idempotency key already exists")
        candidate = self.get_retrieval_candidate(request.retrieval_candidate_id)
        if candidate is None:
            raise MissingGraphReferenceError("Retrieval candidate does not exist")
        retrieval_attempt = self.get_retrieval_attempt(candidate.attempt_id)
        if retrieval_attempt is None:
            raise MissingGraphReferenceError("Retrieval attempt does not exist")
        retrieval_request = self.get_retrieval_request(retrieval_attempt.request_id)
        if retrieval_request is None:
            raise MissingGraphReferenceError("Retrieval request does not exist")
        if (
            retrieval_request.target_profile_id != request.target_profile_id
            or candidate.reference_profile_id != request.reference_profile_id
            or candidate.reference_revision_id != request.reference_profile_revision_id
        ):
            raise ValueError("Fit request does not agree with its retrieval candidate")
        self._insert(
            "fit_request",
            request.id,
            request.id,
            request.retrieval_candidate_id,
            1,
            request.schema_version,
            profile_fit_request_to_dict(request),
        )

    def get_fit_request(self, request_id: EntityId) -> ProfileFitRequest | None:
        payload = self._current_payload("fit_request", request_id)
        return None if payload is None else profile_fit_request_from_dict(payload)

    def get_fit_request_by_key(self, idempotency_key: str) -> ProfileFitRequest | None:
        return next(
            (
                profile_fit_request_from_dict(payload)
                for payload in self._list_current_payloads("fit_request")
                if payload.get("idempotency_key") == idempotency_key
            ),
            None,
        )

    def append_fit_attempt(
        self,
        attempt: ProfileFitAttempt,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        if self.get_fit_request(attempt.request_id) is None:
            raise MissingGraphReferenceError("Profile fit request does not exist")
        current = self.get_fit_attempt(attempt.id)
        actual = None if current is None else current.revision_id
        if actual != expected_predecessor_id:
            raise RevisionConflictError(
                f"Expected fit attempt predecessor {expected_predecessor_id}, found {actual}"
            )
        self._validate_fit_transition(current, attempt)
        self._insert(
            "fit_attempt",
            attempt.revision_id,
            attempt.id,
            attempt.request_id,
            attempt.revision,
            attempt.schema_version,
            profile_fit_attempt_to_dict(attempt),
        )

    def get_fit_attempt(self, attempt_id: EntityId) -> ProfileFitAttempt | None:
        payload = self._current_payload("fit_attempt", attempt_id)
        return None if payload is None else profile_fit_attempt_from_dict(payload)

    def get_fit_attempt_for_request(self, request_id: EntityId) -> ProfileFitAttempt | None:
        row = self._connection.execute(
            """
            SELECT entity.payload_json
            FROM profile_matching_entities AS entity
            WHERE entity.entity_kind = 'fit_attempt'
              AND entity.parent_id = ?
              AND entity.ordinal = (
                  SELECT MAX(latest.ordinal)
                  FROM profile_matching_entities AS latest
                  WHERE latest.entity_kind = entity.entity_kind
                    AND latest.stable_id = entity.stable_id
              )
            ORDER BY entity.rowid DESC
            LIMIT 1
            """,
            (str(request_id),),
        ).fetchone()
        if row is None:
            return None
        return profile_fit_attempt_from_dict(
            self._decode_payload(row["payload_json"], "fit_attempt")
        )

    def list_fit_attempts(self) -> tuple[ProfileFitAttempt, ...]:
        return tuple(
            sorted(
                (
                    profile_fit_attempt_from_dict(payload)
                    for payload in self._list_current_payloads("fit_attempt")
                ),
                key=lambda item: (item.started_at, str(item.id)),
            )
        )

    def complete_fit(
        self,
        attempt: ProfileFitAttempt,
        alternatives: tuple[ProfileFitAlternative, ...],
        expected_predecessor_id: EntityId,
    ) -> None:
        current = self.get_fit_attempt(attempt.id)
        if current is None or current.revision_id != expected_predecessor_id:
            raise RevisionConflictError("Fit completion predecessor changed")
        self._validate_fit_transition(current, attempt)
        if attempt.status not in {
            FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES,
            FitAttemptStatus.COMPLETED_NO_FIT,
        }:
            raise ValueError("Atomic fit completion requires a completed status")
        if attempt.alternative_ids != tuple(item.id for item in alternatives):
            raise ValueError("Fit completion alternative identities do not agree")
        if tuple(item.rank for item in alternatives) != tuple(range(1, len(alternatives) + 1)):
            raise ValueError("Fit alternative ranks must be contiguous")
        request = self.get_fit_request(attempt.request_id)
        if request is None:
            raise MissingGraphReferenceError("Profile fit request does not exist")
        expected_channels = (
            {ResidualChannel.PROFILE_CURVE}
            if request.surface_policy is ProfileSurfacePolicy.PROFILE_CURVE
            else {ResidualChannel.OUTER, ResidualChannel.INNER}
        )
        for alternative in alternatives:
            channels = {metric.channel for metric in alternative.metrics}
            component_names = {item.name for item in alternative.score_components}
            if alternative.attempt_id != attempt.id:
                raise ValueError("Fit alternative belongs to another attempt")
            if not expected_channels.issubset(channels):
                raise ValueError("Fit alternative does not satisfy the surface policy")
            if (
                request.surface_policy is ProfileSurfacePolicy.PROFILE_CURVE
                and channels != expected_channels
            ):
                raise ValueError("Curve fitting cannot expose material-section channels")
            if ResidualChannel.THICKNESS in channels and not {
                "thickness_continuity",
                "thickness_gradient",
            }.issubset(component_names):
                raise ValueError(
                    "Thickness fits require separate continuity and gradient score components"
                )
        with self._connection:
            for alternative in alternatives:
                self._insert_raw(
                    "fit_alternative",
                    alternative.id,
                    alternative.id,
                    alternative.attempt_id,
                    1,
                    alternative.schema_version,
                    profile_fit_alternative_to_dict(alternative),
                )
            self._insert_raw(
                "fit_attempt",
                attempt.revision_id,
                attempt.id,
                attempt.request_id,
                attempt.revision,
                attempt.schema_version,
                profile_fit_attempt_to_dict(attempt),
            )

    def list_fit_alternatives(self, attempt_id: EntityId) -> tuple[ProfileFitAlternative, ...]:
        values = tuple(
            profile_fit_alternative_from_dict(payload)
            for payload in self._list_current_payloads("fit_alternative")
            if payload.get("attempt_id") == str(attempt_id)
        )
        return tuple(sorted(values, key=lambda item: item.rank))

    def get_fit_alternative(self, alternative_id: EntityId) -> ProfileFitAlternative | None:
        payload = self._current_payload("fit_alternative", alternative_id)
        return None if payload is None else profile_fit_alternative_from_dict(payload)

    def append_pair_review(
        self,
        review: ProfilePairReview,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        if self.get_fit_alternative(review.fit_alternative_id) is None:
            raise MissingGraphReferenceError("Fit alternative does not exist")
        current = self.get_pair_review(review.id)
        actual = None if current is None else current.revision_id
        if actual != expected_predecessor_id:
            raise RevisionConflictError(
                f"Expected pair review predecessor {expected_predecessor_id}, found {actual}"
            )
        if current is None:
            if review.revision != 1:
                raise ValueError("A pair review must begin with revision 1")
        elif (
            review.revision != current.revision + 1
            or review.fit_alternative_id != current.fit_alternative_id
        ):
            raise ValueError("Pair review revisions must preserve their fit alternative")
        self._insert(
            "pair_review",
            review.revision_id,
            review.id,
            review.fit_alternative_id,
            review.revision,
            review.schema_version,
            profile_pair_review_to_dict(review),
        )

    def get_pair_review(self, review_id: EntityId) -> ProfilePairReview | None:
        payload = self._current_payload("pair_review", review_id)
        return None if payload is None else profile_pair_review_from_dict(payload)

    def get_pair_review_revision(self, revision_id: EntityId) -> ProfilePairReview | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM profile_matching_entities
            WHERE entity_kind = 'pair_review' AND revision_id = ?
            """,
            (str(revision_id),),
        ).fetchone()
        return (
            None
            if row is None
            else profile_pair_review_from_dict(
                self._decode_payload(row["payload_json"], "pair_review")
            )
        )

    def get_pair_review_for_alternative(self, alternative_id: EntityId) -> ProfilePairReview | None:
        reviews = tuple(
            profile_pair_review_from_dict(payload)
            for payload in self._list_current_payloads("pair_review")
            if payload.get("fit_alternative_id") == str(alternative_id)
        )
        if len(reviews) > 1:
            raise ValueError("A fit alternative has multiple pair review identities")
        return None if not reviews else reviews[0]

    def save_match_hypothesis(self, hypothesis: ProfileMatchHypothesis) -> None:
        if self.get_match_hypothesis(hypothesis.id) is not None:
            raise ValueError("Profile match hypothesis already exists")
        if self.get_match_hypothesis_by_key(hypothesis.idempotency_key) is not None:
            raise ValueError("Profile match hypothesis idempotency key already exists")
        alternative = self.get_fit_alternative(hypothesis.fit_alternative_id)
        review = self.get_pair_review_revision(hypothesis.review_revision_id)
        if alternative is None or review is None:
            raise MissingGraphReferenceError("Match hypothesis fit or review does not exist")
        if (
            review.fit_alternative_id != alternative.id
            or hypothesis.metrics != alternative.metrics
            or hypothesis.transform != alternative.transform
        ):
            raise ValueError("Match hypothesis does not preserve its reviewed fit")
        self._insert(
            "match_hypothesis",
            hypothesis.id,
            hypothesis.id,
            hypothesis.fit_alternative_id,
            1,
            hypothesis.schema_version,
            profile_match_hypothesis_to_dict(hypothesis),
        )

    def get_match_hypothesis(self, hypothesis_id: EntityId) -> ProfileMatchHypothesis | None:
        payload = self._current_payload("match_hypothesis", hypothesis_id)
        return None if payload is None else profile_match_hypothesis_from_dict(payload)

    def get_match_hypothesis_by_key(self, idempotency_key: str) -> ProfileMatchHypothesis | None:
        return next(
            (
                profile_match_hypothesis_from_dict(payload)
                for payload in self._list_current_payloads("match_hypothesis")
                if payload.get("idempotency_key") == idempotency_key
            ),
            None,
        )

    def list_match_hypotheses(
        self, fit_alternative_id: EntityId | None = None
    ) -> tuple[ProfileMatchHypothesis, ...]:
        values = tuple(
            profile_match_hypothesis_from_dict(payload)
            for payload in self._list_current_payloads("match_hypothesis")
        )
        if fit_alternative_id is not None:
            values = tuple(
                value for value in values if value.fit_alternative_id == fit_alternative_id
            )
        return tuple(sorted(values, key=lambda item: (item.created_at, str(item.id))))

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None:
        return SQLiteProfileLibraryRepository(self._connection).get_observed_profile(profile_id)

    def get_reference_profile(self, reference_id: EntityId) -> ReferenceProfileRecord | None:
        return SQLiteProfileLibraryRepository(self._connection).get_reference_profile(reference_id)

    @staticmethod
    def _validate_fit_transition(
        current: ProfileFitAttempt | None,
        proposed: ProfileFitAttempt,
    ) -> None:
        if current is None:
            if proposed.revision != 1 or proposed.status is not FitAttemptStatus.QUEUED:
                raise ValueError("A fit attempt must start in queued state")
            return
        if current.status.terminal:
            raise ValueError("A terminal fit attempt cannot be revised")
        allowed = {
            FitAttemptStatus.QUEUED: {
                FitAttemptStatus.RUNNING,
                FitAttemptStatus.CANCELLED,
                FitAttemptStatus.INTERRUPTED,
            },
            FitAttemptStatus.RUNNING: {
                FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES,
                FitAttemptStatus.COMPLETED_NO_FIT,
                FitAttemptStatus.FAILED,
                FitAttemptStatus.CANCELLED,
                FitAttemptStatus.INTERRUPTED,
            },
        }
        if proposed.status not in allowed[current.status]:
            raise ValueError(f"Invalid fit transition: {current.status} -> {proposed.status}")
        if (
            proposed.id != current.id
            or proposed.request_id != current.request_id
            or proposed.started_at != current.started_at
            or proposed.correlation_id != current.correlation_id
        ):
            raise ValueError("Fit attempt revisions must preserve frozen identity")


class SQLiteCombinedProfileMatchingRepository(
    SQLiteProfileFitRepository,
    CombinedProfileMatchingRepository,
):
    """Persistence for combined-profile groups, placements and per-part fits."""

    def save_placement_constraint(self, snapshot: PlacementConstraintSnapshot) -> None:
        if self.get_placement_constraint(snapshot.id) is not None:
            raise ValueError("Placement constraint snapshot already exists")
        self._insert(
            "placement_constraint",
            snapshot.id,
            snapshot.id,
            None,
            1,
            snapshot.schema_version,
            placement_constraint_to_dict(snapshot),
        )

    def get_placement_constraint(self, snapshot_id: EntityId) -> PlacementConstraintSnapshot | None:
        payload = self._current_payload("placement_constraint", snapshot_id)
        return None if payload is None else placement_constraint_from_dict(payload)

    def save_combined_group(self, request: CombinedProfileGroupRequest) -> None:
        if self.get_combined_group(request.id) is not None:
            raise ValueError("Combined profile group already exists")
        if self.get_combined_group_by_key(request.idempotency_key) is not None:
            raise ValueError("Combined group idempotency key already exists")
        self._insert(
            "combined_group",
            request.id,
            request.id,
            None,
            1,
            request.schema_version,
            combined_profile_group_to_dict(request),
        )

    def get_combined_group(self, request_id: EntityId) -> CombinedProfileGroupRequest | None:
        payload = self._current_payload("combined_group", request_id)
        return None if payload is None else combined_profile_group_from_dict(payload)

    def get_combined_group_by_key(self, idempotency_key: str) -> CombinedProfileGroupRequest | None:
        return next(
            (
                combined_profile_group_from_dict(payload)
                for payload in self._list_current_payloads("combined_group")
                if payload.get("idempotency_key") == idempotency_key
            ),
            None,
        )

    def save_placement_alternative(self, alternative: ProfilePlacementAlternative) -> None:
        group = self.get_combined_group(alternative.group_request_id)
        if group is None:
            raise MissingGraphReferenceError("Combined profile group does not exist")
        expected = {item.profile_revision_id for item in group.inputs}
        actual = {item.profile_revision_id for item in alternative.placements}
        if actual != expected:
            raise ValueError("Placement inputs do not match the frozen group")
        self._insert(
            "placement_alternative",
            alternative.id,
            alternative.id,
            group.id,
            1,
            alternative.schema_version,
            profile_placement_alternative_to_dict(alternative),
        )

    def get_placement_alternative(
        self, alternative_id: EntityId
    ) -> ProfilePlacementAlternative | None:
        payload = self._current_payload("placement_alternative", alternative_id)
        return None if payload is None else profile_placement_alternative_from_dict(payload)

    def list_placement_alternatives(
        self, group_request_id: EntityId
    ) -> tuple[ProfilePlacementAlternative, ...]:
        values = tuple(
            profile_placement_alternative_from_dict(payload)
            for payload in self._list_current_payloads("placement_alternative")
            if payload.get("group_request_id") == str(group_request_id)
        )
        return tuple(sorted(values, key=lambda item: (item.created_at, str(item.id))))

    def save_combined_fit(self, result: CombinedProfileFitResult) -> None:
        placement = self.get_placement_alternative(result.placement_alternative_id)
        if placement is None:
            raise MissingGraphReferenceError("Profile placement alternative does not exist")
        expected = {item.profile_revision_id for item in placement.placements}
        actual = {item.profile_revision_id for item in result.part_fits}
        if actual != expected:
            raise ValueError("Combined fit inputs do not match the placement")
        self._insert(
            "combined_fit",
            result.id,
            result.id,
            placement.id,
            1,
            result.schema_version,
            combined_profile_fit_to_dict(result),
        )

    def get_combined_fit(self, result_id: EntityId) -> CombinedProfileFitResult | None:
        payload = self._current_payload("combined_fit", result_id)
        return None if payload is None else combined_profile_fit_from_dict(payload)

    def list_combined_fits(
        self, placement_alternative_id: EntityId
    ) -> tuple[CombinedProfileFitResult, ...]:
        values = tuple(
            combined_profile_fit_from_dict(payload)
            for payload in self._list_current_payloads("combined_fit")
            if payload.get("placement_alternative_id") == str(placement_alternative_id)
        )
        return tuple(sorted(values, key=lambda item: (item.created_at, str(item.id))))

    def append_combined_pair_review(
        self,
        review: CombinedProfilePairReview,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        if self.get_combined_fit(review.combined_fit_result_id) is None:
            raise MissingGraphReferenceError("Combined fit result does not exist")
        current = self.get_combined_pair_review(review.id)
        actual = None if current is None else current.revision_id
        if actual != expected_predecessor_id:
            raise RevisionConflictError(
                f"Expected combined review predecessor {expected_predecessor_id}, found {actual}"
            )
        if current is None:
            if review.revision != 1:
                raise ValueError("A combined pair review must begin with revision 1")
        elif (
            review.revision != current.revision + 1
            or review.combined_fit_result_id != current.combined_fit_result_id
        ):
            raise ValueError("Combined review revisions must preserve their fit result")
        self._insert(
            "combined_pair_review",
            review.revision_id,
            review.id,
            review.combined_fit_result_id,
            review.revision,
            review.schema_version,
            combined_profile_pair_review_to_dict(review),
        )

    def get_combined_pair_review(self, review_id: EntityId) -> CombinedProfilePairReview | None:
        payload = self._current_payload("combined_pair_review", review_id)
        return None if payload is None else combined_profile_pair_review_from_dict(payload)

    def get_combined_pair_review_revision(
        self, revision_id: EntityId
    ) -> CombinedProfilePairReview | None:
        row = self._connection.execute(
            """
            SELECT payload_json FROM profile_matching_entities
            WHERE entity_kind = 'combined_pair_review' AND revision_id = ?
            """,
            (str(revision_id),),
        ).fetchone()
        return (
            None
            if row is None
            else combined_profile_pair_review_from_dict(
                self._decode_payload(row["payload_json"], "combined_pair_review")
            )
        )

    def get_combined_pair_review_for_fit(
        self, fit_result_id: EntityId
    ) -> CombinedProfilePairReview | None:
        reviews = tuple(
            combined_profile_pair_review_from_dict(payload)
            for payload in self._list_current_payloads("combined_pair_review")
            if payload.get("combined_fit_result_id") == str(fit_result_id)
        )
        if len(reviews) > 1:
            raise ValueError("A combined fit has multiple review identities")
        return None if not reviews else reviews[0]

    def save_combined_hypothesis(self, hypothesis: CombinedProfileMatchHypothesis) -> None:
        if self.get_combined_hypothesis(hypothesis.id) is not None:
            raise ValueError("Combined profile hypothesis already exists")
        if self.get_combined_hypothesis_by_key(hypothesis.idempotency_key) is not None:
            raise ValueError("Combined hypothesis idempotency key already exists")
        result = self.get_combined_fit(hypothesis.combined_fit_result_id)
        review = self.get_combined_pair_review_revision(hypothesis.review_revision_id)
        if result is None or review is None:
            raise MissingGraphReferenceError("Combined hypothesis fit or review is missing")
        if (
            review.combined_fit_result_id != result.id
            or hypothesis.part_fits != result.part_fits
            or hypothesis.placement_alternative_id != result.placement_alternative_id
        ):
            raise ValueError("Combined hypothesis does not preserve its reviewed fit")
        self._insert(
            "combined_hypothesis",
            hypothesis.id,
            hypothesis.id,
            result.id,
            1,
            hypothesis.schema_version,
            combined_profile_hypothesis_to_dict(hypothesis),
        )

    def get_combined_hypothesis(
        self, hypothesis_id: EntityId
    ) -> CombinedProfileMatchHypothesis | None:
        payload = self._current_payload("combined_hypothesis", hypothesis_id)
        return None if payload is None else combined_profile_hypothesis_from_dict(payload)

    def get_combined_hypothesis_by_key(
        self, idempotency_key: str
    ) -> CombinedProfileMatchHypothesis | None:
        return next(
            (
                combined_profile_hypothesis_from_dict(payload)
                for payload in self._list_current_payloads("combined_hypothesis")
                if payload.get("idempotency_key") == idempotency_key
            ),
            None,
        )

    def list_combined_hypotheses(
        self, fit_result_id: EntityId | None = None
    ) -> tuple[CombinedProfileMatchHypothesis, ...]:
        values = tuple(
            combined_profile_hypothesis_from_dict(payload)
            for payload in self._list_current_payloads("combined_hypothesis")
        )
        if fit_result_id is not None:
            values = tuple(
                value for value in values if value.combined_fit_result_id == fit_result_id
            )
        return tuple(sorted(values, key=lambda item: (item.created_at, str(item.id))))

    def save_combined_fit_request(self, request: CombinedFitRequestSnapshot) -> None:
        if self.get_combined_fit_request(request.id) is not None:
            raise ValueError("Combined fit request already exists")
        if self.get_combined_fit_request_by_key(request.idempotency_key) is not None:
            raise ValueError("Combined fit request idempotency key already exists")
        placement = self.get_placement_alternative(request.placement_alternative_id)
        constraint = self.get_placement_constraint(request.placement_constraint_snapshot_id)
        if placement is None or constraint is None:
            raise MissingGraphReferenceError(
                "Combined fit placement or constraint snapshot does not exist"
            )
        self._insert(
            "combined_fit_request",
            request.id,
            request.id,
            placement.id,
            1,
            request.schema_version,
            combined_fit_request_to_dict(request),
        )

    def get_combined_fit_request(self, request_id: EntityId) -> CombinedFitRequestSnapshot | None:
        payload = self._current_payload("combined_fit_request", request_id)
        return None if payload is None else combined_fit_request_from_dict(payload)

    def get_combined_fit_request_by_key(
        self, idempotency_key: str
    ) -> CombinedFitRequestSnapshot | None:
        return next(
            (
                combined_fit_request_from_dict(payload)
                for payload in self._list_current_payloads("combined_fit_request")
                if payload.get("idempotency_key") == idempotency_key
            ),
            None,
        )

    def append_combined_fit_attempt(
        self,
        attempt: CombinedFitAttempt,
        expected_predecessor_id: EntityId | None,
    ) -> None:
        if self.get_combined_fit_request(attempt.request_snapshot_id) is None:
            raise MissingGraphReferenceError("Combined fit request does not exist")
        current = self.get_combined_fit_attempt(attempt.id)
        actual = None if current is None else current.revision_id
        if actual != expected_predecessor_id:
            raise RevisionConflictError(
                f"Expected combined fit predecessor {expected_predecessor_id}, found {actual}"
            )
        self._validate_combined_attempt_transition(current, attempt)
        self._insert(
            "combined_fit_attempt",
            attempt.revision_id,
            attempt.id,
            attempt.request_snapshot_id,
            attempt.revision,
            attempt.schema_version,
            combined_fit_attempt_to_dict(attempt),
        )

    def get_combined_fit_attempt(self, attempt_id: EntityId) -> CombinedFitAttempt | None:
        payload = self._current_payload("combined_fit_attempt", attempt_id)
        return None if payload is None else combined_fit_attempt_from_dict(payload)

    def get_combined_fit_attempt_for_request(
        self, request_id: EntityId
    ) -> CombinedFitAttempt | None:
        attempts = tuple(
            combined_fit_attempt_from_dict(payload)
            for payload in self._list_current_payloads("combined_fit_attempt")
            if payload.get("request_snapshot_id") == str(request_id)
        )
        return max(
            attempts,
            key=lambda item: (item.started_at, str(item.id)),
            default=None,
        )

    def list_combined_fit_attempts(self) -> tuple[CombinedFitAttempt, ...]:
        return tuple(
            sorted(
                (
                    combined_fit_attempt_from_dict(payload)
                    for payload in self._list_current_payloads("combined_fit_attempt")
                ),
                key=lambda item: (item.started_at, str(item.id)),
            )
        )

    @staticmethod
    def _validate_combined_attempt_transition(
        current: CombinedFitAttempt | None,
        proposed: CombinedFitAttempt,
    ) -> None:
        if current is None:
            if proposed.revision != 1 or proposed.status is not CombinedFitAttemptStatus.QUEUED:
                raise ValueError("A combined fit attempt must begin queued")
            return
        if current.status.terminal:
            raise ValueError("A terminal combined fit attempt cannot be revised")
        allowed = {
            CombinedFitAttemptStatus.QUEUED: {
                CombinedFitAttemptStatus.RUNNING,
                CombinedFitAttemptStatus.CANCELLED,
                CombinedFitAttemptStatus.INTERRUPTED,
            },
            CombinedFitAttemptStatus.RUNNING: {
                CombinedFitAttemptStatus.RUNNING,
                CombinedFitAttemptStatus.COMPLETED,
                CombinedFitAttemptStatus.FAILED,
                CombinedFitAttemptStatus.CANCELLED,
                CombinedFitAttemptStatus.INTERRUPTED,
            },
        }
        if proposed.status not in allowed[current.status]:
            raise ValueError(
                f"Invalid combined fit transition: {current.status} -> {proposed.status}"
            )
        if (
            proposed.id != current.id
            or proposed.request_snapshot_id != current.request_snapshot_id
            or proposed.started_at != current.started_at
            or proposed.correlation_id != current.correlation_id
        ):
            raise ValueError("Combined fit attempt revisions must preserve frozen identity")
