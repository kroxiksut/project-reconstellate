from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication
from reconstellate_core.geometry2d import Point2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_lifecycle import ManualEditHistory, ObservedProfileV2
from reconstellate_core.provenance import Parameter
from reconstellate_core.review import ProfileReviewDecision, ProfileReviewOutcome
from reconstellate_core.serialization import (
    coordinate_transform2d_from_dict,
    raster_profile_axis_evidence_from_dict,
    raster_profile_candidate_from_dict,
    raster_region_revision_from_dict,
)
from reconstellate_core.units import LengthUnit
from reconstellate_desktop.profile_review_workspace import (
    ProfileReviewContext,
    ProfileReviewWorkspace,
    ReviewNavigationContext,
)
from reconstellate_desktop.shell.project_session import ProjectSessionToken
from reconstellate_desktop.shell.selection import (
    SelectionContext,
    SelectionKind,
    SelectionStore,
)
from reconstellate_desktop.shell.workspaces import (
    WidgetWorkspaceController,
    WorkspaceCloseDecision,
    WorkspaceCloseReason,
)
from reconstellate_services.profile_review import ProfileReviewService

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


class ReviewRepository:
    def __init__(self) -> None:
        self.decisions: list[ProfileReviewDecision] = []
        self.observed: dict[EntityId, ObservedProfileV2] = {}
        self.histories: list[ManualEditHistory] = []

    def list_review_decisions(self, candidate_id: EntityId) -> tuple[ProfileReviewDecision, ...]:
        return tuple(item for item in self.decisions if item.candidate_id == candidate_id)

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None:
        return self.observed.get(profile_id)

    def save_review_result(
        self,
        decision: ProfileReviewDecision,
        observed: ObservedProfileV2 | None = None,
        history: ManualEditHistory | None = None,
    ) -> None:
        self.decisions.append(decision)
        if observed is not None:
            self.observed[observed.id] = observed
        if history is not None:
            self.histories.append(history)


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    instance = QApplication.instance()
    if not isinstance(instance, QApplication):
        instance = QApplication([])
    return instance


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def review_context(tmp_path: Path) -> ProfileReviewContext:
    image_path = tmp_path / "review.png"
    image = QImage(800, 600, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(image_path))
    return ProfileReviewContext(
        candidate=raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json")),
        coordinate_transform=coordinate_transform2d_from_dict(
            load("coordinate_transform2d_v1.json")
        ),
        raster_bytes=image_path.read_bytes(),
        profile_region=raster_region_revision_from_dict(load("raster_region_revision_v1.json")),
        axis=raster_profile_axis_evidence_from_dict(load("raster_profile_axis_evidence_v1.json")),
    )


def test_review_stage_shows_evidence_and_persists_reversible_decisions(tmp_path: Path) -> None:
    repository = ReviewRepository()
    context = review_context(tmp_path)
    project_id = EntityId("review-project")
    selection = SelectionStore()
    selection.bind_project(project_id)
    navigated: list[tuple[SelectionKind, EntityId]] = []
    widget = ProfileReviewWorkspace(repository, selection_store=selection)
    widget.connect_navigation_requested(lambda kind, entity_id: navigated.append((kind, entity_id)))
    try:
        widget.open_candidate(context)

        assert widget.status_label.text() == "Candidate awaiting review"
        assert "Rank: 1" in widget.details_label.text()
        assert widget.canvas.scene().itemsBoundingRect().width() >= 800

        accepted = widget.accept_profile()
        assert accepted.observed is not None
        assert accepted.observed.profile.id != context.candidate.profile.id
        assert widget.status_label.text() == "Accepted profile"
        widget.open_in_library()
        assert navigated[-1] == (SelectionKind.PROFILE, accepted.observed.id)
        widget.return_to_source()
        assert context.profile_region is not None
        assert navigated[-1] == (SelectionKind.REGION, context.profile_region.region_id)

        widget.note_input.setText("Contour requires another extraction")
        rejected = widget.reject_candidate()
        assert rejected.decision.sequence == 2
        assert rejected.decision.outcome is ProfileReviewOutcome.REJECTED
        assert rejected.decision.note == "Contour requires another extraction"
        assert widget.status_label.text() == "Rejected candidate"
        assert len(repository.decisions) == 2

        reopened = ProfileReviewWorkspace(repository)
        try:
            reopened.open_candidate(context)
            assert reopened.status_label.text() == "Rejected candidate"
        finally:
            reopened.deleteLater()
    finally:
        widget.deleteLater()


