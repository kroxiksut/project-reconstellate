"""Draft placement editing and persisted combined-fit operation orchestration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime

from reconstellate_core.combined_profile_workflow import (
    CombinedFitAttempt,
    CombinedFitAttemptStatus,
    CombinedFitComparisonProjection,
    CombinedFitFreshness,
    CombinedFitFreshnessStatus,
    CombinedFitOperationDetail,
    CombinedFitOperationSummary,
    CombinedFitRequestSnapshot,
    CombinedFitStage,
    CombinedFitStageProgress,
    FrozenPartTransform,
    NearestValidTransformPreview,
    PlacementAxisPolicy,
    PlacementConstraintSnapshot,
    PlacementEditCommand,
    PlacementEditInputMode,
    PlacementEditSession,
    PlacementEditSessionStatus,
    ReferenceEvidenceAvailability,
    ReferenceProfilePresentationMode,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import RigidTransform2D
from reconstellate_core.provenance import Parameter

from reconstellate_services.combined_profile_matching import (
    CombinedProfileMatchingService,
)
from reconstellate_services.repositories import CombinedProfileMatchingRepository


class CombinedProfileWorkflowService:
    def __init__(
        self,
        repository: CombinedProfileMatchingRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new
        self._matching = CombinedProfileMatchingService(
            repository,
            clock=self._clock,
            id_factory=self._id_factory,
        )

    def create_constraint_snapshot(
        self,
        *,
        axis_policy: PlacementAxisPolicy,
        axis_tolerance: float,
        role_order_required: bool,
        minimum_gap: float,
        material_loop_overlap_tolerance: float,
    ) -> PlacementConstraintSnapshot:
        snapshot = PlacementConstraintSnapshot(
            id=self._id_factory(),
            axis_policy=axis_policy,
            axis_tolerance=axis_tolerance,
            role_order_required=role_order_required,
            minimum_gap=minimum_gap,
            material_loop_overlap_tolerance=material_loop_overlap_tolerance,
            created_at=self._clock(),
        )
        self._repository.save_placement_constraint(snapshot)
        return snapshot

    def start_edit(
        self,
        placement_alternative_id: EntityId,
        constraint_snapshot_id: EntityId,
    ) -> PlacementEditSession:
        placement = self._require_placement(placement_alternative_id)
        constraint = self._repository.get_placement_constraint(constraint_snapshot_id)
        if constraint is None:
            raise ValueError("Placement constraint snapshot does not exist")
        now = self._clock()
        return PlacementEditSession(
            id=self._id_factory(),
            base_placement_alternative_id=placement.id,
            constraint_snapshot=constraint,
            draft_transforms=tuple(
                sorted(
                    ((item.profile_revision_id, item.transform) for item in placement.placements),
                    key=lambda item: str(item[0]),
                )
            ),
            commands=(),
            redo_commands=(),
            status=PlacementEditSessionStatus.OPEN,
            active_gesture_profile_id=None,
            created_at=now,
            updated_at=now,
        )

    def begin_gesture(
        self, session: PlacementEditSession, profile_revision_id: EntityId
    ) -> PlacementEditSession:
        self._require_open(session)
        if profile_revision_id not in dict(session.draft_transforms):
            raise ValueError("Placement edit input does not exist")
        if session.active_gesture_profile_id is not None:
            raise ValueError("Another placement gesture is already active")
        return replace(
            session,
            active_gesture_profile_id=profile_revision_id,
            updated_at=self._clock(),
        )

    def cancel_gesture(self, session: PlacementEditSession) -> PlacementEditSession:
        self._require_open(session)
        return replace(
            session,
            active_gesture_profile_id=None,
            updated_at=self._clock(),
        )

    def apply_edit(
        self,
        session: PlacementEditSession,
        profile_revision_id: EntityId,
        transform: RigidTransform2D,
        input_mode: PlacementEditInputMode,
        *,
        preview_id: EntityId | None = None,
    ) -> PlacementEditSession:
        self._require_open(session)
        transforms = dict(session.draft_transforms)
        before = transforms.get(profile_revision_id)
        if before is None:
            raise ValueError("Placement edit input does not exist")
        command = PlacementEditCommand(
            sequence=len(session.commands) + 1,
            profile_revision_id=profile_revision_id,
            before=before,
            after=transform,
            input_mode=input_mode,
            preview_id=preview_id,
            created_at=self._clock(),
        )
        transforms[profile_revision_id] = transform
        return replace(
            session,
            draft_transforms=tuple(sorted(transforms.items(), key=lambda item: str(item[0]))),
            commands=(*session.commands, command),
            redo_commands=(),
            active_gesture_profile_id=None,
            updated_at=self._clock(),
        )

    def undo(self, session: PlacementEditSession) -> PlacementEditSession:
        self._require_open(session)
        if not session.commands:
            return session
        command = session.commands[-1]
        transforms = dict(session.draft_transforms)
        transforms[command.profile_revision_id] = command.before
        return replace(
            session,
            draft_transforms=tuple(sorted(transforms.items(), key=lambda item: str(item[0]))),
            commands=session.commands[:-1],
            redo_commands=(command, *session.redo_commands),
            updated_at=self._clock(),
        )

    def redo(self, session: PlacementEditSession) -> PlacementEditSession:
        self._require_open(session)
        if not session.redo_commands:
            return session
        old = session.redo_commands[0]
        command = replace(old, sequence=len(session.commands) + 1, created_at=self._clock())
        transforms = dict(session.draft_transforms)
        transforms[command.profile_revision_id] = command.after
        return replace(
            session,
            draft_transforms=tuple(sorted(transforms.items(), key=lambda item: str(item[0]))),
            commands=(*session.commands, command),
            redo_commands=session.redo_commands[1:],
            updated_at=self._clock(),
        )

    def preview_nearest_valid(
        self,
        session: PlacementEditSession,
        profile_revision_id: EntityId,
        proposed: RigidTransform2D,
    ) -> NearestValidTransformPreview:
        self._require_open(session)
        before = dict(session.draft_transforms).get(profile_revision_id)
        if before is None:
            raise ValueError("Placement preview input does not exist")
        return NearestValidTransformPreview(
            id=self._id_factory(),
            session_id=session.id,
            profile_revision_id=profile_revision_id,
            constraint_snapshot_id=session.constraint_snapshot.id,
            before=before,
            proposed=proposed,
            translation_delta_x=proposed.translation_x - before.translation_x,
            translation_delta_y=proposed.translation_y - before.translation_y,
            rotation_delta_radians=proposed.rotation_radians - before.rotation_radians,
            created_at=self._clock(),
        )

    def apply_preview(
        self,
        session: PlacementEditSession,
        preview: NearestValidTransformPreview,
    ) -> PlacementEditSession:
        if (
            preview.session_id != session.id
            or preview.constraint_snapshot_id != session.constraint_snapshot.id
        ):
            raise ValueError("Nearest-valid preview is stale for this edit session")
        return self.apply_edit(
            session,
            preview.profile_revision_id,
            preview.proposed,
            PlacementEditInputMode.NEAREST_VALID_PREVIEW,
            preview_id=preview.id,
        )

    def commit_edit(self, session: PlacementEditSession):
        self._require_open(session)
        base = self._require_placement(session.base_placement_alternative_id)
        transforms = dict(session.draft_transforms)
        placements = tuple(
            replace(item, transform=transforms[item.profile_revision_id])
            for item in base.placements
        )
        committed = self._matching.create_placement(
            base.group_request_id,
            base.common_frame_id,
            placements,
            base.gaps,
            backend_id="manual-placement-editor",
            backend_version="1.0",
            constraint_snapshot_id=session.constraint_snapshot.id,
        )
        return replace(
            session,
            status=PlacementEditSessionStatus.COMMITTED,
            redo_commands=(),
            active_gesture_profile_id=None,
            committed_placement_alternative_id=committed.id,
            updated_at=self._clock(),
        ), committed

    def cancel_edit(self, session: PlacementEditSession) -> PlacementEditSession:
        self._require_open(session)
        return replace(
            session,
            status=PlacementEditSessionStatus.CANCELLED,
            redo_commands=(),
            active_gesture_profile_id=None,
            updated_at=self._clock(),
        )

    def create_fit_request(
        self,
        placement_alternative_id: EntityId,
        reference_profile_revision_id: EntityId,
        *,
        backend_id: str,
        backend_version: str,
        idempotency_key: str,
        actor_id: str,
        parameters: tuple[Parameter, ...] = (),
        external_evidence_verified: bool = True,
    ) -> CombinedFitRequestSnapshot:
        availability = self.reference_availability(
            reference_profile_revision_id,
            external_evidence_available=external_evidence_verified,
        )
        if not availability.new_fit_allowed:
            raise ValueError(availability.blocking_reason or "Reference is unavailable")
        placement = self._require_placement(placement_alternative_id)
        if placement.constraint_snapshot_id is None:
            raise ValueError("Combined refit requires a frozen placement constraint snapshot")
        request = CombinedFitRequestSnapshot(
            id=self._id_factory(),
            placement_alternative_id=placement.id,
            placement_constraint_snapshot_id=placement.constraint_snapshot_id,
            reference_profile_revision_id=reference_profile_revision_id,
            part_transforms=tuple(
                sorted(
                    (
                        FrozenPartTransform(item.profile_revision_id, item.transform)
                        for item in placement.placements
                    ),
                    key=lambda item: str(item.profile_revision_id),
                )
            ),
            gap_ids=tuple(sorted((item.id for item in placement.gaps), key=str)),
            gaps_excluded=True,
            surface_policy="outer_inner_separate",
            backend_id=backend_id.strip(),
            backend_version=backend_version.strip(),
            parameters=tuple(sorted(parameters, key=lambda item: item.name)),
            idempotency_key=idempotency_key.strip(),
            actor_id=actor_id.strip(),
            created_at=self._clock(),
        )
        existing = self._repository.get_combined_fit_request_by_key(request.idempotency_key)
        if existing is not None:
            comparable = replace(existing, id=request.id, created_at=request.created_at)
            if comparable != request:
                raise ValueError("Combined fit request key has different frozen inputs")
            return existing
        self._repository.save_combined_fit_request(request)
        return request

    def start_attempt(self, request_id: EntityId) -> CombinedFitAttempt:
        request = self._require_request(request_id)
        existing = self._repository.get_combined_fit_attempt_for_request(request.id)
        if existing is not None and not existing.status.terminal:
            return existing
        now = self._clock()
        attempt = CombinedFitAttempt(
            id=self._id_factory(),
            revision_id=self._id_factory(),
            revision=1,
            request_snapshot_id=request.id,
            status=CombinedFitAttemptStatus.QUEUED,
            progress=(),
            correlation_id=str(self._id_factory()),
            started_at=now,
            updated_at=now,
        )
        self._repository.append_combined_fit_attempt(attempt, None)
        return attempt

    def report_progress(
        self,
        attempt_id: EntityId,
        stage: CombinedFitStage,
        fraction: float,
        message: str,
    ) -> CombinedFitAttempt:
        current = self._require_attempt(attempt_id)
        if current.status.terminal:
            raise ValueError("Terminal combined fit attempt cannot report progress")
        progress = CombinedFitStageProgress(stage, fraction, message.strip(), self._clock())
        updated = self._next_attempt(
            current,
            CombinedFitAttemptStatus.RUNNING,
            progress=(*current.progress, progress),
        )
        self._repository.append_combined_fit_attempt(updated, current.revision_id)
        return updated

    def cancel_attempt(self, attempt_id: EntityId) -> CombinedFitAttempt:
        current = self._require_attempt(attempt_id)
        if current.status.terminal:
            return current
        cancelled = self._next_attempt(current, CombinedFitAttemptStatus.CANCELLED)
        self._repository.append_combined_fit_attempt(cancelled, current.revision_id)
        return cancelled

    def interrupt_attempt(self, attempt_id: EntityId) -> CombinedFitAttempt:
        """Close an attempt its application abandoned; it never resumes by itself."""
        current = self._require_attempt(attempt_id)
        if current.status.terminal:
            return current
        return self._append_interrupted(current, self._clock())

    def interrupt_abandoned(self, interrupted_at: datetime) -> tuple[CombinedFitAttempt, ...]:
        """Close every attempt still queued or running, stamped with one reopen time."""
        return tuple(
            self._append_interrupted(attempt, interrupted_at)
            for attempt in self._repository.list_combined_fit_attempts()
            if not attempt.status.terminal
        )

    def _append_interrupted(
        self, current: CombinedFitAttempt, interrupted_at: datetime
    ) -> CombinedFitAttempt:
        interrupted = self._next_attempt(
            current, CombinedFitAttemptStatus.INTERRUPTED, updated_at=interrupted_at
        )
        self._repository.append_combined_fit_attempt(interrupted, current.revision_id)
        return interrupted

    def fail_attempt(
        self, attempt_id: EntityId, error_code: str, diagnostics: str
    ) -> CombinedFitAttempt:
        current = self._require_attempt(attempt_id)
        failed = self._next_attempt(
            current,
            CombinedFitAttemptStatus.FAILED,
            error_code=error_code.strip(),
            diagnostics=diagnostics.strip(),
        )
        self._repository.append_combined_fit_attempt(failed, current.revision_id)
        return failed

    def complete_attempt(self, attempt_id: EntityId, result_id: EntityId) -> CombinedFitAttempt:
        current = self._require_attempt(attempt_id)
        result = self._repository.get_combined_fit(result_id)
        request = self._require_request(current.request_snapshot_id)
        if result is None or result.placement_alternative_id != request.placement_alternative_id:
            raise ValueError("Combined fit result does not match the frozen request")
        completed = self._next_attempt(
            current,
            CombinedFitAttemptStatus.COMPLETED,
            result_id=result.id,
        )
        self._repository.append_combined_fit_attempt(completed, current.revision_id)
        return completed

    def compare(
        self,
        result_ids: tuple[EntityId, ...],
        *,
        bilateral_mirroring_view: bool = False,
    ) -> CombinedFitComparisonProjection:
        results = tuple(self._repository.get_combined_fit(item) for item in result_ids)
        if any(item is None for item in results):
            raise ValueError("Combined comparison contains an unavailable fit result")
        resolved = tuple(item for item in results if item is not None)
        return CombinedFitComparisonProjection(
            fit_result_ids=tuple(item.id for item in resolved),
            placement_alternative_ids=tuple(item.placement_alternative_id for item in resolved),
            presentation_mode=ReferenceProfilePresentationMode.RADIAL_HALF_SECTION,
            bilateral_mirroring_view=bilateral_mirroring_view,
        )

    def evaluate_staleness(
        self,
        result_id: EntityId,
        *,
        current_placement_alternative_id: EntityId,
        current_reference_revision_id: EntityId,
        current_input_revision_ids: tuple[EntityId, ...],
    ) -> CombinedFitFreshness:
        result = self._repository.get_combined_fit(result_id)
        if result is None:
            raise ValueError("Combined fit result does not exist")
        frozen_inputs = tuple(
            sorted((item.profile_revision_id for item in result.part_fits), key=str)
        )
        current_inputs = tuple(sorted(set(current_input_revision_ids), key=str))
        reasons = []
        if result.placement_alternative_id != current_placement_alternative_id:
            reasons.append("placement_changed")
        if result.reference_profile_revision_id != current_reference_revision_id:
            reasons.append("reference_revision_changed")
        if frozen_inputs != current_inputs:
            reasons.append("input_revisions_changed")
        ordered_reasons = tuple(sorted(reasons))
        return CombinedFitFreshness(
            fit_result_id=result.id,
            frozen_placement_alternative_id=result.placement_alternative_id,
            current_placement_alternative_id=current_placement_alternative_id,
            frozen_reference_revision_id=result.reference_profile_revision_id,
            current_reference_revision_id=current_reference_revision_id,
            frozen_input_revision_ids=frozen_inputs,
            current_input_revision_ids=current_inputs,
            status=(
                CombinedFitFreshnessStatus.STALE
                if ordered_reasons
                else CombinedFitFreshnessStatus.CURRENT
            ),
            reasons=ordered_reasons,
        )

    def reference_availability(
        self,
        reference_profile_revision_id: EntityId,
        *,
        external_evidence_available: bool,
    ) -> ReferenceEvidenceAvailability:
        record = self._repository.get_reference_profile(reference_profile_revision_id)
        cached = False
        if record is not None:
            cached = record.reference.profile is not None
            if not cached and record.reference.observed_profile_id is not None:
                cached = (
                    self._repository.get_observed_profile(record.reference.observed_profile_id)
                    is not None
                )
        if not cached:
            reason = "Cached reference geometry is unavailable"
        elif not external_evidence_available:
            reason = "External reference evidence requires a verified relink"
        else:
            reason = None
        return ReferenceEvidenceAvailability(
            reference_profile_revision_id=reference_profile_revision_id,
            cached_geometry_available=cached,
            external_evidence_available=external_evidence_available,
            historical_read_allowed=True,
            new_fit_allowed=cached and external_evidence_available,
            blocking_reason=reason,
        )

    def operation_summary(self, attempt_id: EntityId) -> CombinedFitOperationSummary:
        attempt = self._require_attempt(attempt_id)
        request = self._require_request(attempt.request_snapshot_id)
        return CombinedFitOperationSummary(
            attempt_id=attempt.id,
            request_snapshot_id=request.id,
            status=attempt.status,
            backend_id=request.backend_id,
            backend_version=request.backend_version,
            correlation_id=attempt.correlation_id,
            started_at=attempt.started_at,
            updated_at=attempt.updated_at,
            output_id=attempt.result_id,
            error_code=attempt.error_code,
        )

    def operation_detail(self, attempt_id: EntityId) -> CombinedFitOperationDetail:
        attempt = self._require_attempt(attempt_id)
        request = self._require_request(attempt.request_snapshot_id)
        return CombinedFitOperationDetail(
            summary=self.operation_summary(attempt.id),
            frozen_request=request,
            progress=attempt.progress,
            diagnostics=attempt.diagnostics,
        )

    def _next_attempt(
        self,
        current: CombinedFitAttempt,
        status: CombinedFitAttemptStatus,
        *,
        progress: tuple[CombinedFitStageProgress, ...] | None = None,
        result_id: EntityId | None = None,
        error_code: str | None = None,
        diagnostics: str | None = None,
        updated_at: datetime | None = None,
    ) -> CombinedFitAttempt:
        return replace(
            current,
            revision_id=self._id_factory(),
            revision=current.revision + 1,
            supersedes_revision_id=current.revision_id,
            status=status,
            progress=current.progress if progress is None else progress,
            result_id=result_id,
            error_code=error_code,
            diagnostics=diagnostics,
            updated_at=updated_at or self._clock(),
        )

    def _require_placement(self, placement_id: EntityId):
        placement = self._repository.get_placement_alternative(placement_id)
        if placement is None:
            raise ValueError("Profile placement alternative does not exist")
        return placement

    def _require_request(self, request_id: EntityId) -> CombinedFitRequestSnapshot:
        request = self._repository.get_combined_fit_request(request_id)
        if request is None:
            raise ValueError("Combined fit request does not exist")
        return request

    def _require_attempt(self, attempt_id: EntityId) -> CombinedFitAttempt:
        attempt = self._repository.get_combined_fit_attempt(attempt_id)
        if attempt is None:
            raise ValueError("Combined fit attempt does not exist")
        return attempt

    @staticmethod
    def _require_open(session: PlacementEditSession) -> None:
        if session.status is not PlacementEditSessionStatus.OPEN:
            raise ValueError("Placement edit session is not open")
