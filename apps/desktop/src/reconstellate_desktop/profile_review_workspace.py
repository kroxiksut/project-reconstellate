"""Qt adapter for explicit raster-candidate review and edit-copy workflows."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from reconstellate_core.digitisation import RasterProfileCandidate
from reconstellate_core.frames import CoordinateTransform2D
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_lifecycle import ObservedProfileV2
from reconstellate_core.provenance import Parameter
from reconstellate_core.raster import RasterProfileAxisEvidence, RasterRegionRevision
from reconstellate_core.review import ProfileReviewDecision, ProfileReviewOutcome
from reconstellate_core.staleness import RasterEvidenceStaleReason
from reconstellate_core.units import LengthUnit
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.accepted_profile_workflow import (
    AcceptedProfileWorkflowService,
)
from reconstellate_services.profile_editing import (
    EditedProfileResult,
    ProfileEditingService,
    ProfileEditSession,
)
from reconstellate_services.profile_review import ProfileReviewResult, ProfileReviewService
from reconstellate_services.repositories import ProfileReviewRepository
from reconstellate_services.source_workspace import (
    CandidateReviewSnapshot,
    CandidateReviewStatus,
    SourcePageWorkspaceService,
)

from reconstellate_desktop.localization import tr
from reconstellate_desktop.shell.project_session import ProjectSessionToken
from reconstellate_desktop.shell.selection import SelectionContext, SelectionKind, SelectionStore

CANDIDATE_COLOUR = QColor("#d89216")
DRAFT_COLOUR = QColor("#8b5cf6")
ACCEPTED_COLOUR = QColor("#16a34a")
ROI_COLOUR = QColor("#27c2d1")
AXIS_COLOUR = QColor("#d946ef")

STALE_REASON_LABELS = {
    RasterEvidenceStaleReason.SOURCE_IDENTITY_CHANGED: "source identity changed",
    RasterEvidenceStaleReason.PAGE_IDENTITY_CHANGED: "page identity changed",
    RasterEvidenceStaleReason.PROFILE_REGION_REVISION_CHANGED: "profile ROI revision changed",
    RasterEvidenceStaleReason.CALIBRATION_REVISION_CHANGED: "calibration revision changed",
    RasterEvidenceStaleReason.AXIS_REVISION_CHANGED: "profile axis revision changed",
    RasterEvidenceStaleReason.RESULT_CONTRACT_INCOMPATIBLE: "result contract changed",
}


@dataclass(frozen=True, slots=True)
class ProfileReviewContext:
    candidate: RasterProfileCandidate
    coordinate_transform: CoordinateTransform2D
    source_id: EntityId | None = None
    raster_bytes: bytes | None = None
    profile_region: RasterRegionRevision | None = None
    axis: RasterProfileAxisEvidence | None = None
    is_stale: bool = False
    stale_reason: str | None = None
    backend_id: str | None = None
    backend_version: str | None = None
    page_id: EntityId | None = None
    profile_region_revision_id: EntityId | None = None
    axis_revision_id: EntityId | None = None
    calibration_revision_id: EntityId | None = None
    run_id: EntityId | None = None
    run_parameters: tuple[Parameter, ...] = ()
    run_started_at: datetime | None = None
    run_completed_at: datetime | None = None
    raster_unavailable_reason: str | None = None

    def __post_init__(self) -> None:
        if self.coordinate_transform.target_frame_id != self.candidate.profile.coordinate_frame_id:
            raise ValueError("Review transform target must match the candidate profile frame")
        if self.axis is not None and self.axis.profile_region_revision_id != (
            None if self.profile_region is None else self.profile_region.revision_id
        ):
            raise ValueError("Review axis must belong to the displayed profile-region revision")
        if self.is_stale and not self.stale_reason:
            raise ValueError("A stale review context requires a reason")
        if not self.is_stale and self.stale_reason is not None:
            raise ValueError("A current review context must not carry a stale reason")

    @property
    def is_pixel_only(self) -> bool:
        return self.candidate.profile.unit is LengthUnit.PIXEL


@dataclass(frozen=True, slots=True)
class ReviewNavigationContext:
    page_id: EntityId
    candidate_ids: tuple[EntityId, ...]
    active_index: int | None
    include_rejected: bool = False

    def __post_init__(self) -> None:
        if self.active_index is not None and not 0 <= self.active_index < len(self.candidate_ids):
            raise ValueError("Review navigation index must point into the candidate queue")


@dataclass(frozen=True, slots=True)
class EditorSessionOwnership:
    project_id: EntityId | None
    session_generation: int | None
    candidate_id: EntityId
    evidence_id: EntityId


class _ControlPointItem(QGraphicsEllipseItem):
    def __init__(self, index: int, point: QPointF, moved) -> None:
        super().__init__(QRectF(-5.0, -5.0, 10.0, 10.0))
        self.index = index
        self._moved = moved
        self.setPos(point)
        self.setPen(QPen(DRAFT_COLOUR, 2.0))
        self.setBrush(QColor("white"))
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
        )
        self.setZValue(10.0)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        super().mouseReleaseEvent(event)
        self._moved(self.index, self.scenePos())


class ProfileReviewCanvas(QGraphicsView):
    """Evidence canvas with immutable and editable profile layers."""

    point_moved = Signal(int, object)
    nudge_requested = Signal(float, float)
    remove_requested = Signal()
    cancel_preview_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self._raster_item: QGraphicsPixmapItem | None = None
        self._candidate_item: QGraphicsPathItem | None = None
        self._draft_item: QGraphicsPathItem | None = None
        self._accepted_item: QGraphicsPathItem | None = None
        self._control_points: list[_ControlPointItem] = []

    def set_evidence(self, context: ProfileReviewContext) -> None:
        self.scene().clear()
        self._control_points.clear()
        self._raster_item = None
        if context.raster_bytes:
            image = QImage.fromData(context.raster_bytes)
            if image.isNull():
                raise ValueError("Raster evidence is not a supported image")
            self._raster_item = self.scene().addPixmap(QPixmap.fromImage(image))
        if context.profile_region is not None:
            region = context.profile_region
            roi = QGraphicsRectItem(
                QRectF(
                    region.top_left.x,
                    region.top_left.y,
                    region.bottom_right.x - region.top_left.x,
                    region.bottom_right.y - region.top_left.y,
                )
            )
            roi.setPen(QPen(ROI_COLOUR, 2.0, Qt.PenStyle.DashLine))
            roi.setZValue(2.0)
            self.scene().addItem(roi)
        if context.axis is not None:
            axis = context.axis
            item = self.scene().addLine(
                axis.pixel_start.x,
                axis.pixel_start.y,
                axis.pixel_end.x,
                axis.pixel_end.y,
                QPen(AXIS_COLOUR, 2.0, Qt.PenStyle.DashDotLine),
            )
            item.setZValue(3.0)
        self._candidate_item = self._add_curve(
            self._scene_points(context.candidate.profile, context.coordinate_transform),
            QPen(CANDIDATE_COLOUR, 3.0),
            4.0,
            context.candidate.profile.geometry.closed,
        )
        bounds = self.scene().itemsBoundingRect()
        self.scene().setSceneRect(bounds.adjusted(-15.0, -15.0, 15.0, 15.0))
        if not bounds.isEmpty():
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def show_draft(
        self,
        profile: Profile2D,
        transform: CoordinateTransform2D,
        *,
        editable: bool,
    ) -> None:
        self._remove_item(self._draft_item)
        self._draft_item = self._add_curve(
            self._scene_points(profile, transform),
            QPen(DRAFT_COLOUR, 3.0, Qt.PenStyle.DotLine),
            6.0,
            profile.geometry.closed,
        )
        self._clear_control_points()
        if editable:
            for index, point in enumerate(self._scene_points(profile, transform)):
                item = _ControlPointItem(index, point, self.point_moved.emit)
                self.scene().addItem(item)
                self._control_points.append(item)

    def clear_draft(self) -> None:
        self._remove_item(self._draft_item)
        self._draft_item = None
        self._clear_control_points()

    def show_accepted(
        self,
        observed: ObservedProfileV2 | None,
        transform: CoordinateTransform2D,
    ) -> None:
        self._remove_item(self._accepted_item)
        self._accepted_item = None
        if observed is not None:
            self._accepted_item = self._add_curve(
                self._scene_points(observed.profile, transform),
                QPen(ACCEPTED_COLOUR, 4.0),
                8.0,
                observed.profile.geometry.closed,
            )

    def set_candidate_visible(self, visible: bool) -> None:
        if self._candidate_item is not None:
            self._candidate_item.setVisible(visible)

    def set_raster_opacity(self, opacity: float) -> None:
        if self._raster_item is not None:
            self._raster_item.setOpacity(min(max(opacity, 0.0), 1.0))

    def set_vector_opacity(self, opacity: float) -> None:
        bounded = min(max(opacity, 0.0), 1.0)
        for item in (self._candidate_item, self._draft_item, self._accepted_item):
            if item is not None:
                item.setOpacity(bounded)

    def set_accepted_visible(self, visible: bool) -> None:
        if self._accepted_item is not None:
            self._accepted_item.setVisible(visible)

    def fit_candidate(self) -> None:
        if self._candidate_item is not None and not self._candidate_item.boundingRect().isEmpty():
            self.fitInView(
                self._candidate_item.sceneBoundingRect().adjusted(-10.0, -10.0, 10.0, 10.0),
                Qt.AspectRatioMode.KeepAspectRatio,
            )

    def magnify_candidate(self) -> None:
        self.fit_candidate()
        self.scale(1.75, 1.75)

    def selected_point_indexes(self) -> tuple[int, ...]:
        return tuple(item.index for item in self._control_points if item.isSelected())

    def select_point(self, index: int) -> None:
        for item in self._control_points:
            item.setSelected(item.index == index)

    def select_points(self, indexes: tuple[int, ...]) -> None:
        for item in self._control_points:
            item.setSelected(item.index in indexes)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        direction = {
            int(Qt.Key.Key_Left): (-1.0, 0.0),
            int(Qt.Key.Key_Right): (1.0, 0.0),
            int(Qt.Key.Key_Up): (0.0, 1.0),
            int(Qt.Key.Key_Down): (0.0, -1.0),
        }.get(event.key())
        if direction is not None and self.selected_point_indexes():
            multiplier = 10.0 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1.0
            self.nudge_requested.emit(
                direction[0] * multiplier,
                direction[1] * multiplier,
            )
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_requested.emit()
            event.accept()
            return
        if event.key() == int(Qt.Key.Key_Escape):
            self.cancel_preview_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        factor = 1.15 if event.angleDelta().y() > 0 else 1.0 / 1.15
        self.scale(factor, factor)

    @staticmethod
    def _scene_points(
        profile: Profile2D,
        transform: CoordinateTransform2D,
    ) -> tuple[QPointF, ...]:
        return tuple(
            QPointF(point.x, point.y)
            for point in (
                transform.apply_inverse(profile_point) for profile_point in profile.geometry.points
            )
        )

    def _add_curve(
        self,
        points: tuple[QPointF, ...],
        pen: QPen,
        z_value: float,
        closed: bool,
    ) -> QGraphicsPathItem:
        path = QPainterPath(points[0])
        for point in points[1:]:
            path.lineTo(point)
        if closed:
            path.closeSubpath()
        item = self.scene().addPath(path, pen)
        item.setZValue(z_value)
        return item

    def _clear_control_points(self) -> None:
        for item in self._control_points:
            self.scene().removeItem(item)
        self._control_points.clear()

    def _remove_item(self, item: QGraphicsItem | None) -> None:
        if item is not None and item.scene() is self.scene():
            self.scene().removeItem(item)


class ProfileReviewWorkspace(QWidget):
    """Review one immutable candidate and optionally edit a copy before acceptance."""

    decision_changed = Signal(object)
    navigation_requested = Signal(object, object)
    entities_changed = Signal()

    def __init__(
        self,
        repository: ProfileReviewRepository,
        *,
        review_service: ProfileReviewService | None = None,
        editing_service: ProfileEditingService | None = None,
        accepted_workflow: AcceptedProfileWorkflowService | None = None,
        library_service: AcceptedProfileLibraryService | None = None,
        query_service: SourcePageWorkspaceService | None = None,
        selection_store: SelectionStore | None = None,
        project_session_token: ProjectSessionToken | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._repository = repository
        self._review_service = review_service or ProfileReviewService()
        self._editing_service = editing_service or ProfileEditingService()
        self._accepted_workflow = accepted_workflow
        self._library_service = library_service
        self._query_service = query_service
        self._selection_store = selection_store
        self._project_session_token = project_session_token
        self._context: ProfileReviewContext | None = None
        self._navigation: ReviewNavigationContext | None = None
        self._session: ProfileEditSession | None = None
        self._session_owner: EditorSessionOwnership | None = None
        self._committed_edit: EditedProfileResult | None = None
        self._accepted: ObservedProfileV2 | None = None
        self._current_decision: ProfileReviewDecision | None = None

        self.canvas = ProfileReviewCanvas()
        self.canvas.point_moved.connect(self._move_control_point)
        self.canvas.nudge_requested.connect(self._nudge_selected)
        self.canvas.remove_requested.connect(self.remove_selected_point)
        self.canvas.cancel_preview_requested.connect(self._cancel_preview)
        self.status_label = QLabel(tr("profile_review_workspace.no_candidate_selected"))
        self.details_label = QLabel()
        self.details_label.setWordWrap(True)
        self.provenance_label = QLabel()
        self.provenance_label.setWordWrap(True)
        self.provenance_label.setVisible(False)
        self.draft_details_label = QLabel(tr("profile_review_workspace.draft_none"))
        self.draft_details_label.setWordWrap(True)
        self.accepted_details_label = QLabel(tr("profile_review_workspace.accepted_profile_none"))
        self.accepted_details_label.setWordWrap(True)
        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText(tr("profile_review_workspace.optional_review_note"))
        self.profile_name_input = QLineEdit()
        self.profile_name_input.setPlaceholderText(
            tr("profile_review_workspace.library_display_name")
        )
        self.profile_tags_input = QLineEdit()
        self.profile_tags_input.setPlaceholderText(
            tr("profile_review_workspace.library_tags_comma_separated")
        )
        self.profile_notes_input = QLineEdit()
        self.profile_notes_input.setPlaceholderText(
            tr("profile_review_workspace.optional_library_notes")
        )
        self.profile_kind_label = QLabel(
            tr("profile_review_workspace.kind_accepted_observed_profile")
        )
        self.collection_selector = QComboBox()
        self.collection_selector.addItem(tr("profile_review_workspace.no_collection"), None)
        if self._library_service is not None:
            for collection in self._library_service.list_collections():
                self.collection_selector.addItem(collection.name, str(collection.collection_id))
        self.coordinate_x = QDoubleSpinBox()
        self.coordinate_y = QDoubleSpinBox()
        for field in (self.coordinate_x, self.coordinate_y):
            field.setRange(-1_000_000_000.0, 1_000_000_000.0)
            field.setDecimals(6)
        self.apply_coordinate_button = QPushButton(
            tr("profile_review_workspace.apply_point_coordinates")
        )
        self.accept_button = QPushButton(tr("profile_review_workspace.accept_profile"))
        self.reject_button = QPushButton(tr("profile_review_workspace.reject"))
        self.edit_button = QPushButton(tr("profile_review_workspace.edit_copy"))
        self.undo_button = QPushButton(tr("profile_review_workspace.undo"))
        self.redo_button = QPushButton(tr("profile_review_workspace.redo"))
        self.insert_button = QPushButton(tr("profile_review_workspace.insert_after"))
        self.remove_button = QPushButton(tr("profile_review_workspace.remove_point"))
        self.finish_button = QPushButton(tr("profile_review_workspace.finish_editing"))
        self.discard_button = QPushButton(tr("profile_review_workspace.discard_changes"))
        self.smoothing_button = QPushButton(tr("profile_review_workspace.smoothing_unavailable"))
        self.smoothing_button.setEnabled(False)
        self.previous_button = QPushButton(tr("profile_review_workspace.previous_candidate"))
        self.next_button = QPushButton(tr("profile_review_workspace.next_candidate"))
        self.show_rejected = QCheckBox(tr("profile_review_workspace.show_rejected_candidates"))
        self.candidate_visible = QCheckBox(tr("profile_review_workspace.candidate_visible"))
        self.candidate_visible.setChecked(True)
        self.candidate_solo = QCheckBox(tr("profile_review_workspace.candidate_solo"))
        self.accepted_visible = QCheckBox(
            tr("profile_review_workspace.accepted_comparison_visible")
        )
        self.accepted_visible.setChecked(True)
        self.raster_opacity = QSlider(Qt.Orientation.Horizontal)
        self.raster_opacity.setRange(0, 100)
        self.raster_opacity.setValue(100)
        self.vector_opacity = QSlider(Qt.Orientation.Horizontal)
        self.vector_opacity.setRange(0, 100)
        self.vector_opacity.setValue(100)
        self.fit_candidate_button = QPushButton(tr("profile_review_workspace.fit_candidate"))
        self.magnifier_button = QPushButton(tr("profile_review_workspace.magnify_candidate"))
        self.open_library_button = QPushButton(tr("profile_review_workspace.open_in_library"))
        self.return_source_button = QPushButton(tr("profile_review_workspace.return_to_source_roi"))
        self.review_next_button = QPushButton(tr("profile_review_workspace.review_next"))
        self.run_again_button = QPushButton(
            tr("profile_review_workspace.run_again_from_source_roi")
        )
        self.show_provenance_button = QPushButton(tr("profile_review_workspace.show_provenance"))
        self.show_provenance_button.setCheckable(True)
        self.reveal_evidence_button = QPushButton(
            tr("profile_review_workspace.reveal_source_evidence")
        )
        self.show_parent_button = QPushButton(tr("profile_review_workspace.show_parent_candidate"))
        self.create_derivative_button = QPushButton(
            tr("profile_review_workspace.create_editable_derivative")
        )
        self.matching_button = QPushButton(tr("profile_review_workspace.matching_unavailable"))
        self.matching_button.setEnabled(False)
        self.matching_button.setToolTip(
            tr("profile_review_workspace.profile_matching_is_not_connected_to_review_yet")
        )
        self.placement_button = QPushButton(tr("profile_review_workspace.3d_placement_unavailable"))
        self.placement_button.setEnabled(False)
        self.placement_button.setToolTip(
            tr("profile_review_workspace.3d_placement_requires_a_future_application_workflow")
        )

        self.accept_button.clicked.connect(self.accept_profile)
        self.reject_button.clicked.connect(self.reject_candidate)
        self.edit_button.clicked.connect(self.begin_edit)
        self.undo_button.clicked.connect(self.undo_edit)
        self.redo_button.clicked.connect(self.redo_edit)
        self.insert_button.clicked.connect(self.insert_after_selected)
        self.remove_button.clicked.connect(self.remove_selected_point)
        self.finish_button.clicked.connect(self.finish_edit)
        self.discard_button.clicked.connect(self.discard_edit)
        self.apply_coordinate_button.clicked.connect(self.apply_selected_coordinates)
        self.previous_button.clicked.connect(self.previous_candidate)
        self.next_button.clicked.connect(self.next_candidate)
        self.show_rejected.toggled.connect(self._rebuild_navigation)
        self.candidate_visible.toggled.connect(self.canvas.set_candidate_visible)
        self.candidate_solo.toggled.connect(self._set_candidate_solo)
        self.accepted_visible.toggled.connect(self.canvas.set_accepted_visible)
        self.raster_opacity.valueChanged.connect(
            lambda value: self.canvas.set_raster_opacity(value / 100.0)
        )
        self.vector_opacity.valueChanged.connect(
            lambda value: self.canvas.set_vector_opacity(value / 100.0)
        )
        self.fit_candidate_button.clicked.connect(self.canvas.fit_candidate)
        self.magnifier_button.clicked.connect(self.canvas.magnify_candidate)
        self.open_library_button.clicked.connect(self.open_in_library)
        self.return_source_button.clicked.connect(self.return_to_source)
        self.review_next_button.clicked.connect(self.next_candidate)
        self.run_again_button.clicked.connect(self.run_again)
        self.show_provenance_button.toggled.connect(self._toggle_provenance)
        self.reveal_evidence_button.clicked.connect(self.reveal_evidence)
        self.show_parent_button.clicked.connect(self.show_parent_candidate)
        self.canvas.scene().selectionChanged.connect(self._sync_coordinate_fields)
        self._undo_shortcut = QShortcut(QKeySequence.StandardKey.Undo, self.canvas)
        self._redo_shortcut = QShortcut(QKeySequence.StandardKey.Redo, self.canvas)
        self._undo_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._redo_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._undo_shortcut.activated.connect(self._undo_if_available)
        self._redo_shortcut.activated.connect(self._redo_if_available)

        inspector = QWidget()
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.addWidget(self.status_label)
        inspector_layout.addWidget(self.details_label)
        inspector_layout.addWidget(self.provenance_label)
        inspector_layout.addWidget(self.draft_details_label)
        inspector_layout.addWidget(self.accepted_details_label)
        inspector_layout.addWidget(self.note_input)
        inspector_layout.addWidget(self.profile_name_input)
        inspector_layout.addWidget(self.profile_tags_input)
        inspector_layout.addWidget(self.profile_notes_input)
        inspector_layout.addWidget(self.profile_kind_label)
        inspector_layout.addWidget(self.collection_selector)
        inspector_layout.addWidget(self.show_rejected)
        inspector_layout.addWidget(self.candidate_visible)
        inspector_layout.addWidget(self.candidate_solo)
        inspector_layout.addWidget(self.accepted_visible)
        inspector_layout.addWidget(QLabel(tr("profile_review_workspace.raster_opacity")))
        inspector_layout.addWidget(self.raster_opacity)
        inspector_layout.addWidget(QLabel(tr("profile_review_workspace.vector_opacity")))
        inspector_layout.addWidget(self.vector_opacity)
        inspector_layout.addWidget(QLabel(tr("profile_review_workspace.selected_point_x")))
        inspector_layout.addWidget(self.coordinate_x)
        inspector_layout.addWidget(QLabel(tr("profile_review_workspace.selected_point_y")))
        inspector_layout.addWidget(self.coordinate_y)
        inspector_layout.addWidget(self.apply_coordinate_button)
        for button in (
            self.previous_button,
            self.next_button,
            self.fit_candidate_button,
            self.magnifier_button,
            self.accept_button,
            self.reject_button,
            self.edit_button,
            self.undo_button,
            self.redo_button,
            self.insert_button,
            self.remove_button,
            self.finish_button,
            self.discard_button,
            self.smoothing_button,
            self.open_library_button,
            self.return_source_button,
            self.review_next_button,
            self.run_again_button,
            self.show_provenance_button,
            self.reveal_evidence_button,
            self.show_parent_button,
            self.create_derivative_button,
            self.matching_button,
            self.placement_button,
        ):
            inspector_layout.addWidget(button)
        inspector_layout.addStretch(1)
        splitter = QSplitter()
        splitter.addWidget(self.canvas)
        splitter.addWidget(inspector)
        splitter.setStretchFactor(0, 1)
        layout = QHBoxLayout(self)
        layout.addWidget(splitter)
        self._refresh_actions()

    @property
    def context(self) -> ProfileReviewContext | None:
        return self._context

    @property
    def is_editing(self) -> bool:
        return self._session is not None

    @property
    def has_committed_edit(self) -> bool:
        return self._committed_edit is not None

    @property
    def has_unsaved_changes(self) -> bool:
        return bool(
            self._committed_edit is not None
            or (self._session is not None and self._session.can_undo)
        )

    @property
    def has_active_draft(self) -> bool:
        return self._session is not None or self._committed_edit is not None

    @property
    def can_save_changes(self) -> bool:
        return False

    def save_changes(self) -> bool:
        return False

    def discard_changes(self) -> None:
        self.discard_edit()

    @property
    def edit_points(self) -> tuple[Point2D, ...] | None:
        return None if self._session is None else self._session.current_points

    @property
    def navigation_context(self) -> ReviewNavigationContext | None:
        return self._navigation

    @property
    def session_owner(self) -> EditorSessionOwnership | None:
        return self._session_owner

    def apply_selection(self, selection: SelectionContext) -> None:
        if selection.kind is not SelectionKind.CANDIDATE:
            return
        if self.has_active_draft:
            raise ValueError("Finish or discard the active edit session before navigation")
        self._open_candidate_id(selection.primary_id)

    def connect_navigation_requested(
        self, callback: Callable[[SelectionKind, EntityId], None]
    ) -> None:
        self.navigation_requested.connect(callback)

    def connect_entities_changed(self, callback: Callable[[], None]) -> None:
        self.entities_changed.connect(callback)

    def refresh_entities(self) -> None:
        """Reload authoritative review state without replacing an active draft or raster."""

        context = self._context
        if context is None or self.has_active_draft:
            return
        if self._query_service is not None:
            snapshot = self._query_service.prepare_candidate_review(context.candidate.id)
            self._context = self._context_from_snapshot(snapshot)
        self._load_review_state()
        self._rebuild_navigation()
        self._refresh_actions()

    def export_workspace_state(self) -> dict[str, str]:
        return {
            "show_rejected": "1" if self.show_rejected.isChecked() else "0",
            "candidate_visible": "1" if self.candidate_visible.isChecked() else "0",
            "candidate_solo": "1" if self.candidate_solo.isChecked() else "0",
            "accepted_visible": "1" if self.accepted_visible.isChecked() else "0",
            "raster_opacity": str(self.raster_opacity.value()),
            "vector_opacity": str(self.vector_opacity.value()),
        }

    def restore_workspace_state(self, state: dict[str, str]) -> None:
        for key, control in (
            ("show_rejected", self.show_rejected),
            ("candidate_visible", self.candidate_visible),
            ("candidate_solo", self.candidate_solo),
            ("accepted_visible", self.accepted_visible),
        ):
            value = state.get(key)
            if value in {"0", "1"}:
                control.setChecked(value == "1")
        for key, control in (
            ("raster_opacity", self.raster_opacity),
            ("vector_opacity", self.vector_opacity),
        ):
            try:
                value = int(state.get(key, str(control.value())))
            except ValueError:
                continue
            control.setValue(min(max(value, 0), 100))

    def _open_candidate_id(self, candidate_id: EntityId) -> None:
        if self.has_active_draft:
            raise ValueError("Finish or discard the active edit session before navigation")
        if self._query_service is None:
            raise ValueError("Candidate review query service is unavailable")
        snapshot = self._query_service.prepare_candidate_review(candidate_id)
        self.open_candidate(self._context_from_snapshot(snapshot))
        self._rebuild_navigation()

    @staticmethod
    def _context_from_snapshot(snapshot: CandidateReviewSnapshot) -> ProfileReviewContext:
        record = snapshot.record
        reasons = ", ".join(
            STALE_REASON_LABELS[reason]
            for reason in sorted(record.stale_reasons, key=lambda item: item.value)
        )
        return ProfileReviewContext(
            candidate=record.candidate,
            coordinate_transform=snapshot.coordinate_transform,
            source_id=snapshot.source_id,
            raster_bytes=snapshot.raster_bytes,
            profile_region=snapshot.profile_region,
            axis=snapshot.axis,
            is_stale=record.status is CandidateReviewStatus.STALE,
            stale_reason=reasons or None,
            backend_id=record.run.provenance.implementation_id,
            backend_version=record.run.provenance.implementation_version,
            page_id=record.evidence.page_id,
            profile_region_revision_id=record.evidence.profile_region_revision_id,
            axis_revision_id=record.evidence.axis_revision_id,
            calibration_revision_id=record.evidence.calibration_revision_id,
            run_id=record.run.id,
            run_parameters=record.run.provenance.parameters,
            run_started_at=record.run.started_at,
            run_completed_at=record.run.completed_at,
            raster_unavailable_reason=snapshot.raster_unavailable_reason,
        )

    def _rebuild_navigation(self, *_args: object) -> None:
        context = self._context
        if context is None or context.profile_region is None or self._query_service is None:
            self._navigation = None
            self._refresh_actions()
            return
        records = self._query_service.list_candidate_reviews(
            context.profile_region.page_id,
            include_rejected=self.show_rejected.isChecked(),
        )
        candidate_ids = tuple(record.candidate.id for record in records)
        candidate_ids = tuple(dict.fromkeys(candidate_ids))
        self._navigation = ReviewNavigationContext(
            context.profile_region.page_id,
            candidate_ids,
            (
                candidate_ids.index(context.candidate.id)
                if context.candidate.id in candidate_ids
                else None
            ),
            self.show_rejected.isChecked(),
        )
        self._refresh_actions()

    def previous_candidate(self) -> None:
        navigation = self._navigation
        if navigation is None or navigation.active_index in {None, 0}:
            return
        assert navigation.active_index is not None
        self._open_candidate_id(navigation.candidate_ids[navigation.active_index - 1])

    def next_candidate(self) -> None:
        navigation = self._navigation
        if navigation is None or not navigation.candidate_ids:
            return
        next_index = 0 if navigation.active_index is None else navigation.active_index + 1
        if next_index >= len(navigation.candidate_ids):
            return
        self._open_candidate_id(navigation.candidate_ids[next_index])

    def open_in_library(self) -> None:
        if self.has_active_draft:
            raise ValueError("Finish or discard the active edit session before navigation")
        if self._accepted is None or self._selection_store is None:
            return
        self._selection_store.reveal(
            SelectionKind.PROFILE,
            self._accepted.id,
            origin="profile-review.open-library",
        )
        self.navigation_requested.emit(SelectionKind.PROFILE, self._accepted.id)

    def return_to_source(self) -> None:
        if self.has_active_draft:
            raise ValueError("Finish or discard the active edit session before navigation")
        self._reveal_source_region("profile-review.return-source")

    def reveal_evidence(self) -> None:
        if self.has_active_draft:
            raise ValueError("Finish or discard the active edit session before navigation")
        self._reveal_source_region("profile-review.reveal-evidence")

    def run_again(self) -> None:
        if self.has_active_draft:
            raise ValueError("Finish or discard the active edit session before navigation")
        self._reveal_source_region("profile-review.run-again")

    def show_parent_candidate(self) -> None:
        if self._context is None:
            return
        self.candidate_visible.setChecked(True)
        self.candidate_solo.setChecked(True)
        self.canvas.fit_candidate()

    def _reveal_source_region(self, origin: str) -> None:
        context = self._context
        if context is None or context.profile_region is None or self._selection_store is None:
            return
        self._selection_store.reveal(
            SelectionKind.REGION,
            context.profile_region.region_id,
            origin=origin,
        )
        self.navigation_requested.emit(SelectionKind.REGION, context.profile_region.region_id)

    def _toggle_provenance(self, visible: bool) -> None:
        self.provenance_label.setVisible(visible)
        self.show_provenance_button.setText(
            tr("profile_review_workspace.hide_provenance")
            if visible
            else tr("profile_review_workspace.show_provenance")
        )

    def _set_candidate_solo(self, enabled: bool) -> None:
        self.canvas.set_raster_opacity(0.0 if enabled else self.raster_opacity.value() / 100.0)
        self.canvas.set_accepted_visible(False if enabled else self.accepted_visible.isChecked())

    def open_candidate(self, context: ProfileReviewContext) -> None:
        if self.has_active_draft:
            raise ValueError("Finish or discard the active edit session before navigation")
        self._context = context
        self._committed_edit = None
        self.provenance_label.setVisible(self.show_provenance_button.isChecked())
        if not self.profile_name_input.text().strip():
            self.profile_name_input.setText(
                tr("profile_review_workspace.profile_value0", value0=context.candidate.rank)
            )
        self.canvas.set_evidence(context)
        self.canvas.set_candidate_visible(self.candidate_visible.isChecked())
        self.canvas.set_raster_opacity(self.raster_opacity.value() / 100.0)
        self.canvas.set_vector_opacity(self.vector_opacity.value() / 100.0)
        self._load_review_state()
        self._refresh_actions()

    def begin_edit(self) -> None:
        context = self._require_context()
        self._require_reviewable_evidence(context)
        if context.is_stale:
            raise ValueError("A stale candidate cannot start a new edit session")
        if self._session is not None:
            return
        if self._committed_edit is not None:
            raise ValueError("Accept or discard the committed edit before starting again")
        self._session = self._editing_service.begin(
            context.candidate.profile,
            context.candidate.id,
        )
        token = self._project_session_token
        self._session_owner = EditorSessionOwnership(
            None if token is None else token.project_id,
            None if token is None else token.generation,
            context.candidate.id,
            context.candidate.evidence_id,
        )
        self._show_session()

    def undo_edit(self) -> None:
        session = self._require_session()
        session.undo()
        self._show_session()

    def redo_edit(self) -> None:
        session = self._require_session()
        session.redo()
        self._show_session()

    def insert_after_selected(self) -> None:
        session = self._require_session()
        indexes = self.canvas.selected_point_indexes()
        if len(indexes) != 1:
            raise ValueError("Select exactly one control point before insertion")
        index = indexes[0]
        points = session.current_points
        next_index = index + 1
        if next_index < len(points):
            inserted = Point2D(
                (points[index].x + points[next_index].x) / 2.0,
                (points[index].y + points[next_index].y) / 2.0,
            )
        else:
            prior = points[index - 1]
            inserted = Point2D(
                points[index].x + (points[index].x - prior.x) / 2.0,
                points[index].y + (points[index].y - prior.y) / 2.0,
            )
        session.insert_point(next_index, inserted)
        self._show_session(select_index=next_index)

    def remove_selected_point(self) -> None:
        if self._session is None:
            return
        indexes = self.canvas.selected_point_indexes()
        if len(indexes) != 1:
            raise ValueError("Select exactly one control point before removal")
        index = indexes[0]
        self._session.remove_point(index)
        self._show_session(select_index=min(index, len(self._session.current_points) - 1))

    def apply_selected_coordinates(self) -> None:
        session = self._require_session()
        indexes = self.canvas.selected_point_indexes()
        if len(indexes) != 1:
            raise ValueError("Select exactly one control point before numeric editing")
        index = indexes[0]
        session.replace_point(index, Point2D(self.coordinate_x.value(), self.coordinate_y.value()))
        self._show_session(select_index=index)

    def finish_edit(self) -> EditedProfileResult:
        session = self._require_session()
        result = session.commit()
        self._committed_edit = result
        self._session = None
        self._session_owner = None
        context = self._require_context()
        self.canvas.show_draft(result.profile, context.coordinate_transform, editable=False)
        self.status_label.setText(
            tr("profile_review_workspace.edited_copy_committed_acceptance_is_still_required")
        )
        self._refresh_draft_details()
        self._refresh_actions()
        return result

    def discard_edit(self) -> None:
        self._session = None
        self._session_owner = None
        self._committed_edit = None
        self.canvas.clear_draft()
        self._load_review_state()
        self._refresh_actions()

    def accept_profile(self) -> ProfileReviewResult:
        context = self._require_context()
        self._require_reviewable_evidence(context)
        if context.is_stale:
            raise ValueError("A stale candidate cannot be accepted")
        if self._session is not None:
            raise ValueError("Finish editing before accepting the profile")
        if self._accepted_workflow is None:
            result = self._review_service.accept(
                context.candidate,
                self._repository,
                edited=self._committed_edit,
                note=self._note(),
            )
            status = (
                tr("profile_review_workspace.accepted_profile")
                if result.persisted
                else tr("profile_review_workspace.already_accepted")
            )
        else:
            if context.source_id is None:
                raise ValueError("Library registration requires the candidate source id")
            display_name = self.profile_name_input.text().strip()
            if not display_name:
                raise ValueError("Library display name is required")
            workflow_result = self._accepted_workflow.accept_and_register(
                context.candidate,
                context.source_id,
                display_name,
                edited=self._committed_edit,
                tags=self._library_tags(),
                notes=self._library_notes(),
                review_note=self._note(),
            )
            result = workflow_result.review
            collection_id = self.collection_selector.currentData()
            if (
                collection_id is not None
                and result.observed is not None
                and self._library_service is not None
            ):
                self._library_service.set_membership(
                    EntityId(str(collection_id)),
                    result.observed.id,
                    active=True,
                )
            status = (
                tr("profile_review_workspace.accepted_profile_and_added_to_library")
                if workflow_result.metadata_created
                else tr("profile_review_workspace.already_accepted_and_catalogued")
            )
        self._accepted = result.observed
        self.canvas.show_accepted(self._accepted, context.coordinate_transform)
        if context.is_pixel_only and result.observed is not None:
            status += tr("profile_review_workspace.uncalibrated_pixel_only_research_profile")
        self.status_label.setText(status)
        self._committed_edit = None
        self.canvas.clear_draft()
        self._current_decision = result.decision
        self._refresh_draft_details()
        self._refresh_accepted_details()
        self._refresh_actions()
        self._rebuild_navigation()
        self.decision_changed.emit(result)
        self.entities_changed.emit()
        return result

    def reject_candidate(self) -> ProfileReviewResult:
        context = self._require_context()
        self._require_reviewable_evidence(context)
        if self.has_active_draft:
            raise ValueError("Finish or discard editing before rejecting the candidate")
        result = self._review_service.reject(
            context.candidate,
            self._repository,
            note=self._note(),
        )
        self.status_label.setText(
            tr("profile_review_workspace.rejected_candidate")
            if result.persisted
            else tr("profile_review_workspace.already_rejected")
        )
        self._current_decision = result.decision
        self._rebuild_navigation()
        self._refresh_actions()
        self.decision_changed.emit(result)
        self.entities_changed.emit()
        return result

    def _move_control_point(self, index: int, scene_point: QPointF) -> None:
        session = self._require_session()
        context = self._require_context()
        point = context.coordinate_transform.apply(Point2D(scene_point.x(), scene_point.y()))
        session.replace_point(index, point)
        self._show_session(select_index=index)

    def _nudge_selected(self, dx_steps: float, dy_steps: float) -> None:
        session = self._require_session()
        context = self._require_context()
        indexes = self.canvas.selected_point_indexes()
        step = 1.0 if context.candidate.profile.unit is LengthUnit.PIXEL else 0.1
        for index in indexes:
            before = session.current_points[index]
            session.replace_point(
                index,
                Point2D(before.x + dx_steps * step, before.y + dy_steps * step),
            )
        self._show_session(select_indexes=indexes)

    def _show_session(
        self,
        *,
        select_index: int | None = None,
        select_indexes: tuple[int, ...] = (),
    ) -> None:
        session = self._require_session()
        context = self._require_context()
        profile = Profile2D(
            id=context.candidate.profile.id,
            geometry=Curve2D(
                session.current_points,
                context.candidate.profile.geometry.closed,
            ),
            unit=context.candidate.profile.unit,
            coordinate_frame_id=context.candidate.profile.coordinate_frame_id,
        )
        self.canvas.show_draft(profile, context.coordinate_transform, editable=True)
        if select_index is not None:
            self.canvas.select_point(select_index)
        elif select_indexes:
            self.canvas.select_points(select_indexes)
        self.status_label.setText(
            tr("profile_review_workspace.editing_copy_candidate_remains_immutable")
        )
        self._refresh_draft_details()
        self._refresh_actions()

    def _load_review_state(self) -> None:
        context = self._require_context()
        decisions = self._repository.list_review_decisions(context.candidate.id)
        self._accepted = None
        for decision in reversed(decisions):
            if decision.resulting_profile_id is not None:
                self._accepted = self._repository.get_observed_profile(
                    decision.resulting_profile_id
                )
                break
        self.canvas.show_accepted(self._accepted, context.coordinate_transform)
        current: ProfileReviewDecision | None = None if not decisions else decisions[-1]
        self._current_decision = current
        if context.is_stale:
            state = tr(
                "profile_review_workspace.stale_candidate_value0", value0=context.stale_reason
            )
        elif current is None:
            state = tr("profile_review_workspace.candidate_awaiting_review")
        elif current.outcome is ProfileReviewOutcome.ACCEPTED:
            state = tr("profile_review_workspace.accepted_profile")
        else:
            state = tr("profile_review_workspace.rejected_candidate")
        self.status_label.setText(state)
        self._refresh_candidate_details()
        self._refresh_draft_details()
        self._refresh_accepted_details()
        self.accept_button.setText(
            tr("profile_review_workspace.accept_uncalibrated_profile")
            if context.is_pixel_only
            else tr("profile_review_workspace.accept_profile")
        )

    def _refresh_candidate_details(self) -> None:
        context = self._require_context()
        confidence = context.candidate.provenance.uncertainty
        confidence_value = None if confidence is None else confidence.confidence
        score = context.candidate.raw_score
        calibration = (
            "Pixel-only research mode — uncalibrated; acceptance is allowed, but metric "
            "matching, reconstruction and 3D placement remain blocked"
            if context.is_pixel_only
            else f"Calibrated physical unit: {context.candidate.profile.unit.value}"
        )
        calibration_revision = context.calibration_revision_id or "None (pixel-only)"
        raster_status = (
            ""
            if context.raster_unavailable_reason is None
            else f"\n{context.raster_unavailable_reason}"
        )
        self.details_label.setText(
            tr(
                "profile_review_workspace.geometry_value0_profile_value1_points_unit_frame_value2",
                value0="closed" if context.candidate.profile.geometry.closed else "open",
                value1=len(context.candidate.profile.geometry.points),
                value2=context.candidate.profile.unit.value,
                value3=context.candidate.profile.coordinate_frame_id,
                value4=context.candidate.rank,
                value5=(
                    tr("profile_review_workspace.not_provided")
                    if score is None
                    else f"{score.value:g}"
                ),
                value6=(
                    tr("profile_review_workspace.not_provided")
                    if confidence_value is None
                    else f"{confidence_value:.3f}"
                ),
                value7=context.candidate.id,
                value8=context.run_id or context.candidate.run_id,
                value9=context.candidate.evidence_id,
                value10=context.source_id or "Not provided",
                value11=context.page_id or "Not provided",
                value12=context.profile_region_revision_id or "Not provided",
                value13=context.axis_revision_id or "Not provided",
                value14=context.backend_id or context.candidate.provenance.implementation_id,
                value15=context.backend_version
                or context.candidate.provenance.implementation_version,
                value16=calibration,
                value17=calibration_revision,
                value18=raster_status,
            )
        )
        run_parameters = self._format_parameters(context.run_parameters)
        candidate_parameters = self._format_parameters(context.candidate.provenance.parameters)
        stale = context.stale_reason or "None"
        started = (
            "Not provided" if context.run_started_at is None else context.run_started_at.isoformat()
        )
        completed = (
            "Not provided"
            if context.run_completed_at is None
            else context.run_completed_at.isoformat()
        )
        self.provenance_label.setText(
            tr(
                "profile_review_workspace.frozen_provenance_changed_dependency_value0_method_value1_backend",
                value0=stale,
                value1=context.candidate.provenance.method_id,
                value2=context.backend_id or context.candidate.provenance.implementation_id,
                value3=context.backend_version
                or context.candidate.provenance.implementation_version,
                value4=run_parameters,
                value5=candidate_parameters,
                value6=started,
                value7=completed,
                value8=context.candidate.provenance.created_at.isoformat(),
            )
        )

    def _refresh_draft_details(self) -> None:
        context = self._context
        if context is None or (self._session is None and self._committed_edit is None):
            self.draft_details_label.setText(tr("profile_review_workspace.draft_none"))
            return
        if self._session is not None:
            points = self._session.current_points
            dirty = self._session.can_undo
            history_id = self._session.history_id
            state = "dirty" if dirty else "clean"
            capability = (
                f"undo {'yes' if self._session.can_undo else 'no'} · "
                f"redo {'yes' if self._session.can_redo else 'no'}"
            )
            origin = "temporary editor session"
        else:
            assert self._committed_edit is not None
            points = self._committed_edit.profile.geometry.points
            history_id = self._committed_edit.history.id
            state = tr("profile_review_workspace.committed_awaiting_acceptance")
            capability = "undo no · redo no"
            origin = "committed manual edit"
        closed = context.candidate.profile.geometry.closed
        segments = len(points) if closed else len(points) - 1
        self.draft_details_label.setText(
            tr(
                "profile_review_workspace.draft_value0_value1_valid_parent_candidate_value2_geometry",
                value0=origin,
                value1=state,
                value2=context.candidate.id,
                value3=len(points),
                value4=segments,
                value5="closed" if closed else "open",
                value6=context.candidate.profile.unit.value,
                value7=context.candidate.profile.coordinate_frame_id,
                value8=capability,
                value9=history_id,
            )
        )

    def _refresh_accepted_details(self) -> None:
        accepted = self._accepted
        if accepted is None:
            self.accepted_details_label.setText(
                tr("profile_review_workspace.accepted_profile_none")
            )
            return
        context = self._require_context()
        points = accepted.profile.geometry.points
        segments = len(points) if accepted.profile.geometry.closed else len(points) - 1
        name = tr("profile_review_workspace.not_catalogued")
        tags = tr("profile_review_workspace.none")
        notes = tr("profile_review_workspace.none")
        collections = tr("profile_review_workspace.none")
        if self._library_service is not None:
            item = self._library_service.get(accepted.id)
            if item is not None:
                name = item.metadata.display_name
                tags = ", ".join(item.metadata.tags) or "None"
                notes = item.metadata.notes or "None"
                collection_names = {
                    collection.collection_id: collection.name
                    for collection in self._library_service.list_collections()
                }
                collections = (
                    ", ".join(
                        collection_names.get(collection_id, str(collection_id))
                        for collection_id in item.collection_ids
                    )
                    or "None"
                )
        self.accepted_details_label.setText(
            tr(
                "profile_review_workspace.accepted_profile_value0_value1_kind_accepted_observed_profile",
                value0=accepted.id,
                value1=name,
                value2=len(points),
                value3=segments,
                value4="closed" if accepted.profile.geometry.closed else "open",
                value5=accepted.profile.unit.value,
                value6=accepted.profile.coordinate_frame_id,
                value7=accepted.evidence.evidence_id,
                value8=context.source_id or "Not provided",
                value9=context.candidate.id,
                value10=context.backend_id or context.candidate.provenance.implementation_id,
                value11=accepted.provenance.manual_history_id or "None",
                value12=accepted.provenance.method_id,
                value13=accepted.provenance.implementation_id,
                value14=accepted.provenance.implementation_version or "unversioned",
                value15=tags,
                value16=notes,
                value17=collections,
            )
        )

    @staticmethod
    def _format_parameters(parameters: tuple[Parameter, ...]) -> str:
        if not parameters:
            return tr("profile_review_workspace.none")
        return ", ".join(f"{parameter.name}={parameter.value!r}" for parameter in parameters)

    def _refresh_actions(self) -> None:
        has_context = self._context is not None
        editing = self._session is not None
        is_stale = bool(self._context and self._context.is_stale)
        evidence_unavailable = bool(self._context and self._context.raster_unavailable_reason)
        accepted = bool(
            self._current_decision
            and self._current_decision.outcome is ProfileReviewOutcome.ACCEPTED
        )
        rejected = bool(
            self._current_decision
            and self._current_decision.outcome is ProfileReviewOutcome.REJECTED
        )
        draft_active = self.has_active_draft
        self.accept_button.setEnabled(
            has_context
            and not editing
            and not is_stale
            and not evidence_unavailable
            and not accepted
        )
        self.reject_button.setEnabled(
            has_context and not draft_active and not evidence_unavailable and not rejected
        )
        self.edit_button.setEnabled(
            has_context
            and not draft_active
            and not is_stale
            and not evidence_unavailable
            and not accepted
        )
        self.accept_button.setToolTip(
            tr("profile_review_workspace.already_accepted")
            if accepted
            else tr("profile_review_workspace.raster_evidence_unavailable")
            if evidence_unavailable
            else tr("profile_review_workspace.stale_candidate_cannot_be_accepted")
            if is_stale
            else tr("profile_review_workspace.finish_editing_before_accepting")
            if editing
            else ""
        )
        self.reject_button.setToolTip(
            tr("profile_review_workspace.already_rejected")
            if rejected
            else tr("profile_review_workspace.raster_evidence_unavailable")
            if evidence_unavailable
            else tr("profile_review_workspace.finish_or_discard_before_rejecting")
            if draft_active
            else ""
        )
        self.edit_button.setToolTip(
            tr("profile_review_workspace.accepted_candidates_are_immutable")
            if accepted
            else tr("profile_review_workspace.raster_evidence_unavailable")
            if evidence_unavailable
            else tr("profile_review_workspace.stale_candidate_cannot_start_edit")
            if is_stale
            else tr("profile_review_workspace.accept_or_discard_before_editing_again")
            if self._committed_edit is not None
            else ""
        )
        self.undo_button.setEnabled(editing and bool(self._session and self._session.can_undo))
        self.redo_button.setEnabled(editing and bool(self._session and self._session.can_redo))
        self.insert_button.setEnabled(editing)
        self.remove_button.setEnabled(editing)
        self.finish_button.setEnabled(editing and bool(self._session and self._session.can_undo))
        self.discard_button.setEnabled(editing or self._committed_edit is not None)
        self.apply_coordinate_button.setEnabled(editing)
        navigation = self._navigation
        self.previous_button.setEnabled(
            not draft_active
            and navigation is not None
            and navigation.active_index is not None
            and navigation.active_index > 0
        )
        self.next_button.setEnabled(
            not draft_active
            and navigation is not None
            and bool(navigation.candidate_ids)
            and (
                navigation.active_index is None
                or navigation.active_index + 1 < len(navigation.candidate_ids)
            )
        )
        self.review_next_button.setEnabled(self.next_button.isEnabled())
        self.open_library_button.setEnabled(self._accepted is not None and not draft_active)
        self.return_source_button.setEnabled(
            has_context
            and not draft_active
            and self._context is not None
            and self._context.profile_region is not None
            and self._selection_store is not None
        )
        can_reveal_evidence = self.return_source_button.isEnabled()
        self.reveal_evidence_button.setEnabled(can_reveal_evidence)
        self.run_again_button.setEnabled(can_reveal_evidence)
        self.show_provenance_button.setEnabled(has_context)
        self.show_parent_button.setEnabled(
            has_context and (editing or self._committed_edit is not None)
        )
        draft_navigation_reason = (
            "Finish or discard the active draft before navigation" if draft_active else ""
        )
        for button in (
            self.previous_button,
            self.next_button,
            self.review_next_button,
            self.open_library_button,
            self.return_source_button,
            self.reveal_evidence_button,
            self.run_again_button,
        ):
            if draft_navigation_reason:
                button.setToolTip(draft_navigation_reason)
            elif "draft before navigation" in button.toolTip():
                button.setToolTip("")
        self.create_derivative_button.setEnabled(False)
        self.create_derivative_button.setToolTip(
            tr(
                "profile_review_workspace.accepted_profiles_are_immutable_derivative_creation_awaits_its"
            )
            if self._accepted is not None
            else tr("profile_review_workspace.accept_a_profile_before_creating_a_derivative")
        )

    def _require_context(self) -> ProfileReviewContext:
        if self._context is None:
            raise ValueError("No profile candidate is open for review")
        return self._context

    @staticmethod
    def _require_reviewable_evidence(context: ProfileReviewContext) -> None:
        if context.raster_unavailable_reason is not None:
            raise ValueError(
                "Raster evidence is unavailable; check or relink the source before review"
            )

    def _require_session(self) -> ProfileEditSession:
        if self._session is None:
            raise ValueError("No profile edit session is active")
        owner = self._session_owner
        token = self._project_session_token
        if owner is None or (
            token is not None
            and (
                owner.project_id != token.project_id or owner.session_generation != token.generation
            )
        ):
            raise ValueError("Profile edit session no longer belongs to the active project session")
        return self._session

    def _note(self) -> str | None:
        note = self.note_input.text().strip()
        return note or None

    def _library_tags(self) -> tuple[str, ...]:
        return tuple(
            value.strip() for value in self.profile_tags_input.text().split(",") if value.strip()
        )

    def _library_notes(self) -> str | None:
        notes = self.profile_notes_input.text().strip()
        return notes or None

    def _sync_coordinate_fields(self) -> None:
        if self._session is None:
            return
        indexes = self.canvas.selected_point_indexes()
        if len(indexes) != 1:
            return
        point = self._session.current_points[indexes[0]]
        self.coordinate_x.setValue(point.x)
        self.coordinate_y.setValue(point.y)

    def _cancel_preview(self) -> None:
        if self._session is not None:
            self._show_session(select_indexes=self.canvas.selected_point_indexes())

    def _undo_if_available(self) -> None:
        if self._session is not None and self._session.can_undo:
            self.undo_edit()

    def _redo_if_available(self) -> None:
        if self._session is not None and self._session.can_redo:
            self.redo_edit()