def test_review_entity_refresh_reloads_decision_without_replacing_raster(
    tmp_path: Path,
) -> None:
    repository = ReviewRepository()
    context = review_context(tmp_path)
    widget = ProfileReviewWorkspace(repository)
    try:
        widget.open_candidate(context)
        raster_item = widget.canvas._raster_item  # noqa: SLF001
        assert raster_item is not None

        ProfileReviewService().reject(context.candidate, repository, note="external review")
        widget.refresh_entities()

        assert widget.status_label.text() == "Rejected candidate"
        assert widget.canvas._raster_item is raster_item  # noqa: SLF001
        assert not widget.reject_button.isEnabled()
    finally:
        widget.deleteLater()


def test_review_entity_refresh_does_not_replace_active_draft(tmp_path: Path) -> None:
    repository = ReviewRepository()
    context = review_context(tmp_path)
    widget = ProfileReviewWorkspace(repository)
    try:
        widget.open_candidate(context)
        widget.begin_edit()
        before = widget.edit_points
        raster_item = widget.canvas._raster_item  # noqa: SLF001

        ProfileReviewService().reject(context.candidate, repository, note="external review")
        widget.refresh_entities()

        assert widget.edit_points == before
        assert widget.has_active_draft
        assert widget.status_label.text() == "Editing copy — candidate remains immutable"
        assert widget.canvas._raster_item is raster_item  # noqa: SLF001
    finally:
        widget.deleteLater()


def test_pixel_only_review_is_explicit_but_can_be_accepted_for_research(tmp_path: Path) -> None:
    repository = ReviewRepository()
    metric = review_context(tmp_path)
    pixel = replace(
        metric,
        candidate=replace(
            metric.candidate,
            profile=replace(metric.candidate.profile, unit=LengthUnit.PIXEL),
        ),
    )
    widget = ProfileReviewWorkspace(repository)
    try:
        widget.open_candidate(pixel)

        assert pixel.is_pixel_only
        assert "Pixel-only research mode" in widget.details_label.text()
        assert "metric matching" in widget.details_label.text()
        assert widget.accept_button.text() == "Accept uncalibrated profile…"
        assert widget.accept_button.isEnabled()

        accepted = widget.accept_profile()
        assert accepted.observed is not None
        assert accepted.observed.profile.unit is LengthUnit.PIXEL
        assert "uncalibrated pixel-only research profile" in widget.status_label.text()
    finally:
        widget.deleteLater()


def test_acceptance_can_register_library_metadata_in_one_ui_action(tmp_path: Path) -> None:
    class WorkflowStub:
        def __init__(self, repository: ReviewRepository) -> None:
            self.repository = repository
            self.calls: list[dict[str, object]] = []

        def accept_and_register(
            self,
            candidate: Any,
            source_id: Any,
            display_name: Any,
            **kwargs: Any,
        ) -> Any:
            self.calls.append(
                {
                    "source_id": source_id,
                    "display_name": display_name,
                    **kwargs,
                }
            )
            review = ProfileReviewService().accept(
                candidate,
                self.repository,
                edited=kwargs.get("edited"),
                note=kwargs.get("review_note"),
            )
            return SimpleNamespace(review=review, metadata_created=True)

    repository = ReviewRepository()
    workflow = WorkflowStub(repository)
    context = replace(review_context(tmp_path), source_id=EntityId("source-v2-01"))
    widget = ProfileReviewWorkspace(
        repository,
        accepted_workflow=cast(Any, workflow),
    )
    try:
        widget.open_candidate(context)
        widget.profile_name_input.setText("  Bowl profile 12  ")
        widget.profile_tags_input.setText(" Bowl, publication, ")
        widget.profile_notes_input.setText("  Checked locally  ")
        result = widget.accept_profile()

        assert result.observed is not None
        assert workflow.calls == [
            {
                "source_id": context.source_id,
                "display_name": "Bowl profile 12",
                "edited": None,
                "tags": ("Bowl", "publication"),
                "notes": "Checked locally",
                "review_note": None,
            }
        ]
        assert widget.status_label.text() == "Accepted profile and added to library"
    finally:
        widget.deleteLater()


