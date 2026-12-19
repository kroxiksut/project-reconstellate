"""Storage-agnostic repository ports used by application workflows."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol

from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    VocabularySnapshot,
)
from reconstellate_core.combined_profile_matching import (
    CombinedProfileFitResult,
    CombinedProfileGroupRequest,
    CombinedProfileMatchHypothesis,
    CombinedProfilePairReview,
    ProfilePlacementAlternative,
)
from reconstellate_core.combined_profile_workflow import (
    CombinedFitAttempt,
    CombinedFitRequestSnapshot,
    PlacementConstraintSnapshot,
)
from reconstellate_core.digitisation import RasterDigitisationRun, RasterProfileCandidate
from reconstellate_core.evidence import RasterProfileEvidence
from reconstellate_core.fragment_assembly import FragmentAssembly, FragmentJoin
from reconstellate_core.fragment_placement import (
    CommonReferenceFrame,
    FragmentPlacement,
    PlacementPolicySnapshot,
)
from reconstellate_core.frames import CoordinateFrame2D, CoordinateTransform2D
from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.geometry3d import Transform3D
from reconstellate_core.hypothesis_engine import HypothesisSearchRun
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import (
    LibraryProfileMetadata,
    ProfileCollectionMembershipRevision,
    ProfileCollectionRevision,
)
from reconstellate_core.library_sources import (
    ExternalAttributedAssertion,
    ExternalRecordChangeDecision,
    ExternalRecordChangeProposal,
    ExternalRecordLink,
    ExternalRecordSnapshot,
    ProfileSubjectAssignmentRevision,
    ReferenceProfileRecord,
    SubjectRefRevision,
)
from reconstellate_core.pages import RasterPageReference
from reconstellate_core.profile_approximation import (
    ProfileApproximationRequest,
    ProfileApproximationResult,
)
from reconstellate_core.profile_descriptors import ProfileFeatureDescriptor
from reconstellate_core.profile_fitting import (
    ProfileFitAlternative,
    ProfileFitAttempt,
    ProfileFitRequest,
)
from reconstellate_core.profile_lifecycle import ManualEditHistory, ObservedProfileV2
from reconstellate_core.profile_match_review import (
    ProfileMatchHypothesis,
    ProfilePairReview,
)
from reconstellate_core.profile_matching import (
    ProfileRetrievalAttempt,
    ProfileRetrievalCandidate,
    ProfileRetrievalRequest,
)
from reconstellate_core.raster import (
    CalibrationRevision,
    RasterProfileAxisEvidence,
    RasterRegionRevision,
)
from reconstellate_core.reconstruction import (
    GeneratedGeometryReference,
    ReconstructionHypothesis,
    ReconstructionInputSnapshot,
)
from reconstellate_core.review import ProfileReviewDecision
from reconstellate_core.section_extraction import (
    ProfileSeries,
    SectionDefinition,
    SectionExtractionResult,
    SectionFamilyDefinition,
)
from reconstellate_core.sources import ExternalSource
from reconstellate_core.technical_illustration import TechnicalIllustrationScene


class ProfileRepository(Protocol):
    def save(self, profile: Profile2D) -> None: ...

    def get(self, profile_id: EntityId) -> Profile2D | None: ...

    def list_ids(self) -> tuple[EntityId, ...]: ...


class TransformRepository(Protocol):
    def save(self, transform: Transform3D) -> None: ...

    def get(self, transform_id: EntityId) -> Transform3D | None: ...

    def list_ids(self) -> tuple[EntityId, ...]: ...


class FragmentPlacementRepository(Protocol):
    def save_common_frame(self, frame: CommonReferenceFrame) -> None: ...

    def get_common_frame(self, frame_id: EntityId) -> CommonReferenceFrame | None: ...

    def save_policy(self, policy: PlacementPolicySnapshot) -> None: ...

    def get_policy(self, policy_id: EntityId) -> PlacementPolicySnapshot | None: ...

    def append_placement(
        self,
        placement: FragmentPlacement,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_placement(self, placement_id: EntityId) -> FragmentPlacement | None: ...

    def get_placement_revision(self, revision_id: EntityId) -> FragmentPlacement | None: ...

    def list_placements(self) -> tuple[FragmentPlacement, ...]: ...


class DerivedWorkflowRepository(Protocol):
    def save_reconstruction(
        self,
        input_snapshot: ReconstructionInputSnapshot,
        geometry: GeneratedGeometryReference,
        hypothesis: ReconstructionHypothesis,
    ) -> None: ...

    def get_reconstruction_input(
        self, input_id: EntityId
    ) -> ReconstructionInputSnapshot | None: ...

    def get_generated_geometry(
        self, geometry_id: EntityId
    ) -> GeneratedGeometryReference | None: ...

    def get_reconstruction_hypothesis(
        self, hypothesis_id: EntityId
    ) -> ReconstructionHypothesis | None: ...

    def save_illustration(self, scene: TechnicalIllustrationScene) -> None: ...

    def get_illustration(self, scene_id: EntityId) -> TechnicalIllustrationScene | None: ...


class AnalysisWorkflowRepository(Protocol):
    """Persistence port for assembly, section and approximation metadata."""

    def append_join(self, join: FragmentJoin, expected_predecessor_id: EntityId | None) -> None: ...

    def get_join(self, join_id: EntityId) -> FragmentJoin | None: ...

    def get_join_revision(self, revision_id: EntityId) -> FragmentJoin | None: ...

    def append_assembly(
        self, assembly: FragmentAssembly, expected_predecessor_id: EntityId | None
    ) -> None: ...

    def get_assembly(self, assembly_id: EntityId) -> FragmentAssembly | None: ...

    def get_assembly_revision(self, revision_id: EntityId) -> FragmentAssembly | None: ...

    def save_section(
        self, definition: SectionDefinition, result: SectionExtractionResult
    ) -> None: ...

    def get_section_definition(self, revision_id: EntityId) -> SectionDefinition | None: ...

    def get_section_result(self, result_id: EntityId) -> SectionExtractionResult | None: ...

    def save_profile_series(
        self, family: SectionFamilyDefinition, series: ProfileSeries
    ) -> None: ...

    def get_section_family(self, family_id: EntityId) -> SectionFamilyDefinition | None: ...

    def get_profile_series(self, series_id: EntityId) -> ProfileSeries | None: ...

    def save_approximation(
        self,
        request: ProfileApproximationRequest,
        result: ProfileApproximationResult,
    ) -> None: ...

    def get_approximation_request(
        self, request_id: EntityId
    ) -> ProfileApproximationRequest | None: ...

    def get_approximation_result(
        self, result_id: EntityId
    ) -> ProfileApproximationResult | None: ...


class HypothesisRunRepository(Protocol):
    """Persistence port for staged hypothesis runs and their per-stage checkpoints."""

    def save_run(self, run: HypothesisSearchRun) -> None: ...

    def get_run(self, run_id: EntityId) -> HypothesisSearchRun | None: ...

    def list_runs(self) -> tuple[HypothesisSearchRun, ...]: ...

    def list_unfinished_runs(self) -> tuple[HypothesisSearchRun, ...]: ...


class ProfileReviewRepository(Protocol):
    """Minimal persistence port for append-only profile review decisions."""

    def save_review_result(
        self,
        decision: ProfileReviewDecision,
        observed: ObservedProfileV2 | None = None,
        history: ManualEditHistory | None = None,
    ) -> None: ...

    def list_review_decisions(
        self, candidate_id: EntityId
    ) -> tuple[ProfileReviewDecision, ...]: ...

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None: ...


class ProfileLibraryRepository(Protocol):
    """Persistence port for the accepted-profile catalogue and local collections."""

    def append_profile_metadata(
        self,
        metadata: LibraryProfileMetadata,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_profile_metadata(self, profile_id: EntityId) -> LibraryProfileMetadata | None: ...

    def list_profile_metadata(self) -> tuple[LibraryProfileMetadata, ...]: ...

    def append_collection_revision(
        self,
        collection: ProfileCollectionRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_collection(self, collection_id: EntityId) -> ProfileCollectionRevision | None: ...

    def list_collections(self) -> tuple[ProfileCollectionRevision, ...]: ...

    def append_membership_revision(
        self,
        membership: ProfileCollectionMembershipRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_membership(
        self, collection_id: EntityId, profile_id: EntityId
    ) -> ProfileCollectionMembershipRevision | None: ...

    def list_memberships(self) -> tuple[ProfileCollectionMembershipRevision, ...]: ...

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None: ...

    def get_review_decision(self, decision_id: EntityId) -> ProfileReviewDecision | None: ...

    def save_vocabulary_snapshot(self, snapshot: VocabularySnapshot) -> None: ...

    def get_vocabulary_snapshot(self, snapshot_id: EntityId) -> VocabularySnapshot | None: ...

    def list_vocabulary_snapshots(self) -> tuple[VocabularySnapshot, ...]: ...

    def append_context_hypothesis(
        self,
        hypothesis: ArchaeologicalContextHypothesis,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_context_hypothesis(
        self, hypothesis_id: EntityId
    ) -> ArchaeologicalContextHypothesis | None: ...

    def list_context_hypotheses(
        self, profile_id: EntityId | None = None
    ) -> tuple[ArchaeologicalContextHypothesis, ...]: ...


class ReferenceProfileRepository(Protocol):
    """Persistence port for the separately imported reference corpus."""

    def save_reference_profile(self, record: ReferenceProfileRecord) -> None: ...

    def get_reference_profile(self, reference_id: EntityId) -> ReferenceProfileRecord | None: ...

    def list_reference_profiles(self) -> tuple[ReferenceProfileRecord, ...]: ...

    def get_profile_metadata(self, profile_id: EntityId) -> LibraryProfileMetadata | None: ...

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None: ...


class ExternalRecordRepository(Protocol):
    """Persistence port for links, immutable snapshots and selected assertions."""

    def save_external_record_link(self, link: ExternalRecordLink) -> None: ...

    def get_external_record_link(self, link_id: EntityId) -> ExternalRecordLink | None: ...

    def list_external_record_links(
        self, owner_id: EntityId | None = None
    ) -> tuple[ExternalRecordLink, ...]: ...

    def save_external_record_snapshot(self, snapshot: ExternalRecordSnapshot) -> None: ...

    def get_external_record_snapshot(
        self, snapshot_id: EntityId
    ) -> ExternalRecordSnapshot | None: ...

    def list_external_record_snapshots(
        self, link_id: EntityId
    ) -> tuple[ExternalRecordSnapshot, ...]: ...

    def save_external_change_proposal(self, proposal: ExternalRecordChangeProposal) -> None: ...

    def get_external_change_proposal(
        self, proposal_id: EntityId
    ) -> ExternalRecordChangeProposal | None: ...

    def save_external_change_decision(self, decision: ExternalRecordChangeDecision) -> None: ...

    def get_external_change_decision(
        self, proposal_id: EntityId
    ) -> ExternalRecordChangeDecision | None: ...

    def save_external_attributed_assertion(
        self, assertion: ExternalAttributedAssertion
    ) -> None: ...

    def list_external_attributed_assertions(
        self, owner_id: EntityId
    ) -> tuple[ExternalAttributedAssertion, ...]: ...


class LibrarySubjectRepository(Protocol):
    def append_subject_revision(
        self,
        subject: SubjectRefRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_subject(self, subject_id: EntityId) -> SubjectRefRevision | None: ...

    def list_subjects(self) -> tuple[SubjectRefRevision, ...]: ...

    def append_profile_subject_assignment(
        self,
        assignment: ProfileSubjectAssignmentRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_profile_subject_assignment(
        self, profile_id: EntityId
    ) -> ProfileSubjectAssignmentRevision | None: ...

    def list_profile_subject_assignments(
        self,
    ) -> tuple[ProfileSubjectAssignmentRevision, ...]: ...


class ProfileDescriptorRepository(Protocol):
    def save_profile_descriptor(self, descriptor: ProfileFeatureDescriptor) -> None: ...

    def get_profile_descriptor(
        self, descriptor_id: EntityId
    ) -> ProfileFeatureDescriptor | None: ...

    def list_profile_descriptors(
        self, profile_id: EntityId | None = None
    ) -> tuple[ProfileFeatureDescriptor, ...]: ...


class ReferenceCorpusRepository(
    ReferenceProfileRepository,
    ProfileDescriptorRepository,
    LibrarySubjectRepository,
    Protocol,
):
    def list_context_hypotheses(
        self, profile_id: EntityId | None = None
    ) -> tuple[ArchaeologicalContextHypothesis, ...]: ...


class ProfileRetrievalRepository(ProfileDescriptorRepository, Protocol):
    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None: ...

    def save_retrieval_request(self, request: ProfileRetrievalRequest) -> None: ...

    def get_retrieval_request(self, request_id: EntityId) -> ProfileRetrievalRequest | None: ...

    def get_retrieval_request_by_key(
        self, idempotency_key: str
    ) -> ProfileRetrievalRequest | None: ...

    def append_retrieval_attempt(
        self,
        attempt: ProfileRetrievalAttempt,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_retrieval_attempt(self, attempt_id: EntityId) -> ProfileRetrievalAttempt | None: ...

    def get_retrieval_attempt_for_request(
        self, request_id: EntityId
    ) -> ProfileRetrievalAttempt | None: ...

    def list_retrieval_attempts(self) -> tuple[ProfileRetrievalAttempt, ...]: ...

    def complete_retrieval(
        self,
        attempt: ProfileRetrievalAttempt,
        candidates: tuple[ProfileRetrievalCandidate, ...],
        expected_predecessor_id: EntityId,
    ) -> None: ...

    def list_retrieval_candidates(
        self, attempt_id: EntityId
    ) -> tuple[ProfileRetrievalCandidate, ...]: ...

    def get_retrieval_candidate(
        self, candidate_id: EntityId
    ) -> ProfileRetrievalCandidate | None: ...

    def get_profile_metadata(self, profile_id: EntityId) -> LibraryProfileMetadata | None: ...

    def list_context_hypotheses(
        self, profile_id: EntityId | None = None
    ) -> tuple[ArchaeologicalContextHypothesis, ...]: ...


class ProfileFitRepository(Protocol):
    """Persistence port for frozen exact-fit operations and immutable alternatives."""

    def save_fit_request(self, request: ProfileFitRequest) -> None: ...

    def get_fit_request(self, request_id: EntityId) -> ProfileFitRequest | None: ...

    def get_fit_request_by_key(self, idempotency_key: str) -> ProfileFitRequest | None: ...

    def append_fit_attempt(
        self,
        attempt: ProfileFitAttempt,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_fit_attempt(self, attempt_id: EntityId) -> ProfileFitAttempt | None: ...

    def get_fit_attempt_for_request(self, request_id: EntityId) -> ProfileFitAttempt | None: ...

    def list_fit_attempts(self) -> tuple[ProfileFitAttempt, ...]: ...

    def complete_fit(
        self,
        attempt: ProfileFitAttempt,
        alternatives: tuple[ProfileFitAlternative, ...],
        expected_predecessor_id: EntityId,
    ) -> None: ...

    def list_fit_alternatives(self, attempt_id: EntityId) -> tuple[ProfileFitAlternative, ...]: ...

    def get_fit_alternative(self, alternative_id: EntityId) -> ProfileFitAlternative | None: ...

    def get_retrieval_candidate(
        self, candidate_id: EntityId
    ) -> ProfileRetrievalCandidate | None: ...

    def get_retrieval_attempt(self, attempt_id: EntityId) -> ProfileRetrievalAttempt | None: ...

    def get_retrieval_request(self, request_id: EntityId) -> ProfileRetrievalRequest | None: ...

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None: ...

    def get_reference_profile(self, reference_id: EntityId) -> ReferenceProfileRecord | None: ...


class ProfileMatchRepository(ProfileFitRepository, Protocol):
    def append_pair_review(
        self,
        review: ProfilePairReview,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_pair_review(self, review_id: EntityId) -> ProfilePairReview | None: ...

    def get_pair_review_revision(self, revision_id: EntityId) -> ProfilePairReview | None: ...

    def get_pair_review_for_alternative(
        self, alternative_id: EntityId
    ) -> ProfilePairReview | None: ...

    def save_match_hypothesis(self, hypothesis: ProfileMatchHypothesis) -> None: ...

    def get_match_hypothesis(self, hypothesis_id: EntityId) -> ProfileMatchHypothesis | None: ...

    def get_match_hypothesis_by_key(
        self, idempotency_key: str
    ) -> ProfileMatchHypothesis | None: ...

    def list_match_hypotheses(
        self, fit_alternative_id: EntityId | None = None
    ) -> tuple[ProfileMatchHypothesis, ...]: ...


class CombinedProfileMatchingRepository(Protocol):
    def save_placement_constraint(self, snapshot: PlacementConstraintSnapshot) -> None: ...

    def get_placement_constraint(
        self, snapshot_id: EntityId
    ) -> PlacementConstraintSnapshot | None: ...

    def save_combined_group(self, request: CombinedProfileGroupRequest) -> None: ...

    def get_combined_group(self, request_id: EntityId) -> CombinedProfileGroupRequest | None: ...

    def get_combined_group_by_key(
        self, idempotency_key: str
    ) -> CombinedProfileGroupRequest | None: ...

    def save_placement_alternative(self, alternative: ProfilePlacementAlternative) -> None: ...

    def get_placement_alternative(
        self, alternative_id: EntityId
    ) -> ProfilePlacementAlternative | None: ...

    def list_placement_alternatives(
        self, group_request_id: EntityId
    ) -> tuple[ProfilePlacementAlternative, ...]: ...

    def save_combined_fit(self, result: CombinedProfileFitResult) -> None: ...

    def get_combined_fit(self, result_id: EntityId) -> CombinedProfileFitResult | None: ...

    def list_combined_fits(
        self, placement_alternative_id: EntityId
    ) -> tuple[CombinedProfileFitResult, ...]: ...

    def append_combined_pair_review(
        self,
        review: CombinedProfilePairReview,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_combined_pair_review(self, review_id: EntityId) -> CombinedProfilePairReview | None: ...

    def get_combined_pair_review_revision(
        self, revision_id: EntityId
    ) -> CombinedProfilePairReview | None: ...

    def get_combined_pair_review_for_fit(
        self, fit_result_id: EntityId
    ) -> CombinedProfilePairReview | None: ...

    def save_combined_hypothesis(self, hypothesis: CombinedProfileMatchHypothesis) -> None: ...

    def get_combined_hypothesis(
        self, hypothesis_id: EntityId
    ) -> CombinedProfileMatchHypothesis | None: ...

    def get_combined_hypothesis_by_key(
        self, idempotency_key: str
    ) -> CombinedProfileMatchHypothesis | None: ...

    def list_combined_hypotheses(
        self, fit_result_id: EntityId | None = None
    ) -> tuple[CombinedProfileMatchHypothesis, ...]: ...

    def save_combined_fit_request(self, request: CombinedFitRequestSnapshot) -> None: ...

    def get_combined_fit_request(
        self, request_id: EntityId
    ) -> CombinedFitRequestSnapshot | None: ...

    def get_combined_fit_request_by_key(
        self, idempotency_key: str
    ) -> CombinedFitRequestSnapshot | None: ...

    def list_combined_fit_attempts(self) -> tuple[CombinedFitAttempt, ...]: ...

    def append_combined_fit_attempt(
        self,
        attempt: CombinedFitAttempt,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_combined_fit_attempt(self, attempt_id: EntityId) -> CombinedFitAttempt | None: ...

    def get_combined_fit_attempt_for_request(
        self, request_id: EntityId
    ) -> CombinedFitAttempt | None: ...

    def get_reference_profile(self, reference_id: EntityId) -> ReferenceProfileRecord | None: ...

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None: ...


class ExternalSourceRepository(Protocol):
    def save(self, source: ExternalSource) -> None: ...

    def get(self, source_id: EntityId) -> ExternalSource | None: ...

    def list_ids(self) -> tuple[EntityId, ...]: ...


class ProfileGraphRepository(Protocol):
    """Persistence port for the immutable raster-to-accepted-profile graph."""

    def save_page(self, page: RasterPageReference) -> None: ...

    def get_page(self, page_id: EntityId) -> RasterPageReference | None: ...

    def list_pages(self, source_id: EntityId) -> tuple[RasterPageReference, ...]: ...

    def append_region_revision(
        self,
        region: RasterRegionRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_region_revision(self, revision_id: EntityId) -> RasterRegionRevision | None: ...

    def list_region_revisions(self, region_id: EntityId) -> tuple[RasterRegionRevision, ...]: ...

    def append_calibration_revision(
        self,
        calibration: CalibrationRevision,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_calibration_revision(self, revision_id: EntityId) -> CalibrationRevision | None: ...

    def list_calibration_revisions(
        self, calibration_id: EntityId
    ) -> tuple[CalibrationRevision, ...]: ...

    def append_axis_revision(
        self,
        axis: RasterProfileAxisEvidence,
        expected_predecessor_id: EntityId | None,
    ) -> None: ...

    def get_axis_revision(self, revision_id: EntityId) -> RasterProfileAxisEvidence | None: ...

    def list_axis_revisions(self, axis_id: EntityId) -> tuple[RasterProfileAxisEvidence, ...]: ...

    def save_frame(self, frame: CoordinateFrame2D) -> None: ...

    def get_frame(self, frame_id: EntityId) -> CoordinateFrame2D | None: ...

    def save_coordinate_transform(self, transform: CoordinateTransform2D) -> None: ...

    def get_coordinate_transform(self, transform_id: EntityId) -> CoordinateTransform2D | None: ...

    def save_raster_evidence(self, evidence: RasterProfileEvidence) -> None: ...

    def save_raster_execution_context(
        self,
        raster_frame: CoordinateFrame2D,
        profile_frame: CoordinateFrame2D,
        transform: CoordinateTransform2D,
        evidence: RasterProfileEvidence,
    ) -> None: ...

    def get_raster_evidence(self, evidence_id: EntityId) -> RasterProfileEvidence | None: ...

    def list_raster_evidence(self, page_id: EntityId) -> tuple[RasterProfileEvidence, ...]: ...

    def save_run_with_candidates(
        self,
        run: RasterDigitisationRun,
        candidates: tuple[RasterProfileCandidate, ...],
    ) -> None: ...

    def save_review_result(
        self,
        decision: ProfileReviewDecision,
        observed: ObservedProfileV2 | None = None,
        history: ManualEditHistory | None = None,
    ) -> None: ...

    def get_run(self, run_id: EntityId) -> RasterDigitisationRun | None: ...

    def list_runs(self, evidence_id: EntityId) -> tuple[RasterDigitisationRun, ...]: ...

    def get_candidate(self, candidate_id: EntityId) -> RasterProfileCandidate | None: ...

    def list_candidates(self, run_id: EntityId) -> tuple[RasterProfileCandidate, ...]: ...

    def list_review_decisions(
        self, candidate_id: EntityId
    ) -> tuple[ProfileReviewDecision, ...]: ...

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None: ...


class SourceDocumentRepository(ExternalSourceRepository, ProfileGraphRepository, Protocol):
    """Atomic persistence port for one external source and selected page identities."""

    def save_source_with_pages(
        self,
        source: ExternalSource,
        pages: tuple[RasterPageReference, ...],
    ) -> None: ...

    def add_pages(
        self,
        source_id: EntityId,
        pages: tuple[RasterPageReference, ...],
    ) -> None: ...

    def retire_region(
        self,
        region_id: EntityId,
        revision_id: EntityId,
        retired_at: datetime,
    ) -> None: ...

    def is_region_retired(self, region_id: EntityId) -> bool: ...

    def list_active_regions(self, page_id: EntityId) -> tuple[RasterRegionRevision, ...]: ...

    def list_current_axes(self, page_id: EntityId) -> tuple[RasterProfileAxisEvidence, ...]: ...

    def list_current_calibrations(self, page_id: EntityId) -> tuple[CalibrationRevision, ...]: ...

    def region_dependency_counts(self, region_id: EntityId) -> Mapping[str, int]: ...

    def calibration_dependency_counts(self, calibration_id: EntityId) -> Mapping[str, int]: ...