def test_edit_stage_moves_points_undoes_commits_and_accepts_copy(tmp_path: Path) -> None:
    repository = ReviewRepository()
    context = review_context(tmp_path)
    token = ProjectSessionToken(EntityId("review-project"), 7)
    widget = ProfileReviewWorkspace(repository, project_session_token=token)
    original_points = context.candidate.profile.geometry.points
    try:
        widget.open_candidate(context)
        widget.begin_edit()
        assert widget.is_editing
        assert widget.session_owner is not None
        assert widget.session_owner.project_id == token.project_id
        assert widget.session_owner.session_generation == token.generation
        assert widget.session_owner.candidate_id == context.candidate.id
        assert widget.session_owner.evidence_id == context.candidate.evidence_id
        desired = Point2D(original_points[1].x + 2.0, original_points[1].y + 1.0)
        scene_point = context.coordinate_transform.apply_inverse(desired)

        widget.canvas.point_moved.emit(1, QPointF(scene_point.x, scene_point.y))
        assert widget.edit_points is not None
        assert widget.edit_points[1] == desired
        assert widget.undo_button.isEnabled()

        widget.undo_edit()
        assert widget.edit_points == original_points
        widget.redo_edit()
        assert widget.edit_points is not None
        assert widget.edit_points[1] == desired

        widget.canvas.select_point(1)
        widget.insert_after_selected()
        assert widget.edit_points is not None
        assert len(widget.edit_points) == len(original_points) + 1
        widget.remove_selected_point()
        assert widget.edit_points is not None
        assert len(widget.edit_points) == len(original_points)

        committed = widget.finish_edit()
        assert not widget.is_editing
        assert widget.has_committed_edit
        assert len(committed.history.operations) == 3
        assert "acceptance is still required" in widget.status_label.text()

        accepted = widget.accept_profile()
        assert accepted.observed is not None
        assert accepted.observed.profile == committed.profile
        assert repository.histories == [committed.history]
        assert context.candidate.profile.geometry.points == original_points
    finally:
        widget.deleteLater()


def test_dirty_edit_blocks_candidate_navigation_until_discard(tmp_path: Path) -> None:
    repository = ReviewRepository()
    context = review_context(tmp_path)
    widget = ProfileReviewWorkspace(repository)
    try:
        widget.open_candidate(context)
        widget.begin_edit()
        with pytest.raises(ValueError, match="Finish or discard"):
            widget.open_candidate(context)

        widget.discard_edit()
        widget.open_candidate(context)
        assert not widget.is_editing
    finally:
        widget.deleteLater()


def test_review_workspace_exposes_discard_only_close_contract(tmp_path: Path) -> None:
    widget = ProfileReviewWorkspace(ReviewRepository())
    controller = WidgetWorkspaceController(widget)
    try:
        widget.open_candidate(review_context(tmp_path))
        widget.begin_edit()
        assert not widget.has_unsaved_changes
        assert controller.close_request(
            "profile-review", WorkspaceCloseReason.CLOSE_PROJECT
        ) is None
        widget.canvas.select_point(1)
        widget.coordinate_x.setValue(18.0)
        widget.coordinate_y.setValue(-7.0)
        widget.apply_selected_coordinates()
        request = controller.close_request("profile-review", WorkspaceCloseReason.CLOSE_PROJECT)

        assert request is not None and not request.can_save
        assert widget.has_unsaved_changes
        assert not controller.resolve_close(WorkspaceCloseDecision.SAVE)
        assert controller.resolve_close(WorkspaceCloseDecision.DISCARD)
        assert not widget.has_unsaved_changes
    finally:
        widget.deleteLater()


@pytest.mark.parametrize("reason", tuple(WorkspaceCloseReason))
def test_actual_edit_uses_same_dirty_guard_for_every_close_reason(
    tmp_path: Path,
    reason: WorkspaceCloseReason,
) -> None:
    widget = ProfileReviewWorkspace(ReviewRepository())
    controller = WidgetWorkspaceController(widget)
    try:
        widget.open_candidate(review_context(tmp_path))
        widget.begin_edit()
        widget.canvas.select_point(1)
        widget.coordinate_x.setValue(19.0)
        widget.coordinate_y.setValue(-9.0)
        widget.apply_selected_coordinates()

        request = controller.close_request("profile-review", reason)
        assert request is not None
        assert request.reason is reason
        assert not request.can_save
        assert not controller.resolve_close(WorkspaceCloseDecision.CANCEL)
        assert widget.has_unsaved_changes
    finally:
        widget.deleteLater()


def test_active_draft_and_dirty_state_have_distinct_action_guards(tmp_path: Path) -> None:
    project_id = EntityId("review-project")
    selection = SelectionStore()
    selection.bind_project(project_id)
    context = review_context(tmp_path)
    widget = ProfileReviewWorkspace(ReviewRepository(), selection_store=selection)
    try:
        widget.open_candidate(context)
        cast(Any, widget)._navigation = ReviewNavigationContext(
            context.profile_region.page_id if context.profile_region else EntityId("page"),
            (EntityId("previous"), context.candidate.id, EntityId("next")),
            1,
        )
        widget._refresh_actions()
        assert widget.previous_button.isEnabled()
        assert widget.next_button.isEnabled()
        assert widget.return_source_button.isEnabled()

        widget.begin_edit()
        assert widget.has_active_draft
        assert not widget.has_unsaved_changes
        assert not widget.finish_button.isEnabled()
        assert not widget.accept_button.isEnabled()
        assert not widget.reject_button.isEnabled()
        assert not widget.edit_button.isEnabled()
        assert not widget.previous_button.isEnabled()
        assert not widget.next_button.isEnabled()
        assert not widget.return_source_button.isEnabled()
        assert widget.show_provenance_button.isEnabled()
        assert "active draft" in widget.reject_button.toolTip()
        assert "active draft" in widget.next_button.toolTip()

        other = SelectionContext(
            project_id,
            SelectionKind.CANDIDATE,
            (EntityId("other-candidate"),),
            EntityId("other-candidate"),
            "test",
        )
        with pytest.raises(ValueError, match="Finish or discard"):
            widget.apply_selection(other)

        widget.canvas.select_point(1)
        widget.coordinate_x.setValue(21.0)
        widget.coordinate_y.setValue(-10.0)
        widget.apply_selected_coordinates()
        assert widget.has_unsaved_changes
        assert widget.finish_button.isEnabled()

        widget.undo_edit()
        assert not widget.has_unsaved_changes
        assert widget.redo_button.isEnabled()
        assert not widget.reject_button.isEnabled()
        assert not widget.next_button.isEnabled()

        widget.redo_edit()
        assert widget.has_unsaved_changes
        widget.finish_edit()
        assert widget.has_active_draft
        assert widget.has_unsaved_changes
        assert widget.accept_button.isEnabled()
        assert not widget.reject_button.isEnabled()
        assert not widget.edit_button.isEnabled()
        with pytest.raises(ValueError, match="Accept or discard"):
            widget.begin_edit()

        widget.accept_profile()
        assert not widget.has_active_draft
        assert not widget.has_unsaved_changes
    finally:
        widget.deleteLater()


def test_discard_resets_session_owner_history_and_action_state(tmp_path: Path) -> None:
    context = review_context(tmp_path)
    widget = ProfileReviewWorkspace(ReviewRepository())
    try:
        widget.open_candidate(context)
        widget.begin_edit()
        widget.canvas.select_point(1)
        widget.coordinate_x.setValue(22.0)
        widget.coordinate_y.setValue(-11.0)
        widget.apply_selected_coordinates()
        assert widget.session_owner is not None
        assert widget.undo_button.isEnabled()

        widget.discard_edit()

        assert widget.session_owner is None
        assert widget.edit_points is None
        assert not widget.has_active_draft
        assert not widget.has_unsaved_changes
        assert widget.draft_details_label.text() == "Draft: none"
        assert widget.edit_button.isEnabled()
        assert widget.reject_button.isEnabled()
        assert not widget.undo_button.isEnabled()
        assert not widget.redo_button.isEnabled()
        assert context.candidate.profile.geometry.points == (
            Point2D(0.0, 0.0),
            Point2D(12.5, -4.0),
        )
    finally:
        widget.deleteLater()


def test_rejected_candidate_leaves_default_queue_but_remains_reopenable(
    tmp_path: Path,
) -> None:
    repository = ReviewRepository()
    context = review_context(tmp_path)
    other_candidate = replace(context.candidate, id=EntityId("candidate-v2-02"))

    class QueryStub:
        def list_candidate_reviews(
            self,
            _page_id: EntityId,
            *,
            include_rejected: bool = False,
        ) -> tuple[Any, ...]:
            records = []
            for candidate in (context.candidate, other_candidate):
                decisions = repository.list_review_decisions(candidate.id)
                rejected = bool(
                    decisions
                    and decisions[-1].outcome is ProfileReviewOutcome.REJECTED
                )
                if rejected and not include_rejected:
                    continue
                records.append(SimpleNamespace(candidate=candidate))
            return tuple(records)

    widget = ProfileReviewWorkspace(
        repository,
        query_service=cast(Any, QueryStub()),
    )
    opened: list[EntityId] = []
    try:
        widget.open_candidate(context)
        cast(Any, widget)._rebuild_navigation()
        assert widget.navigation_context == ReviewNavigationContext(
            context.profile_region.page_id if context.profile_region else EntityId("page"),
            (context.candidate.id, other_candidate.id),
            0,
        )

        widget.reject_candidate()

        navigation = widget.navigation_context
        assert navigation is not None
        assert navigation.candidate_ids == (other_candidate.id,)
        assert navigation.active_index is None
        assert widget.review_next_button.isEnabled()
        cast(Any, widget)._open_candidate_id = opened.append
        widget.review_next_button.click()
        assert opened == [other_candidate.id]

        widget.show_rejected.setChecked(True)
        navigation = widget.navigation_context
        assert navigation is not None
        assert navigation.candidate_ids == (context.candidate.id, other_candidate.id)
        assert navigation.active_index == 0
        assert navigation.include_rejected
    finally:
        widget.deleteLater()


def test_numeric_edit_stale_guard_and_retryable_storage_failure(tmp_path: Path) -> None:
    class FailingRepository(ReviewRepository):
        def save_review_result(
            self,
            decision: ProfileReviewDecision,
            observed: ObservedProfileV2 | None = None,
            history: ManualEditHistory | None = None,
        ) -> None:
            raise RuntimeError("storage unavailable")

    context = review_context(tmp_path)
    stale_widget = ProfileReviewWorkspace(ReviewRepository())
    try:
        stale_widget.open_candidate(
            replace(context, is_stale=True, stale_reason="ROI revision changed")
        )
        assert not stale_widget.accept_button.isEnabled()
        assert not stale_widget.edit_button.isEnabled()
        assert stale_widget.reject_button.isEnabled()
        with pytest.raises(ValueError, match="stale candidate"):
            stale_widget.accept_profile()
    finally:
        stale_widget.deleteLater()

    widget = ProfileReviewWorkspace(FailingRepository())
    try:
        widget.open_candidate(context)
        widget.begin_edit()
        widget.canvas.select_point(1)
        widget.coordinate_x.setValue(18.25)
        widget.coordinate_y.setValue(-7.5)
        widget.apply_selected_coordinates()
        assert widget.edit_points is not None
        assert widget.edit_points[1] == Point2D(18.25, -7.5)
        widget.finish_edit()

        with pytest.raises(RuntimeError, match="storage unavailable"):
            widget.accept_profile()
        assert widget.has_committed_edit
        assert context.candidate.profile.geometry.points[1] != Point2D(18.25, -7.5)
    finally:
        widget.deleteLater()


def test_missing_raster_keeps_review_inspectable_but_read_only(tmp_path: Path) -> None:
    context = replace(
        review_context(tmp_path),
        raster_bytes=None,
        raster_unavailable_reason="Source is missing; raster preview is unavailable",
    )
    widget = ProfileReviewWorkspace(ReviewRepository())
    try:
        widget.open_candidate(context)

        assert "Source is missing" in widget.details_label.text()
        assert not widget.accept_button.isEnabled()
        assert not widget.reject_button.isEnabled()
        assert not widget.edit_button.isEnabled()
        assert "relink" in widget.accept_button.toolTip()
        with pytest.raises(ValueError, match="Raster evidence is unavailable"):
            widget.accept_profile()
        with pytest.raises(ValueError, match="Raster evidence is unavailable"):
            widget.reject_candidate()
        with pytest.raises(ValueError, match="Raster evidence is unavailable"):
            widget.begin_edit()
    finally:
        widget.deleteLater()


def test_review_presentation_state_round_trips_without_domain_writes() -> None:
    repository = ReviewRepository()
    first = ProfileReviewWorkspace(repository)
    second = ProfileReviewWorkspace(repository)
    try:
        first.show_rejected.setChecked(True)
        first.candidate_visible.setChecked(False)
        first.candidate_solo.setChecked(True)
        first.accepted_visible.setChecked(False)
        first.raster_opacity.setValue(42)
        first.vector_opacity.setValue(73)

        second.restore_workspace_state(first.export_workspace_state())

        assert second.show_rejected.isChecked()
        assert not second.candidate_visible.isChecked()
        assert second.candidate_solo.isChecked()
        assert not second.accepted_visible.isChecked()
        assert second.raster_opacity.value() == 42
        assert second.vector_opacity.value() == 73
        assert repository.decisions == []

        second.restore_workspace_state({"raster_opacity": "invalid", "vector_opacity": "500"})
        assert second.raster_opacity.value() == 42
        assert second.vector_opacity.value() == 100
    finally:
        first.deleteLater()
        second.deleteLater()


def test_stale_candidate_presents_frozen_lineage_and_provenance(tmp_path: Path) -> None:
    context = replace(
        review_context(tmp_path),
        is_stale=True,
        stale_reason="calibration revision changed",
        source_id=EntityId("source-v2-01"),
        page_id=EntityId("page-v2-01"),
        profile_region_revision_id=EntityId("profile-region-revision-v2-01"),
        axis_revision_id=EntityId("profile-axis-revision-v2-01"),
        calibration_revision_id=EntityId("calibration-revision-v2-01"),
        run_id=EntityId("digitisation-run-v2-01"),
        run_parameters=(Parameter("threshold", 127),),
        run_started_at=datetime(2026, 1, 6, tzinfo=UTC),
        run_completed_at=datetime(2026, 1, 6, 0, 0, 1, tzinfo=UTC),
    )
    widget = ProfileReviewWorkspace(ReviewRepository())
    try:
        widget.open_candidate(context)

        details = widget.details_label.text()
        assert "Page: page-v2-01" in details
        assert "Profile ROI revision: profile-region-revision-v2-01" in details
        assert "Axis revision: profile-axis-revision-v2-01" in details
        assert "frozen revision calibration-revision-v2-01" in details
        assert "Changed dependency: calibration revision changed" in widget.provenance_label.text()
        assert "threshold=127" in widget.provenance_label.text()
        assert widget.provenance_label.isHidden()

        widget.show_provenance_button.click()
        assert not widget.provenance_label.isHidden()
        assert widget.show_provenance_button.text() == "Hide provenance"
    finally:
        widget.deleteLater()


def test_review_source_actions_use_explicit_selection_origins(tmp_path: Path) -> None:
    selection = SelectionStore()
    selection.bind_project(EntityId("review-project"))
    widget = ProfileReviewWorkspace(ReviewRepository(), selection_store=selection)
    context = review_context(tmp_path)
    try:
        widget.open_candidate(context)
        assert widget.run_again_button.isEnabled()
        assert widget.reveal_evidence_button.isEnabled()

        widget.reveal_evidence()
        assert selection.current is not None
        assert selection.current.kind is SelectionKind.REGION
        assert selection.current.origin == "profile-review.reveal-evidence"

        widget.run_again()
        assert selection.current is not None
        assert selection.current.origin == "profile-review.run-again"
    finally:
        widget.deleteLater()


def test_draft_and_accepted_presentations_keep_parent_and_history(tmp_path: Path) -> None:
    widget = ProfileReviewWorkspace(ReviewRepository())
    context = review_context(tmp_path)
    try:
        widget.open_candidate(context)
        widget.begin_edit()
        draft = widget.draft_details_label.text()
        assert "temporary editor session · clean · valid" in draft
        assert f"Parent candidate: {context.candidate.id}" in draft
        assert "2 points · 1 segments · open" in draft
        assert "undo no · redo no" in draft
        assert widget.show_parent_button.isEnabled()

        widget.canvas.select_point(1)
        widget.coordinate_x.setValue(20.0)
        widget.coordinate_y.setValue(-8.0)
        widget.apply_selected_coordinates()
        assert "temporary editor session · dirty · valid" in widget.draft_details_label.text()
        assert "undo yes · redo no" in widget.draft_details_label.text()

        committed = widget.finish_edit()
        assert "committed manual edit" in widget.draft_details_label.text()
        assert str(committed.history.id) in widget.draft_details_label.text()

        result = widget.accept_profile()
        assert result.observed is not None
        accepted = widget.accepted_details_label.text()
        assert f"Accepted profile: {result.observed.id}" in accepted
        assert "Kind: accepted observed profile" in accepted
        assert f"Parent candidate/backend: {context.candidate.id}" in accepted
        assert f"Manual history: {committed.history.id}" in accepted
        assert not widget.create_derivative_button.isEnabled()
        assert "immutable" in widget.create_derivative_button.toolTip()
        assert not widget.matching_button.isEnabled()
        assert not widget.placement_button.isEnabled()
    finally:
        widget.deleteLater()


def test_accepted_presentation_reads_authoritative_library_metadata(tmp_path: Path) -> None:
    collection_id = EntityId("collection-01")

    class LibraryStub:
        def __init__(self) -> None:
            self.item: Any = None

        def list_collections(self) -> tuple[Any, ...]:
            return (SimpleNamespace(collection_id=collection_id, name="Publication set"),)

        def get(self, _profile_id: EntityId) -> Any:
            return self.item

        def set_membership(
            self,
            selected_collection_id: EntityId,
            _profile_id: EntityId,
            *,
            active: bool,
        ) -> None:
            assert selected_collection_id == collection_id
            assert active
            self.item = SimpleNamespace(
                metadata=self.item.metadata,
                observed=self.item.observed,
                collection_ids=(collection_id,),
            )

    class WorkflowStub:
        def __init__(self, repository: ReviewRepository, library: LibraryStub) -> None:
            self.repository = repository
            self.library = library

        def accept_and_register(
            self,
            candidate: Any,
            source_id: Any,
            display_name: Any,
            **kwargs: Any,
        ) -> Any:
            review = ProfileReviewService().accept(candidate, self.repository)
            assert review.observed is not None
            metadata = SimpleNamespace(
                display_name=display_name,
                tags=("publication", "rim"),
                notes="Checked for catalogue",
            )
            self.library.item = SimpleNamespace(
                metadata=metadata,
                observed=review.observed,
                collection_ids=(),
            )
            return SimpleNamespace(review=review, metadata=metadata, metadata_created=True)

    repository = ReviewRepository()
    library = LibraryStub()
    workflow = WorkflowStub(repository, library)
    context = replace(review_context(tmp_path), source_id=EntityId("source-v2-01"))
    widget = ProfileReviewWorkspace(
        repository,
        accepted_workflow=cast(Any, workflow),
        library_service=cast(Any, library),
    )
    try:
        widget.open_candidate(context)
        widget.profile_name_input.setText("Catalogue rim")
        widget.collection_selector.setCurrentIndex(1)
        widget.accept_profile()

        accepted = widget.accepted_details_label.text()
        assert "Catalogue rim" in accepted
        assert "Tags: publication, rim" in accepted
        assert "Notes: Checked for catalogue" in accepted
        assert "Collections: Publication set" in accepted
    finally:
        widget.deleteLater()
