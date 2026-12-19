"""Thin Qt presentation adapter for Source Workspace application services."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from math import isfinite
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from reconstellate_core.digitisation import RasterProfileCandidate
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance, ScalarParameter
from reconstellate_core.raster import (
    CalibrationRevision,
    PixelPoint,
    ProfileSectionSide,
    RasterProfileAxisEvidence,
    RasterRegionRevision,
    RasterRegionRole,
)
from reconstellate_core.sources import ExternalSource, SourceAvailability
from reconstellate_core.units import LengthUnit
from reconstellate_services.automatic_raster_digitisation import (
    PreparedRasterDigitisation,
    RasterDigitisationDecodeError,
    RasterDigitisationLaunchPort,
    RasterDigitisationLaunchSnapshot,
    RasterDigitisationUnavailableError,
    RasterParameterKind,
    RasterParameterSpec,
    assess_raster_digitisation_readiness,
)
from reconstellate_services.operation_lifecycle import ActiveOperation, OperationState
from reconstellate_services.source_workspace import (
    CalibrationDependencySummary,
    CalibrationSelection,
    CandidateReviewRecord,
    CandidateReviewStatus,
    PreparedSource,
    RegionDependencySummary,
    RegionHasDependenciesError,
    RenderedPage,
    SourcePageWorkspaceService,
)

from reconstellate_desktop.background import (
    BackgroundRunner,
    BackgroundTaskControl,
    BackgroundTaskProgress,
    InlineBackgroundRunner,
)
from reconstellate_desktop.localization import resolve_translation_key, tr
from reconstellate_desktop.shell.project_session import ProjectSessionToken
from reconstellate_desktop.shell.selection import SelectionContext, SelectionKind, SelectionStore

PROFILE_COLOUR = QColor("#27c2d1")
SCALE_COLOUR = QColor("#e6a73c")
AXIS_COLOUR = QColor("#d946ef")
CALIBRATION_COLOUR = QColor("#22c55e")
CANDIDATE_COLOUR = QColor("#f59e0b")

# Stable operation kinds this workspace launches; the composition registers a close
# policy for each of them.
SOURCE_INSPECTION_KIND = "source_inspection"
PAGE_RENDER_KIND = "page_render"
RASTER_DIGITISATION_KIND = "raster_digitisation"
SOURCE_OPERATION_KINDS = (SOURCE_INSPECTION_KIND, PAGE_RENDER_KIND, RASTER_DIGITISATION_KIND)

_REGION_ROLE_KEYS = {
    "profile": "source_profile_workspace.region_role_profile",
    "scale": "source_profile_workspace.region_role_scale",
}
_SELECTION_KIND_KEYS = {
    "region": "source_profile_workspace.selection_region",
    "axis": "source_profile_workspace.selection_axis",
    "calibration": "source_profile_workspace.selection_calibration",
}
_CANDIDATE_STATUS_KEYS = {
    "awaiting": "source_profile_workspace.candidate_status_awaiting",
    "accepted": "source_profile_workspace.candidate_status_accepted",
    "rejected": "source_profile_workspace.candidate_status_rejected",
    "stale": "source_profile_workspace.candidate_status_stale",
}
_SECTION_SIDE_KEYS = {
    "left": "source_profile_workspace.section_side_left",
    "right": "source_profile_workspace.section_side_right",
}
_JOB_STATE_KEYS = {
    "queued": "source_profile_workspace.job_state_queued",
    "running": "source_profile_workspace.job_state_running",
    "cancelling": "source_profile_workspace.job_state_cancelling",
    "cancelled": "source_profile_workspace.job_state_cancelled",
    "completed": "source_profile_workspace.job_state_completed",
    "no_candidates": "source_profile_workspace.job_state_no_candidates",
    "failed": "source_profile_workspace.job_state_failed",
}


def _catalog_value(keys: dict[str, str], value: str) -> str:
    try:
        key = keys[value]
    except KeyError:
        raise ValueError(f"Unsupported presentation value: {value}") from None
    return resolve_translation_key(key)

ITEM_KIND_KEY = 0
ITEM_ID_KEY = 1
ITEM_LAYER_KEY = 2


class CanvasLayerId(StrEnum):
    RASTER = "raster"
    REGION = "region"
    AXIS = "axis"
    CALIBRATION = "calibration"
    CANDIDATE = "candidate"


class DigitisationJobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    NO_CANDIDATES = "no_candidates"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class DigitisationJobPresentation:
    job_id: str
    snapshot: RasterDigitisationLaunchSnapshot
    state: DigitisationJobState
    message: str
    owner_project_id: EntityId | None = None
    owner_session_generation: int | None = None
    batch_id: str | None = None
    previous_job_id: str | None = None
    candidates: tuple[RasterProfileCandidate, ...] = ()
    effective_parameters: tuple[Parameter, ...] = ()
    error_type: str | None = None


@dataclass(frozen=True, slots=True)
class CanvasLayerState:
    layer_id: CanvasLayerId
    z_order: float
    visible: bool = True
    opacity: float = 1.0
    selectable: bool = False

    def __post_init__(self) -> None:
        if not isfinite(self.z_order):
            raise ValueError("Layer z-order must be finite")
        if not isfinite(self.opacity) or not 0.0 <= self.opacity <= 1.0:
            raise ValueError("Layer opacity must be between zero and one")


class CanvasLayerRegistry:
    """Presentation-only layer state; it never owns geometry or evidence."""

    def __init__(self) -> None:
        self._states = {
            CanvasLayerId.RASTER: CanvasLayerState(CanvasLayerId.RASTER, 0.0),
            CanvasLayerId.REGION: CanvasLayerState(CanvasLayerId.REGION, 30.0, selectable=True),
            CanvasLayerId.AXIS: CanvasLayerState(CanvasLayerId.AXIS, 40.0, selectable=True),
            CanvasLayerId.CALIBRATION: CanvasLayerState(
                CanvasLayerId.CALIBRATION, 50.0, selectable=True
            ),
            CanvasLayerId.CANDIDATE: CanvasLayerState(
                CanvasLayerId.CANDIDATE, 60.0, selectable=True
            ),
        }

    def state(self, layer_id: CanvasLayerId) -> CanvasLayerState:
        return self._states[layer_id]

    def ordered(self) -> tuple[CanvasLayerState, ...]:
        return tuple(sorted(self._states.values(), key=lambda state: state.z_order))

    def update(
        self,
        layer_id: CanvasLayerId,
        *,
        visible: bool | None = None,
        opacity: float | None = None,
        selectable: bool | None = None,
    ) -> CanvasLayerState:
        current = self.state(layer_id)
        updated = CanvasLayerState(
            layer_id,
            current.z_order,
            current.visible if visible is None else visible,
            current.opacity if opacity is None else opacity,
            current.selectable if selectable is None else selectable,
        )
        self._states[layer_id] = updated
        return updated


@dataclass(frozen=True, slots=True)
class RasterCoordinateAdapter:
    """Explicit reversible mapping between authoritative image and scene coordinates."""

    image_width: float
    image_height: float
    scene_width: float
    scene_height: float

    def __post_init__(self) -> None:
        values = (self.image_width, self.image_height, self.scene_width, self.scene_height)
        if not all(isfinite(value) and value > 0.0 for value in values):
            raise ValueError("Coordinate adapter dimensions must be finite and positive")

    def image_to_scene(self, point: PixelPoint) -> QPointF:
        return QPointF(
            point.x * self.scene_width / self.image_width,
            point.y * self.scene_height / self.image_height,
        )

    def scene_to_image(self, point: QPointF, *, clamp: bool = False) -> PixelPoint:
        x = point.x() * self.image_width / self.scene_width
        y = point.y() * self.image_height / self.scene_height
        if clamp:
            x = min(max(x, 0.0), self.image_width)
            y = min(max(y, 0.0), self.image_height)
        return PixelPoint(x, y)


@dataclass(frozen=True, slots=True)
class CanvasViewportState:
    scale: float
    center_x: float
    center_y: float

    def __post_init__(self) -> None:
        if not isfinite(self.scale) or self.scale <= 0.0:
            raise ValueError("Viewport scale must be finite and positive")
        if not isfinite(self.center_x) or not isfinite(self.center_y):
            raise ValueError("Viewport center must be finite")


class PageSelectionDialog(QDialog):
    """Select a non-empty subset from inspected document pages."""

    def __init__(
        self,
        prepared: PreparedSource,
        parent: QWidget | None = None,
        excluded_indexes: frozenset[int] = frozenset(),
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("source_profile_workspace.select_source_pages"))
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(tr("source_profile_workspace.choose_one_or_more_pages_containing_drawings"))
        )
        self._pages = QListWidget()
        self._pages.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        for page in prepared.inspection.pages:
            item = QListWidgetItem(
                tr(
                    "source_profile_workspace.page_value0_value1",
                    value0=page.page_index + 1,
                    value1=page.content_kind.value,
                )
            )
            item.setData(Qt.ItemDataRole.UserRole, page.page_index)
            if page.page_index in excluded_indexes:
                item.setText(
                    tr("source_profile_workspace.value0_already_registered", value0=item.text())
                )
                item.setCheckState(Qt.CheckState.Unchecked)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            else:
                item.setCheckState(Qt.CheckState.Checked)
            if page.thumbnail_bytes:
                pixmap = QPixmap()
                pixmap.loadFromData(page.thumbnail_bytes)
                item.setIcon(QIcon(pixmap))
            self._pages.addItem(item)
        layout.addWidget(self._pages)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_non_empty)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_indexes(self) -> tuple[int, ...]:
        return tuple(
            int(item.data(Qt.ItemDataRole.UserRole))
            for row in range(self._pages.count())
            if (item := self._pages.item(row)).checkState() is Qt.CheckState.Checked
        )

    def _accept_non_empty(self) -> None:
        if self.selected_indexes():
            self.accept()


class RoiGraphicsItem(QGraphicsRectItem):
    """Movable/resizable preview of one persisted ROI revision."""

    HANDLE_SIZE = 8.0
    MIN_SIZE = 2.0

    def __init__(self, region: RasterRegionRevision, changed, previewed) -> None:
        rect = QRectF(
            region.top_left.x,
            region.top_left.y,
            region.bottom_right.x - region.top_left.x,
            region.bottom_right.y - region.top_left.y,
        )
        super().__init__(rect)
        self.region = region
        self._changed = changed
        self._previewed = previewed
        self._resize_handle: str | None = None
        self._gesture_original_rect: QRectF | None = None
        self._moving = False
        colour = PROFILE_COLOUR if region.role is RasterRegionRole.PROFILE else SCALE_COLOUR
        pen = QPen(colour, 2.0)
        pen.setCosmetic(True)
        self.setPen(pen)
        self.setBrush(QColor(colour.red(), colour.green(), colour.blue(), 28))
        self.setFlags(
            QGraphicsRectItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsRectItem.GraphicsItemFlag.ItemIsFocusable
            | QGraphicsRectItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        label = QGraphicsSimpleTextItem(region.label or region.role.value, self)
        label.setBrush(colour)
        label.setPos(rect.topLeft())

    def paint(self, painter, option, widget=None) -> None:  # type: ignore[override]
        super().paint(painter, option, widget)
        if not self.isSelected():
            return
        painter.save()
        painter.setPen(QPen(QColor("#ffffff"), 1.0))
        painter.setBrush(self.pen().color())
        for center in self._handle_centers().values():
            painter.drawRect(
                QRectF(
                    center.x() - self.HANDLE_SIZE / 2.0,
                    center.y() - self.HANDLE_SIZE / 2.0,
                    self.HANDLE_SIZE,
                    self.HANDLE_SIZE,
                )
            )
        painter.restore()

    def boundingRect(self) -> QRectF:  # type: ignore[override]
        margin = self.HANDLE_SIZE / 2.0 + 1.0
        return super().boundingRect().adjusted(-margin, -margin, margin, margin)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() is Qt.MouseButton.LeftButton:
            self.setFocus()
            self._gesture_original_rect = self.rect().translated(self.pos())
            self._resize_handle = self._handle_at(event.pos()) if self.isSelected() else None
            self._moving = self._resize_handle is None
            if self._resize_handle is not None:
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._resize_handle is not None:
            self._resize_to(event.pos())
            self._previewed(self.rect().translated(self.pos()))
            event.accept()
            return
        super().mouseMoveEvent(event)
        if self._moving and self._gesture_original_rect is not None:
            self._previewed(self.rect().translated(self.pos()))

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._resize_handle is not None:
            event.accept()
        else:
            super().mouseReleaseEvent(event)
        if self._gesture_original_rect is None:
            return
        changed_rect = self.rect().translated(self.pos())
        original = self._gesture_original_rect
        self._gesture_original_rect = None
        self._resize_handle = None
        self._moving = False
        self.setPos(0.0, 0.0)
        self.setRect(changed_rect)
        self.unsetCursor()
        if changed_rect != original:
            self._changed(self, changed_rect)

    def hoverMoveEvent(self, event) -> None:  # type: ignore[override]
        handle = self._handle_at(event.pos()) if self.isSelected() else None
        if handle in {"top_left", "bottom_right"}:
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif handle in {"top_right", "bottom_left"}:
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        else:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event) -> None:  # type: ignore[override]
        self.unsetCursor()
        super().hoverLeaveEvent(event)

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape and self.cancel_gesture():
            event.accept()
            return
        super().keyPressEvent(event)

    def itemChange(self, change, value):  # type: ignore[override]
        if (
            change is QGraphicsItem.GraphicsItemChange.ItemPositionChange
            and self.scene() is not None
            and isinstance(value, QPointF)
        ):
            bounds = self.scene().sceneRect()
            rect = self.rect()
            return QPointF(
                min(max(value.x(), bounds.left() - rect.left()), bounds.right() - rect.right()),
                min(max(value.y(), bounds.top() - rect.top()), bounds.bottom() - rect.bottom()),
            )
        return super().itemChange(change, value)

    def cancel_gesture(self) -> bool:
        if self._gesture_original_rect is None:
            return False
        original = self._gesture_original_rect
        self._gesture_original_rect = None
        self._resize_handle = None
        self._moving = False
        self.setPos(0.0, 0.0)
        self.setRect(original)
        self.unsetCursor()
        self._previewed(original)
        return True

    def _handle_centers(self) -> dict[str, QPointF]:
        rect = self.rect()
        return {
            "top_left": rect.topLeft(),
            "top_right": rect.topRight(),
            "bottom_left": rect.bottomLeft(),
            "bottom_right": rect.bottomRight(),
        }

    def _handle_at(self, point: QPointF) -> str | None:
        for name, center in self._handle_centers().items():
            if (
                abs(point.x() - center.x()) <= self.HANDLE_SIZE
                and abs(point.y() - center.y()) <= self.HANDLE_SIZE
            ):
                return name
        return None

    def _resize_to(self, point: QPointF) -> None:
        handle = self._resize_handle
        if handle is None:
            return
        current = self.rect()
        scene_bounds = self.scene().sceneRect() if self.scene() is not None else current
        x = min(max(point.x(), scene_bounds.left()), scene_bounds.right())
        y = min(max(point.y(), scene_bounds.top()), scene_bounds.bottom())
        left, top, right, bottom = (
            current.left(),
            current.top(),
            current.right(),
            current.bottom(),
        )
        if "left" in handle:
            left = min(x, right - self.MIN_SIZE)
        else:
            right = max(x, left + self.MIN_SIZE)
        if "top" in handle:
            top = min(y, bottom - self.MIN_SIZE)
        else:
            bottom = max(y, top + self.MIN_SIZE)
        self.setRect(QRectF(QPointF(left, top), QPointF(right, bottom)))


class SourceCanvas(QGraphicsView):
    """Raster page surface; drawing emits coordinates but performs no domain work."""

    roi_requested = Signal(object, object, object)
    axis_requested = Signal(object, object)
    calibration_requested = Signal(object, object)
    cursor_position_changed = Signal(object)
    entity_selected = Signal(object, object)
    entity_selection_cleared = Signal()
    region_nudge_requested = Signal(float, float)
    region_preview_changed = Signal(object)

    MIN_SCALE = 0.05
    MAX_SCALE = 32.0
    ZOOM_STEP = 1.2

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setMouseTracking(True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self._active_role: RasterRegionRole | None = None
        self._axis_mode = False
        self._calibration_mode = False
        self._drag_start: QPointF | None = None
        self._roi_preview: QGraphicsRectItem | None = None
        self._pixmap_item: QGraphicsPixmapItem | None = None
        self._coordinate_adapter: RasterCoordinateAdapter | None = None
        self._view_history: list[CanvasViewportState] = []
        self._middle_pan_position = None
        self._space_pan = False
        self._layers = CanvasLayerRegistry()
        self._layer_items: dict[CanvasLayerId, list[QGraphicsItem]] = {
            layer.layer_id: [] for layer in self._layers.ordered()
        }
        self._entity_items: dict[tuple[SelectionKind, EntityId], QGraphicsItem] = {}
        self._selection_syncing = False
        self.scene().selectionChanged.connect(self._scene_selection_changed)

    def set_page(
        self,
        image_bytes: bytes,
        original_width: int | None = None,
        original_height: int | None = None,
    ) -> None:
        image = QImage.fromData(image_bytes)
        if image.isNull():
            raise ValueError("Rendered page is not a supported image")
        width = original_width or image.width()
        height = original_height or image.height()
        self._selection_syncing = True
        try:
            self.scene().clear()
            self._reset_item_indexes()
        finally:
            self._selection_syncing = False
        self._pixmap_item = self.scene().addPixmap(QPixmap.fromImage(image))
        self._pixmap_item.setTransform(
            QTransform.fromScale(width / image.width(), height / image.height())
        )
        self._coordinate_adapter = RasterCoordinateAdapter(width, height, width, height)
        self._register_item(self._pixmap_item, CanvasLayerId.RASTER)
        self.scene().setSceneRect(0.0, 0.0, float(width), float(height))
        self._view_history.clear()
        self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def clear_page(self) -> None:
        self._selection_syncing = True
        try:
            self.scene().clear()
            self._reset_item_indexes()
        finally:
            self._selection_syncing = False
        self._pixmap_item = None
        self._coordinate_adapter = None
        self._roi_preview = None
        self._drag_start = None
        self._view_history.clear()

    def set_unavailable_page(self, width: int, height: int) -> None:
        """Keep the authoritative image coordinate plane without stale raster pixels."""

        self.clear_page()
        self._coordinate_adapter = RasterCoordinateAdapter(width, height, width, height)
        self.scene().setSceneRect(0.0, 0.0, float(width), float(height))
        self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def reset_view(self) -> None:
        self.fit_page()

    @property
    def current_scale(self) -> float:
        return abs(self.transform().m11())

    @property
    def has_raster(self) -> bool:
        return self._pixmap_item is not None

    def viewport_state(self) -> CanvasViewportState:
        center = self.mapToScene(self.viewport().rect().center())
        return CanvasViewportState(max(self.current_scale, self.MIN_SCALE), center.x(), center.y())

    def restore_viewport(self, state: CanvasViewportState) -> None:
        self.resetTransform()
        bounded_scale = min(max(state.scale, self.MIN_SCALE), self.MAX_SCALE)
        self.scale(bounded_scale, bounded_scale)
        self.centerOn(state.center_x, state.center_y)

    def fit_page(self) -> None:
        if self.scene().sceneRect().isEmpty():
            return
        self._remember_view()
        self.resetTransform()
        self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def actual_size(self) -> None:
        if self.scene().sceneRect().isEmpty():
            return
        center = self.mapToScene(self.viewport().rect().center())
        self._remember_view()
        self.resetTransform()
        self.centerOn(center)

    def fit_selection(self, bounds: QRectF) -> None:
        bounds = bounds.normalized().intersected(self.scene().sceneRect())
        if bounds.isEmpty():
            return
        self._remember_view()
        self.resetTransform()
        self.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)

    def previous_view(self) -> None:
        if self._view_history:
            self.restore_viewport(self._view_history.pop())

    def _remember_view(self) -> None:
        if self.scene().sceneRect().isEmpty():
            return
        state = self.viewport_state()
        if not self._view_history or self._view_history[-1] != state:
            self._view_history.append(state)
            if len(self._view_history) > 32:
                self._view_history.pop(0)

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        if self._pixmap_item is None or event.angleDelta().y() == 0:
            super().wheelEvent(event)
            return
        factor = self.ZOOM_STEP if event.angleDelta().y() > 0 else 1.0 / self.ZOOM_STEP
        target = min(max(self.current_scale * factor, self.MIN_SCALE), self.MAX_SCALE)
        if target != self.current_scale:
            self._remember_view()
            applied = target / self.current_scale
            self.scale(applied, applied)
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._middle_pan_position is not None:
            delta = event.position().toPoint() - self._middle_pan_position
            self._middle_pan_position = event.position().toPoint()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return
        adapter = self._coordinate_adapter
        if adapter is not None:
            self.cursor_position_changed.emit(
                adapter.scene_to_image(self.mapToScene(event.position().toPoint()), clamp=True)
            )
        if self._drag_start is not None and self._active_role is not None:
            end = self.mapToScene(event.position().toPoint())
            rect = QRectF(self._drag_start, end).normalized().intersected(self.scene().sceneRect())
            if self._roi_preview is not None:
                self._roi_preview.setRect(rect)
            self.region_preview_changed.emit(rect)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def set_roi_tool(self, role: RasterRegionRole | None) -> None:
        self._drag_start = None
        self._remove_roi_preview()
        self._active_role = role
        self._axis_mode = False
        self._calibration_mode = False
        self.setDragMode(
            QGraphicsView.DragMode.NoDrag
            if role is not None
            else QGraphicsView.DragMode.ScrollHandDrag
        )

    def set_axis_tool(self) -> None:
        self._drag_start = None
        self._remove_roi_preview()
        self._active_role = None
        self._axis_mode = True
        self._calibration_mode = False
        self.setDragMode(QGraphicsView.DragMode.NoDrag)

    def set_calibration_tool(self) -> None:
        self._drag_start = None
        self._remove_roi_preview()
        self._active_role = None
        self._axis_mode = False
        self._calibration_mode = True
        self.setDragMode(QGraphicsView.DragMode.NoDrag)

    def add_region(self, region: RasterRegionRevision, changed) -> RoiGraphicsItem:
        item = RoiGraphicsItem(region, changed, self.region_preview_changed.emit)
        self.scene().addItem(item)
        self._register_item(
            item,
            CanvasLayerId.REGION,
            SelectionKind.REGION,
            region.region_id,
        )
        return item

    def add_axis(self, axis: RasterProfileAxisEvidence) -> QGraphicsLineItem:
        pen = QPen(AXIS_COLOUR, 2.0, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        item = self.scene().addLine(
            axis.pixel_start.x,
            axis.pixel_start.y,
            axis.pixel_end.x,
            axis.pixel_end.y,
            pen,
        )
        label = self.scene().addSimpleText(
            tr(
                "source_profile_workspace.axis_value0",
                value0=_catalog_value(_SECTION_SIDE_KEYS, axis.section_side.value),
            )
        )
        label.setBrush(AXIS_COLOUR)
        label.setPos(axis.pixel_start.x, axis.pixel_start.y)
        self._register_item(item, CanvasLayerId.AXIS, SelectionKind.AXIS, axis.axis_id)
        self._register_item(label, CanvasLayerId.AXIS)
        return item

    def add_calibration(self, calibration: CalibrationRevision) -> QGraphicsLineItem:
        pen = QPen(CALIBRATION_COLOUR, 3.0)
        pen.setCosmetic(True)
        item = self.scene().addLine(
            calibration.pixel_start.x,
            calibration.pixel_start.y,
            calibration.pixel_end.x,
            calibration.pixel_end.y,
            pen,
        )
        label = self.scene().addSimpleText(
            tr(
                "source_profile_workspace.calibration_overlay_value0_value1_value2",
                value0=f"{calibration.real_length:g}",
                value1=calibration.unit.value,
                value2=f"{calibration.units_per_pixel:.6g}",
            )
        )
        label.setBrush(CALIBRATION_COLOUR)
        label.setPos(calibration.pixel_start.x, calibration.pixel_start.y)
        self._register_item(
            item,
            CanvasLayerId.CALIBRATION,
            SelectionKind.CALIBRATION,
            calibration.calibration_id,
        )
        self._register_item(label, CanvasLayerId.CALIBRATION)
        return item

    def add_candidate(self, record: CandidateReviewRecord) -> QGraphicsItem:
        points = tuple(
            record.coordinate_transform.apply_inverse(point)
            for point in record.candidate.profile.geometry.points
        )
        path = QPainterPath(QPointF(points[0].x, points[0].y))
        for point in points[1:]:
            path.lineTo(point.x, point.y)
        if record.candidate.profile.geometry.closed:
            path.closeSubpath()
        colour = {
            CandidateReviewStatus.AWAITING: CANDIDATE_COLOUR,
            CandidateReviewStatus.ACCEPTED: QColor("#22c55e"),
            CandidateReviewStatus.REJECTED: QColor("#94a3b8"),
            CandidateReviewStatus.STALE: QColor("#ef4444"),
        }[record.status]
        style = (
            Qt.PenStyle.SolidLine
            if record.status in {CandidateReviewStatus.AWAITING, CandidateReviewStatus.ACCEPTED}
            else Qt.PenStyle.DashLine
        )
        pen = QPen(colour, 3.0, style)
        pen.setCosmetic(True)
        item = self.scene().addPath(path, pen)
        self._register_item(
            item,
            CanvasLayerId.CANDIDATE,
            SelectionKind.CANDIDATE,
            record.candidate.id,
        )
        return item

    @property
    def layer_registry(self) -> CanvasLayerRegistry:
        return self._layers

    def set_layer_visibility(self, layer_id: CanvasLayerId, visible: bool) -> None:
        self._layers.update(layer_id, visible=visible)
        self._apply_layer_state(layer_id)

    def set_layer_opacity(self, layer_id: CanvasLayerId, opacity: float) -> None:
        self._layers.update(layer_id, opacity=opacity)
        self._apply_layer_state(layer_id)

    def set_layer_selectable(self, layer_id: CanvasLayerId, selectable: bool) -> None:
        self._layers.update(layer_id, selectable=selectable)
        self._apply_layer_state(layer_id)

    def clear_evidence_items(self) -> None:
        self._selection_syncing = True
        try:
            for layer_id in (
                CanvasLayerId.REGION,
                CanvasLayerId.AXIS,
                CanvasLayerId.CALIBRATION,
                CanvasLayerId.CANDIDATE,
            ):
                for item in tuple(self._layer_items[layer_id]):
                    if item.scene() is self.scene():
                        self.scene().removeItem(item)
                self._layer_items[layer_id].clear()
            self._entity_items = {
                key: item
                for key, item in self._entity_items.items()
                if item.scene() is self.scene()
            }
        finally:
            self._selection_syncing = False

    def select_entity(self, kind: SelectionKind, entity_id: EntityId) -> bool:
        item = self._entity_items.get((kind, entity_id))
        if item is None or not item.isVisible():
            return False
        self._selection_syncing = True
        try:
            self.scene().clearSelection()
            item.setSelected(True)
        finally:
            self._selection_syncing = False
        return True

    def evidence_item_count(self) -> int:
        return sum(
            len(self._layer_items[layer_id])
            for layer_id in (
                CanvasLayerId.REGION,
                CanvasLayerId.AXIS,
                CanvasLayerId.CALIBRATION,
            )
        )

    def _register_item(
        self,
        item: QGraphicsItem,
        layer_id: CanvasLayerId,
        kind: SelectionKind | None = None,
        entity_id: EntityId | None = None,
    ) -> None:
        state = self._layers.state(layer_id)
        item.setData(ITEM_LAYER_KEY, layer_id.value)
        item.setZValue(state.z_order)
        item.setVisible(state.visible)
        item.setOpacity(state.opacity)
        selectable = state.selectable and kind is not None and entity_id is not None
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, selectable)
        if kind is not None and entity_id is not None:
            item.setData(ITEM_KIND_KEY, kind.value)
            item.setData(ITEM_ID_KEY, entity_id)
            self._entity_items[(kind, entity_id)] = item
        self._layer_items[layer_id].append(item)

    def _apply_layer_state(self, layer_id: CanvasLayerId) -> None:
        state = self._layers.state(layer_id)
        for item in self._layer_items[layer_id]:
            item.setVisible(state.visible)
            item.setOpacity(state.opacity)
            has_entity = item.data(ITEM_ID_KEY) is not None
            item.setFlag(
                QGraphicsItem.GraphicsItemFlag.ItemIsSelectable,
                state.selectable and has_entity,
            )

    def _reset_item_indexes(self) -> None:
        self._layer_items = {layer.layer_id: [] for layer in self._layers.ordered()}
        self._entity_items.clear()

    def _scene_selection_changed(self) -> None:
        if self._selection_syncing:
            return
        selected = sorted(
            self.scene().selectedItems(),
            key=lambda item: item.zValue(),
            reverse=True,
        )
        if not selected:
            self.entity_selection_cleared.emit()
            return
        item = selected[0]
        try:
            kind = SelectionKind(item.data(ITEM_KIND_KEY))
        except (TypeError, ValueError):
            return
        entity_id = item.data(ITEM_ID_KEY)
        if isinstance(entity_id, EntityId):
            self.entity_selected.emit(kind, entity_id)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() is Qt.MouseButton.MiddleButton:
            self._remember_view()
            self._middle_pan_position = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if (
            self._active_role is None
            and not self._axis_mode
            and not self._calibration_mode
            or event.button() is not Qt.MouseButton.LeftButton
        ):
            super().mousePressEvent(event)
            return
        drag_start = self.mapToScene(event.position().toPoint())
        self._drag_start = drag_start
        if self._active_role is not None:
            colour = (
                PROFILE_COLOUR if self._active_role is RasterRegionRole.PROFILE else SCALE_COLOUR
            )
            pen = QPen(colour, 2.0, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            self._roi_preview = self.scene().addRect(QRectF(drag_start, drag_start), pen)
            self._roi_preview.setBrush(QColor(colour.red(), colour.green(), colour.blue(), 20))
            self._roi_preview.setZValue(self._layers.state(CanvasLayerId.REGION).z_order + 1.0)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() is Qt.MouseButton.MiddleButton and self._middle_pan_position is not None:
            self._middle_pan_position = None
            self.unsetCursor()
            event.accept()
            return
        if (
            self._active_role is None
            and not self._axis_mode
            and not self._calibration_mode
            or self._drag_start is None
        ):
            super().mouseReleaseEvent(event)
            return
        end = self.mapToScene(event.position().toPoint())
        start = self._drag_start
        self._drag_start = None
        if self._axis_mode:
            if start != end:
                self.axis_requested.emit(start, end)
        elif self._calibration_mode:
            if start != end:
                self.calibration_requested.emit(start, end)
        else:
            rect = (
                self._roi_preview.rect()
                if self._roi_preview is not None
                else QRectF(start, end).normalized().intersected(self.scene().sceneRect())
            )
            self._remove_roi_preview()
            if rect.width() >= 2.0 and rect.height() >= 2.0:
                self.roi_requested.emit(self._active_role, rect.topLeft(), rect.bottomRight())
        event.accept()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape:
            if self._drag_start is not None or self._roi_preview is not None:
                self._drag_start = None
                self._remove_roi_preview()
                event.accept()
                return
            selected_roi = next(
                (
                    item
                    for item in self.scene().selectedItems()
                    if isinstance(item, RoiGraphicsItem)
                ),
                None,
            )
            if selected_roi is not None and selected_roi.cancel_gesture():
                event.accept()
                return
        if event.key() in {
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
        }:
            step = 10.0 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1.0
            deltas = {
                Qt.Key.Key_Left: (-step, 0.0),
                Qt.Key.Key_Right: (step, 0.0),
                Qt.Key.Key_Up: (0.0, -step),
                Qt.Key.Key_Down: (0.0, step),
            }
            delta_x, delta_y = deltas[event.key()]
            self.region_nudge_requested.emit(delta_x, delta_y)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pan = True
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Space and self._space_pan and not event.isAutoRepeat():
            self._space_pan = False
            self.setDragMode(
                QGraphicsView.DragMode.NoDrag
                if self._active_role is not None or self._axis_mode or self._calibration_mode
                else QGraphicsView.DragMode.ScrollHandDrag
            )
            event.accept()
            return
        super().keyReleaseEvent(event)

    def _remove_roi_preview(self) -> None:
        if self._roi_preview is not None and self._roi_preview.scene() is self.scene():
            self.scene().removeItem(self._roi_preview)
        self._roi_preview = None


class SourceProfileWorkspace(QWidget):
    """Page switching, ROI overlays and source-health presentation."""

    entities_changed = Signal()
    navigation_requested = Signal(object, object)

    def __init__(
        self,
        service: SourcePageWorkspaceService,
        parent: QWidget | None = None,
        background_runner: BackgroundRunner | None = None,
        selection_store: SelectionStore | None = None,
        digitisation_port: RasterDigitisationLaunchPort | None = None,
        project_session_token: ProjectSessionToken | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._background_runner = background_runner or InlineBackgroundRunner()
        self._selection_store = selection_store
        self._digitisation_port = digitisation_port
        self._digitisation_capability = (
            None if digitisation_port is None else digitisation_port.capability()
        )
        self._project_session_token = project_session_token
        self._accept_job_results = True
        self._active_operations: dict[str, ActiveOperation] = {}
        self._selection_syncing = False
        self._source: ExternalSource | None = None
        self._pages: tuple = ()
        self._current_regions: dict[EntityId, RasterRegionRevision] = {}
        self._latest_axes_by_region: dict[EntityId, RasterProfileAxisEvidence] = {}
        self._current_calibrations: dict[EntityId, CalibrationRevision] = {}
        self._calibrations_by_scale: dict[EntityId, tuple[CalibrationRevision, ...]] = {}
        self._selected_calibration_by_scale: dict[EntityId, EntityId] = {}
        self._latest_calibrations_by_scale: dict[EntityId, CalibrationRevision] = {}
        self._pending_selection: SelectionContext | None = None
        self._active_evidence_selection: tuple[SelectionKind, EntityId] | None = None
        self._active_page_id: EntityId | None = None
        self._rendered_pages: dict[EntityId, RenderedPage] = {}
        self._page_viewports: dict[EntityId, CanvasViewportState] = {}
        self._digitisation_mode_by_region: dict[EntityId, str] = {}
        self._calibration_links: dict[EntityId, CalibrationSelection] = {}
        self._digitisation_parameter_controls: dict[str, QWidget] = {}
        self._digitisation_parameter_specs: dict[str, RasterParameterSpec] = {}
        self._digitisation_jobs: list[DigitisationJobPresentation] = []
        self._active_digitisation_job: int | None = None
        self._digitisation_sequence = 0
        self._digitisation_batch_sequence = 0
        self._build_ui()

    @property
    def source(self) -> ExternalSource | None:
        return self._source

    def reset_view(self) -> None:
        """Reset transient canvas navigation without changing persisted evidence."""

        self._canvas.reset_view()

    def fit_page(self) -> None:
        self._canvas.fit_page()

    def actual_size(self) -> None:
        self._canvas.actual_size()

    def previous_view(self) -> None:
        self._canvas.previous_view()

    def next_region(self) -> None:
        self._select_relative_profile_region(1)

    def previous_region(self) -> None:
        self._select_relative_profile_region(-1)

    def fit_selected_region(self) -> None:
        item = self._region_list.currentItem()
        if item is None:
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        self._canvas.fit_selection(
            QRectF(
                QPointF(region.top_left.x, region.top_left.y),
                QPointF(region.bottom_right.x, region.bottom_right.y),
            )
        )

    def connect_entities_changed(self, callback: Callable[[], None]) -> None:
        self.entities_changed.connect(callback)

    def refresh_entities(self) -> None:
        """Reload authoritative overlays for the active page without rerendering raster."""

        if self._active_page_id is not None:
            self._reload_regions(self._active_page_id)

    def connect_navigation_requested(
        self, callback: Callable[[SelectionKind, EntityId], None]
    ) -> None:
        self.navigation_requested.connect(callback)

    def apply_selection(self, selection: SelectionContext) -> None:
        """Reveal supported source evidence without mutating or rechecking source identity."""

        if selection.kind is SelectionKind.SOURCE:
            self._active_evidence_selection = None
            self.open_source(selection.primary_id)
            return
        if selection.kind is SelectionKind.PAGE:
            self._active_evidence_selection = None
            page = self._service.get_page(selection.primary_id)
            self._open_source_page(page.source_id, page.id)
            return
        if selection.kind not in {
            SelectionKind.REGION,
            SelectionKind.AXIS,
            SelectionKind.CALIBRATION,
        }:
            return
        located = self._locate_page_for_selection(selection.kind, selection.primary_id)
        if located is None:
            raise ValueError(
                tr(
                    "source_profile_workspace.selection_value0_is_not_available_value1",
                    value0=_catalog_value(_SELECTION_KIND_KEYS, selection.kind.value),
                    value1=selection.primary_id,
                )
            )
        source_id, page_id = located
        self._pending_selection = selection
        self._active_evidence_selection = (selection.kind, selection.primary_id)
        self._open_source_page(source_id, page_id)

    def register_path(
        self,
        path: Path,
        selected_indexes: tuple[int, ...] | None = None,
    ) -> ExternalSource | None:
        prepared = self._service.prepare(path)
        if selected_indexes is None:
            selected_indexes = self._choose_registration_pages(prepared)
            if selected_indexes is None:
                return None
        self._service.register_selected_pages(prepared, selected_indexes)
        self.open_source(prepared.source.id)
        self.entities_changed.emit()
        return prepared.source

    def register_path_async(
        self,
        path: Path,
        completed: Callable[[ExternalSource | None], None],
        failed: Callable[[Exception], None],
    ) -> None:
        self._health.setText(
            tr("source_profile_workspace.inspecting_and_fingerprinting_value0", value0=path.name)
        )
        self._submit_operation(
            "source-inspection",
            ActiveOperation(
                "source-inspection", SOURCE_INSPECTION_KIND, path.name, OperationState.RUNNING
            ),
            lambda: self._service.prepare(path),
            lambda result: self._finish_source_registration(result, completed, failed),
            failed,
        )

    def _finish_source_registration(
        self,
        result: object,
        completed: Callable[[ExternalSource | None], None],
        failed: Callable[[Exception], None],
    ) -> None:
        if not isinstance(result, PreparedSource):
            failed(TypeError("Unexpected source inspection result"))
            return
        selected_indexes = self._choose_registration_pages(result)
        if selected_indexes is None:
            self._show_source_health()
            completed(None)
            return
        try:
            self._service.register_selected_pages(result, selected_indexes)
            self.open_source(result.source.id)
        except Exception as error:
            failed(error)
            return
        self.entities_changed.emit()
        completed(result.source)

    def _choose_registration_pages(self, prepared: PreparedSource) -> tuple[int, ...] | None:
        if len(prepared.inspection.pages) == 1:
            return (prepared.inspection.pages[0].page_index,)
        dialog = PageSelectionDialog(prepared, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.selected_indexes()

    def add_pages(self, selected_indexes: tuple[int, ...] | None = None) -> tuple:
        if self._source is None:
            raise RuntimeError("No source is open")
        prepared = self._service.prepare_additional_pages(self._source.id)
        existing = frozenset(page.page_index for page in self._pages)
        if selected_indexes is None:
            dialog = PageSelectionDialog(prepared, self, existing)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return ()
            selected_indexes = dialog.selected_indexes()
        pages = self._service.add_selected_pages(self._source.id, selected_indexes)
        self.open_source(self._source.id)
        self.entities_changed.emit()
        return pages

    def add_pages_async(
        self,
        completed: Callable[[tuple], None],
        failed: Callable[[Exception], None],
    ) -> None:
        if self._source is None:
            failed(RuntimeError("No source is open"))
            return
        source_id = self._source.id
        existing = frozenset(page.page_index for page in self._pages)
        self._health.setText(tr("source_profile_workspace.inspecting_document_pages"))
        self._submit_operation(
            "source-inspection",
            ActiveOperation(
                "source-inspection",
                SOURCE_INSPECTION_KIND,
                str(source_id),
                OperationState.RUNNING,
            ),
            lambda: self._service.prepare_additional_pages(source_id),
            lambda result: self._finish_additional_pages(
                source_id, existing, result, completed, failed
            ),
            failed,
        )

    def _finish_additional_pages(
        self,
        source_id: EntityId,
        existing: frozenset[int],
        result: object,
        completed: Callable[[tuple], None],
        failed: Callable[[Exception], None],
    ) -> None:
        if not isinstance(result, PreparedSource):
            failed(TypeError("Unexpected document inspection result"))
            return
        dialog = PageSelectionDialog(result, self, existing)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self._show_source_health()
            completed(())
            return
        try:
            pages = self._service.add_selected_pages(source_id, dialog.selected_indexes())
            self.open_source(source_id)
        except Exception as error:
            failed(error)
            return
        self.entities_changed.emit()
        completed(pages)

    def open_source(self, source_id: EntityId) -> None:
        self._open_source_page(source_id, None)

    def _open_source_page(self, source_id: EntityId, requested_page_id: EntityId | None) -> None:
        if self._source is None or self._source.id != source_id:
            self._rendered_pages.clear()
        self._source = self._service.get_source(source_id)
        self._pages = self._service.list_pages(source_id)
        self._page_selector.blockSignals(True)
        self._page_selector.clear()
        for page in self._pages:
            self._page_selector.addItem(
                tr("source_profile_workspace.page_value0", value0=page.page_index + 1), page.id
            )
        if self._pages:
            index = next(
                (index for index, page in enumerate(self._pages) if page.id == requested_page_id),
                0,
            )
            self._page_selector.setCurrentIndex(index)
        self._page_selector.blockSignals(False)
        self._show_source_health()
        if self._pages:
            self._activate_page(index)
        else:
            self._page_details.setText(tr("source_profile_workspace.no_registered_pages"))
            self._canvas.clear_page()

    def relink(self, candidate_path: Path) -> None:
        if self._source is None:
            raise RuntimeError("No source is open")
        self._source = self._service.relink_source(self._source.id, candidate_path)
        self._show_source_health()
        self._activate_page(self._page_selector.currentIndex())

    def check_source(self, source_id: EntityId) -> ExternalSource:
        checked = self._service.check_source(source_id)
        if self._source is not None and self._source.id == source_id:
            self._source = checked
            self._show_source_health()
            if self._pages:
                if checked.availability is SourceAvailability.AVAILABLE:
                    self._activate_page(max(self._page_selector.currentIndex(), 0))
                else:
                    self._show_unavailable_page()
        return checked

    def relink_source(self, source_id: EntityId, candidate_path: Path) -> ExternalSource:
        relinked = self._service.relink_source(source_id, candidate_path)
        if self._source is not None and self._source.id == source_id:
            self._source = relinked
            self._show_source_health()
            if self._pages:
                self._activate_page(max(self._page_selector.currentIndex(), 0))
        return relinked

    def active_operations(self) -> tuple[ActiveOperation, ...]:
        """Jobs this workspace launched and that have not settled yet."""

        return tuple(self._active_operations.values())

    def _submit_operation(
        self,
        key: str,
        operation: ActiveOperation,
        work: Callable[[], object],
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> None:
        self._active_operations[key] = operation
        self._background_runner.submit(
            key, work, self._settled(key, succeeded), self._settled(key, failed)
        )

    def _submit_progress_operation(
        self,
        key: str,
        operation: ActiveOperation,
        owner_project_id: str | None,
        owner_entity_id: str,
        work: Callable[[BackgroundTaskControl], object],
        progressed: Callable[[BackgroundTaskProgress], None],
        succeeded: Callable[[object], None],
        failed: Callable[[Exception], None],
    ) -> None:
        self._active_operations[key] = operation
        self._background_runner.submit_with_progress(
            key,
            owner_project_id,
            owner_entity_id,
            work,
            progressed,
            self._settled(key, succeeded),
            self._settled(key, failed),
        )

    def _settled[T](self, key: str, callback: Callable[[T], None]) -> Callable[[T], None]:
        def deliver(value: T) -> None:
            self._active_operations.pop(key, None)
            callback(value)

        return deliver

    def _cancel_operation(self, key: str) -> None:
        self._active_operations.pop(key, None)
        self._background_runner.cancel(key)

    def cancel_source_inspection(self) -> None:
        self._cancel_operation("source-inspection")
        self._health.setText(
            tr(
                "source_profile_workspace.source_inspection_cancellation_requested_file_reading_may_finish"
            )
        )

    def teardown_project(self) -> None:
        """Invalidate callbacks before the shell closes the project storage session."""

        self._accept_job_results = False
        # Every job this workspace still reports belongs to the project being closed; a
        # hand-kept list here once forgot the page render and let its late result reach
        # the closed session.
        for key in tuple(self._active_operations):
            self._cancel_operation(key)
        for job in tuple(self._digitisation_jobs):
            if job.state not in {
                DigitisationJobState.QUEUED,
                DigitisationJobState.RUNNING,
                DigitisationJobState.CANCELLING,
            }:
                continue
            self._cancel_operation(job.job_id)
            self._set_digitisation_job(
                replace(
                    job,
                    state=DigitisationJobState.CANCELLED,
                    message=(
                        tr(
                            "source_profile_workspace.project_closed_the_late_backend_result_is_ignored"
                        )
                    ),
                )
            )

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self._health = QLabel(tr("source_profile_workspace.no_source_is_open"))
        self._health.setWordWrap(True)
        layout.addWidget(self._health)
        self._page_details = QLabel(tr("source_profile_workspace.no_registered_page_is_active"))
        self._page_details.setObjectName("source-profile.page-details")
        self._page_details.setWordWrap(True)
        layout.addWidget(self._page_details)
        actions = QHBoxLayout()
        self._page_selector = QComboBox()
        self._page_selector.currentIndexChanged.connect(self._activate_page)
        profile_button = QPushButton(tr("source_profile_workspace.draw_profile_roi"))
        scale_button = QPushButton(tr("source_profile_workspace.draw_scale_roi"))
        axis_button = QPushButton(tr("source_profile_workspace.draw_profile_axis"))
        calibration_button = QPushButton(tr("source_profile_workspace.draw_scale_segment"))
        pan_button = QPushButton(tr("source_profile_workspace.pan"))
        fit_page_button = QPushButton(tr("source_profile_workspace.fit_page"))
        actual_size_button = QPushButton(tr("source_profile_workspace.100"))
        previous_view_button = QPushButton(tr("source_profile_workspace.previous_view"))
        fit_region_button = QPushButton(tr("source_profile_workspace.fit_roi"))
        self._raster_tool_controls = (
            profile_button,
            scale_button,
            axis_button,
            calibration_button,
        )
        profile_button.clicked.connect(lambda: self._canvas.set_roi_tool(RasterRegionRole.PROFILE))
        scale_button.clicked.connect(lambda: self._canvas.set_roi_tool(RasterRegionRole.SCALE))
        axis_button.clicked.connect(self._start_axis_tool)
        calibration_button.clicked.connect(self._start_calibration_tool)
        pan_button.clicked.connect(lambda: self._canvas.set_roi_tool(None))
        fit_page_button.clicked.connect(self.fit_page)
        actual_size_button.clicked.connect(self.actual_size)
        previous_view_button.clicked.connect(self.previous_view)
        fit_region_button.clicked.connect(self.fit_selected_region)
        actions.addWidget(self._page_selector)
        actions.addWidget(profile_button)
        actions.addWidget(scale_button)
        actions.addWidget(axis_button)
        actions.addWidget(calibration_button)
        actions.addWidget(pan_button)
        actions.addWidget(fit_page_button)
        actions.addWidget(actual_size_button)
        actions.addWidget(previous_view_button)
        actions.addWidget(fit_region_button)
        layout.addLayout(actions)
        self._canvas = SourceCanvas()
        self._canvas.roi_requested.connect(self._create_region)
        self._canvas.axis_requested.connect(self._create_axis)
        self._canvas.calibration_requested.connect(self._create_calibration)
        self._canvas.cursor_position_changed.connect(self._update_coordinate_readout)
        self._canvas.entity_selected.connect(self._canvas_entity_selected)
        self._canvas.entity_selection_cleared.connect(self._canvas_selection_cleared)
        self._canvas.region_nudge_requested.connect(self._nudge_selected)
        self._canvas.region_preview_changed.connect(self._show_region_preview)
        self._coordinate_readout = QLabel(tr("source_profile_workspace.cursor"))
        self._coordinate_readout.setObjectName("source-profile.coordinate-readout")
        self._region_list = QListWidget()
        self._region_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._region_list.currentItemChanged.connect(self._load_region_bounds)
        self._region_list.itemSelectionChanged.connect(self._update_digitisation_readiness)
        inspector = QWidget()
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.addWidget(QLabel(tr("source_profile_workspace.regions")))
        inspector_layout.addWidget(self._region_list)
        form = QFormLayout()
        self._label = QLineEdit()
        self._label.setMaxLength(160)
        self._label.setObjectName("source-profile.region-label")
        form.addRow(tr("source_profile_workspace.name"), self._label)
        self._bounds = tuple(QDoubleSpinBox() for _ in range(4))
        for name, control in zip(
            (
                tr("source_profile_workspace.left"),
                tr("source_profile_workspace.top"),
                tr("source_profile_workspace.right"),
                tr("source_profile_workspace.bottom"),
            ),
            self._bounds,
            strict=True,
        ):
            control.setRange(0.0, 1_000_000.0)
            form.addRow(name, control)
        inspector_layout.addLayout(form)
        self._section_side = QComboBox()
        self._section_side.addItem(
            tr("source_profile_workspace.technical_profile_left_of_axis"), ProfileSectionSide.LEFT
        )
        self._section_side.addItem(
            tr("source_profile_workspace.technical_profile_right_of_axis"), ProfileSectionSide.RIGHT
        )
        inspector_layout.addWidget(self._section_side)
        calibration_form = QFormLayout()
        self._calibration_selector = QComboBox()
        self._calibration_selector.setObjectName("source-profile.calibration-selector")
        self._calibration_selector.currentIndexChanged.connect(self._calibration_selection_changed)
        self._real_length = QDoubleSpinBox()
        self._real_length.setRange(0.001, 1_000_000.0)
        self._real_length.setDecimals(4)
        self._real_length.setValue(10.0)
        self._length_uncertainty = QDoubleSpinBox()
        self._length_uncertainty.setRange(0.0, 1_000_000.0)
        self._length_uncertainty.setDecimals(4)
        self._length_uncertainty.setSpecialValueText(tr("source_profile_workspace.not_specified"))
        self._length_unit = QComboBox()
        for unit in (LengthUnit.MILLIMETRE, LengthUnit.CENTIMETRE, LengthUnit.METRE):
            self._length_unit.addItem(unit.value, unit)
        calibration_form.addRow(
            tr("source_profile_workspace.calibration"), self._calibration_selector
        )
        self._calibration_endpoints = tuple(QDoubleSpinBox() for _ in range(4))
        for name, control in zip(
            (
                tr("source_profile_workspace.segment_start_x"),
                tr("source_profile_workspace.segment_start_y"),
                tr("source_profile_workspace.segment_end_x"),
                tr("source_profile_workspace.segment_end_y"),
            ),
            self._calibration_endpoints,
            strict=True,
        ):
            control.setRange(0.0, 1_000_000.0)
            control.setDecimals(3)
            control.setKeyboardTracking(False)
            calibration_form.addRow(name, control)
        calibration_form.addRow(tr("source_profile_workspace.scale_length"), self._real_length)
        calibration_form.addRow(tr("source_profile_workspace.unit"), self._length_unit)
        calibration_form.addRow(
            tr("source_profile_workspace.uncertainty"), self._length_uncertainty
        )
        inspector_layout.addLayout(calibration_form)
        self._calibration_summary = QLabel(
            tr("source_profile_workspace.select_a_scale_roi_to_inspect_calibration")
        )
        self._calibration_summary.setWordWrap(True)
        self._calibration_summary.setObjectName("source-profile.calibration-summary")
        self._calibration_error = QLabel("")
        self._calibration_error.setWordWrap(True)
        self._calibration_error.setObjectName("source-profile.calibration-error")
        inspector_layout.addWidget(self._calibration_summary)
        inspector_layout.addWidget(self._calibration_error)
        apply_calibration_button = QPushButton(
            tr("source_profile_workspace.apply_calibration_value")
        )
        apply_segment_button = QPushButton(tr("source_profile_workspace.apply_segment_endpoints"))
        cancel_calibration_button = QPushButton(
            tr("source_profile_workspace.cancel_calibration_edit")
        )
        duplicate_calibration_button = QPushButton(
            tr("source_profile_workspace.duplicate_calibration")
        )
        self._raster_evidence_edit_controls = (
            apply_calibration_button,
            apply_segment_button,
            duplicate_calibration_button,
        )
        apply_calibration_button.clicked.connect(self._apply_calibration_value)
        apply_segment_button.clicked.connect(self._apply_calibration_segment)
        cancel_calibration_button.clicked.connect(self._cancel_calibration_edit)
        duplicate_calibration_button.clicked.connect(self._duplicate_calibration)
        inspector_layout.addWidget(apply_calibration_button)
        inspector_layout.addWidget(apply_segment_button)
        inspector_layout.addWidget(cancel_calibration_button)
        inspector_layout.addWidget(duplicate_calibration_button)
        inspector_layout.addWidget(QLabel(tr("source_profile_workspace.digitisation")))
        self._digitisation_backend = QLabel()
        self._digitisation_backend.setWordWrap(True)
        self._digitisation_backend.setObjectName("source-profile.digitisation-backend")
        self._digitisation_mode = QComboBox()
        self._digitisation_mode.setObjectName("source-profile.digitisation-mode")
        self._digitisation_mode.currentIndexChanged.connect(self._digitisation_mode_changed)
        self._digitisation_apply_mode = QPushButton(
            tr("source_profile_workspace.apply_calibration_pixel_only_mode")
        )
        self._digitisation_unlink = QPushButton(tr("source_profile_workspace.unlink_calibration"))
        self._digitisation_apply_mode.clicked.connect(self._apply_digitisation_mode)
        self._digitisation_unlink.clicked.connect(self._unlink_digitisation_calibration)
        self._digitisation_link_summary = QLabel(
            tr("source_profile_workspace.no_calibration_is_linked_to_this_profile_roi")
        )
        self._digitisation_link_summary.setWordWrap(True)
        self._digitisation_link_summary.setObjectName("source-profile.digitisation-link-summary")
        self._digitisation_readiness = QLabel(tr("source_profile_workspace.select_a_profile_roi"))
        self._digitisation_readiness.setWordWrap(True)
        self._digitisation_readiness.setObjectName("source-profile.digitisation-readiness")
        inspector_layout.addWidget(self._digitisation_backend)
        inspector_layout.addWidget(self._digitisation_mode)
        inspector_layout.addWidget(self._digitisation_apply_mode)
        inspector_layout.addWidget(self._digitisation_unlink)
        inspector_layout.addWidget(self._digitisation_link_summary)
        inspector_layout.addWidget(self._digitisation_readiness)
        self._digitisation_parameter_form = QFormLayout()
        inspector_layout.addLayout(self._digitisation_parameter_form)
        self._digitisation_advanced = QCheckBox(tr("source_profile_workspace.advanced_parameters"))
        self._digitisation_advanced.toggled.connect(self._set_advanced_parameters_visible)
        self._digitisation_reset = QPushButton(
            tr("source_profile_workspace.reset_digitisation_parameters")
        )
        self._digitisation_run = QPushButton(tr("source_profile_workspace.run_digitisation"))
        self._digitisation_batch = QPushButton(
            tr("source_profile_workspace.run_selected_roi_batch")
        )
        self._digitisation_retry = QPushButton(tr("source_profile_workspace.retry_failed_job"))
        self._digitisation_cancel = QPushButton(tr("source_profile_workspace.cancel_digitisation"))
        self._digitisation_reset.clicked.connect(self._reset_digitisation_parameters)
        self._digitisation_run.clicked.connect(self._run_digitisation)
        self._digitisation_batch.clicked.connect(self._run_batch_digitisation)
        self._digitisation_retry.clicked.connect(self._retry_failed_digitisation)
        self._digitisation_cancel.clicked.connect(self._cancel_digitisation)
        inspector_layout.addWidget(self._digitisation_advanced)
        inspector_layout.addWidget(self._digitisation_reset)
        inspector_layout.addWidget(self._digitisation_run)
        inspector_layout.addWidget(self._digitisation_batch)
        inspector_layout.addWidget(self._digitisation_retry)
        inspector_layout.addWidget(self._digitisation_cancel)
        self._digitisation_job_status = QLabel(
            tr("source_profile_workspace.digitisation_has_not_been_run")
        )
        self._digitisation_job_status.setWordWrap(True)
        self._digitisation_job_status.setObjectName("source-profile.digitisation-job")
        self._digitisation_candidates = QListWidget()
        self._digitisation_candidates.setObjectName("source-profile.digitisation-candidates")
        self._digitisation_candidates.currentItemChanged.connect(
            self._digitisation_candidate_selected
        )
        self._digitisation_candidates.itemActivated.connect(
            lambda _item: self._review_selected_candidate()
        )
        self._review_candidate = QPushButton(
            tr("source_profile_workspace.review_selected_candidate")
        )
        self._review_candidate.clicked.connect(self._review_selected_candidate)
        inspector_layout.addWidget(self._digitisation_job_status)
        inspector_layout.addWidget(self._digitisation_candidates)
        inspector_layout.addWidget(self._review_candidate)
        self._build_digitisation_parameter_form()
        apply_button = QPushButton(tr("source_profile_workspace.apply_bounds"))
        rename_button = QPushButton(tr("source_profile_workspace.rename_roi"))
        duplicate_button = QPushButton(tr("source_profile_workspace.duplicate_roi"))
        delete_button = QPushButton(tr("source_profile_workspace.delete_roi"))
        previous_region_button = QPushButton(tr("source_profile_workspace.previous_profile_roi"))
        next_region_button = QPushButton(tr("source_profile_workspace.next_profile_roi"))
        self._raster_evidence_edit_controls = (
            *self._raster_evidence_edit_controls,
            apply_button,
            duplicate_button,
            delete_button,
        )
        apply_button.clicked.connect(self._apply_bounds)
        rename_button.clicked.connect(self._rename_selected)
        duplicate_button.clicked.connect(self._duplicate_selected)
        delete_button.clicked.connect(self._retire_selected)
        previous_region_button.clicked.connect(self.previous_region)
        next_region_button.clicked.connect(self.next_region)
        inspector_layout.addWidget(apply_button)
        inspector_layout.addWidget(rename_button)
        inspector_layout.addWidget(duplicate_button)
        inspector_layout.addWidget(delete_button)
        inspector_layout.addWidget(previous_region_button)
        inspector_layout.addWidget(next_region_button)
        splitter = QSplitter()
        splitter.addWidget(self._canvas)
        splitter.addWidget(inspector)
        splitter.setStretchFactor(0, 1)
        layout.addWidget(splitter)
        layout.addWidget(self._coordinate_readout)

        layer_controls = QHBoxLayout()
        layer_controls.addWidget(QLabel(tr("source_profile_workspace.layers")))
        self._layer_toggles: dict[CanvasLayerId, QCheckBox] = {}
        for layer_id, label in (
            (CanvasLayerId.RASTER, "Raster"),
            (CanvasLayerId.REGION, "Regions"),
            (CanvasLayerId.AXIS, "Axes"),
            (CanvasLayerId.CALIBRATION, "Calibrations"),
            (CanvasLayerId.CANDIDATE, "Candidates"),
        ):
            toggle = QCheckBox(label)
            toggle.setObjectName(f"source-profile.layer.{layer_id.value}.visible")
            toggle.setChecked(True)
            toggle.toggled.connect(
                lambda visible, current=layer_id: self._canvas.set_layer_visibility(
                    current, visible
                )
            )
            layer_controls.addWidget(toggle)
            self._layer_toggles[layer_id] = toggle
        layer_controls.addWidget(QLabel(tr("source_profile_workspace.raster_opacity")))
        self._raster_opacity = QSlider(Qt.Orientation.Horizontal)
        self._raster_opacity.setObjectName("source-profile.layer.raster.opacity")
        self._raster_opacity.setRange(0, 100)
        self._raster_opacity.setValue(100)
        self._raster_opacity.valueChanged.connect(
            lambda value: self._canvas.set_layer_opacity(CanvasLayerId.RASTER, value / 100.0)
        )
        layer_controls.addWidget(self._raster_opacity)
        layout.addLayout(layer_controls)

    def export_workspace_state(self) -> dict[str, str]:
        if self._active_page_id is not None and not self._canvas.scene().sceneRect().isEmpty():
            self._page_viewports[self._active_page_id] = self._canvas.viewport_state()
        viewports = {
            str(page_id): [state.scale, state.center_x, state.center_y]
            for page_id, state in self._page_viewports.items()
        }
        visibility = {
            layer_id.value: toggle.isChecked() for layer_id, toggle in self._layer_toggles.items()
        }
        return {
            "page_viewports": json.dumps(viewports, sort_keys=True, separators=(",", ":")),
            "layer_visibility": json.dumps(visibility, sort_keys=True, separators=(",", ":")),
            "raster_opacity": str(self._raster_opacity.value()),
        }

    def restore_workspace_state(self, state: dict[str, str]) -> None:
        try:
            raw_viewports = json.loads(state.get("page_viewports", "{}"))
            if isinstance(raw_viewports, dict):
                restored: dict[EntityId, CanvasViewportState] = {}
                for page_id, values in raw_viewports.items():
                    if not isinstance(values, list) or len(values) != 3:
                        continue
                    restored[EntityId(str(page_id))] = CanvasViewportState(
                        float(values[0]), float(values[1]), float(values[2])
                    )
                self._page_viewports = restored
        except (TypeError, ValueError, json.JSONDecodeError):
            self._page_viewports = {}
        try:
            visibility = json.loads(state.get("layer_visibility", "{}"))
            if isinstance(visibility, dict):
                for layer_id, toggle in self._layer_toggles.items():
                    value = visibility.get(layer_id.value)
                    if isinstance(value, bool):
                        toggle.setChecked(value)
            opacity = int(state.get("raster_opacity", "100"))
            self._raster_opacity.setValue(min(max(opacity, 0), 100))
        except (TypeError, ValueError, json.JSONDecodeError):
            return

    def _show_source_health(self) -> None:
        if self._source is None:
            self._health.setText(tr("source_profile_workspace.no_source_is_open"))
            return
        status = self._source.availability
        if status is SourceAvailability.AVAILABLE:
            self._health.setText(
                tr(
                    "source_profile_workspace.available_external_file_is_referenced_value0",
                    value0=self._source.path,
                )
            )
        elif status is SourceAvailability.MISSING:
            self._health.setText(
                tr(
                    "source_profile_workspace.missing_source_saved_roi_evidence_remains_available_choose"
                )
            )
        else:
            self._health.setText(
                tr("source_profile_workspace.changed_source_saved_roi_evidence_is_preserved_verify")
            )
        self._update_source_action_state()

    def _update_source_action_state(self) -> None:
        available = bool(
            self._source
            and self._source.availability is SourceAvailability.AVAILABLE
            and self._canvas.has_raster
        )
        for control in (*self._raster_tool_controls, *self._raster_evidence_edit_controls):
            control.setEnabled(available)
            control.setToolTip(
                ""
                if available
                else tr("source_profile_workspace.check_or_relink_the_source_before_editing_raster")
            )
        if not available:
            self._canvas.set_roi_tool(None)
        self._update_digitisation_readiness()

    def _show_unavailable_page(self) -> None:
        index = self._page_selector.currentIndex()
        if not 0 <= index < len(self._pages):
            self._canvas.clear_page()
            return
        page = self._pages[index]
        self._active_page_id = page.id
        self._canvas.set_unavailable_page(page.pixel_width, page.pixel_height)
        self._reload_regions(page.id)

    def _activate_page(self, index: int) -> None:
        if not 0 <= index < len(self._pages):
            return
        if self._active_page_id is not None and not self._canvas.scene().sceneRect().isEmpty():
            self._page_viewports[self._active_page_id] = self._canvas.viewport_state()
        page = self._pages[index]
        self._active_page_id = page.id
        rasterisation = page.rasterisation
        renderer = (
            tr("source_profile_workspace.original_raster_pixels")
            if rasterisation is None
            else tr(
                "source_profile_workspace.rendered_by_value0_value1_at_value2_value3_dpi",
                value0=rasterisation.renderer_id,
                value1=rasterisation.renderer_version,
                value2=f"{rasterisation.resolution_x_dpi:g}",
                value3=f"{rasterisation.resolution_y_dpi:g}",
            )
        )
        self._page_details.setText(
            tr(
                "source_profile_workspace.page_identity_value0_original_coordinates_value1_value2_px",
                value0=page.id,
                value1=page.pixel_width,
                value2=page.pixel_height,
                value3=renderer,
            )
        )
        self._reload_regions(page.id)
        try:
            prepared = self._service.prepare_page_render(page.id)
        except (OSError, ValueError) as error:
            self._canvas.set_unavailable_page(page.pixel_width, page.pixel_height)
            self._health.setText(
                tr(
                    "source_profile_workspace.render_unavailable_value0_saved_evidence_is_preserved",
                    value0=error,
                )
            )
            self._reload_regions(page.id)
            self._update_source_action_state()
            return
        self._canvas.clear_page()
        self._update_source_action_state()
        self._health.setText(
            tr("source_profile_workspace.loading_page_value0", value0=page.page_index + 1)
        )
        self._submit_operation(
            "source-page-render",
            ActiveOperation(
                "source-page-render", PAGE_RENDER_KIND, str(page.id), OperationState.RUNNING
            ),
            lambda: self._service.render_prepared_page(prepared),
            lambda result: self._finish_page_render(page.id, result),
            lambda error: self._fail_page_render(page.id, error),
        )

    def _finish_page_render(self, page_id: EntityId, result: object) -> None:
        if page_id != self._active_page_id:
            return
        if not isinstance(result, RenderedPage):
            self._fail_page_render(page_id, TypeError("Unexpected page render result"))
            return
        self._rendered_pages[page_id] = result
        page = self._service.get_page(page_id)
        self._canvas.set_page(result.image_bytes, page.pixel_width, page.pixel_height)
        saved_viewport = self._page_viewports.get(page_id)
        if saved_viewport is not None:
            self._canvas.restore_viewport(saved_viewport)
        self._show_source_health()
        self._reload_regions(page_id)

    def _fail_page_render(self, page_id: EntityId, error: Exception) -> None:
        if page_id != self._active_page_id:
            return
        self._rendered_pages.pop(page_id, None)
        page = self._service.get_page(page_id)
        self._canvas.set_unavailable_page(page.pixel_width, page.pixel_height)
        self._health.setText(
            tr(
                "source_profile_workspace.render_unavailable_value0_saved_evidence_is_preserved",
                value0=error,
            )
        )
        self._reload_regions(page_id)
        self._update_source_action_state()

    def _reload_regions(self, page_id: EntityId) -> None:
        current_item = self._region_list.currentItem()
        selected_region_id = (
            None if current_item is None else current_item.data(Qt.ItemDataRole.UserRole)
        )
        self._current_regions = {
            region.region_id: region for region in self._service.list_active_regions(page_id)
        }
        axes = self._service.list_current_axes(page_id)
        self._latest_axes_by_region = {axis.profile_region_id: axis for axis in axes}
        calibrations = self._service.list_current_calibrations(page_id)
        candidates = self._service.list_candidate_reviews(page_id, include_rejected=True)
        candidates_by_region: dict[EntityId, list[CandidateReviewRecord]] = {}
        for candidate in candidates:
            candidates_by_region.setdefault(candidate.evidence.profile_region_id, []).append(
                candidate
            )
        self._current_calibrations = {
            calibration.calibration_id: calibration for calibration in calibrations
        }
        grouped: dict[EntityId, list[CalibrationRevision]] = {}
        for calibration in calibrations:
            grouped.setdefault(calibration.scale_region_id, []).append(calibration)
        self._calibrations_by_scale = {
            scale_id: tuple(items) for scale_id, items in grouped.items()
        }
        self._latest_calibrations_by_scale = {}
        for scale_id, items in self._calibrations_by_scale.items():
            selected_id = self._selected_calibration_by_scale.get(scale_id)
            selected = next(
                (item for item in items if item.calibration_id == selected_id), items[0]
            )
            self._selected_calibration_by_scale[scale_id] = selected.calibration_id
            self._latest_calibrations_by_scale[scale_id] = selected
        self._canvas.clear_evidence_items()
        self._region_list.clear()
        for region in self._current_regions.values():
            self._canvas.add_region(region, self._commit_region_geometry)
            region_candidates = candidates_by_region.get(region.region_id, [])
            candidate_suffix = ""
            if region_candidates:
                statuses = ", ".join(
                    sorted(
                        {
                            _catalog_value(_CANDIDATE_STATUS_KEYS, candidate.status.value)
                            for candidate in region_candidates
                        }
                    )
                )
                candidate_suffix = tr(
                    "source_profile_workspace.candidate_summary_value0_value1",
                    value0=len(region_candidates),
                    value1=statuses,
                )
            item = QListWidgetItem(
                tr(
                    "source_profile_workspace.value0_value1_value2",
                    value0=_catalog_value(_REGION_ROLE_KEYS, region.role.value),
                    value1=region.label or region.region_id,
                    value2=candidate_suffix,
                )
            )
            item.setData(Qt.ItemDataRole.UserRole, region.region_id)
            item.setForeground(
                PROFILE_COLOUR if region.role is RasterRegionRole.PROFILE else SCALE_COLOUR
            )
            self._region_list.addItem(item)
        current_revision_ids = {region.revision_id for region in self._current_regions.values()}
        for axis in axes:
            if axis.profile_region_revision_id in current_revision_ids:
                self._canvas.add_axis(axis)
        for calibration in calibrations:
            if calibration.scale_region_revision_id in current_revision_ids:
                self._canvas.add_calibration(calibration)
        for candidate in candidates:
            if candidate.evidence.profile_region_revision_id in current_revision_ids:
                self._canvas.add_candidate(candidate)
        self._apply_pending_selection(page_id)
        if self._region_list.currentItem() is None and selected_region_id is not None:
            self._select_region(selected_region_id, select_canvas=False)
        selection = None if self._selection_store is None else self._selection_store.current
        if selection is not None:
            self._canvas.select_entity(selection.kind, selection.primary_id)
        elif self._active_evidence_selection is not None:
            self._canvas.select_entity(*self._active_evidence_selection)

    def _create_region(self, role, top_left: QPointF, bottom_right: QPointF) -> None:
        index = self._page_selector.currentIndex()
        if not 0 <= index < len(self._pages):
            return
        count = sum(region.role is role for region in self._current_regions.values()) + 1
        label = tr(
            "source_profile_workspace.default_roi_name_value0_value1",
            value0=_catalog_value(_REGION_ROLE_KEYS, role.value),
            value1=count,
        )
        try:
            created = self._service.create_region(
                self._pages[index].id,
                role,
                PixelPoint(top_left.x(), top_left.y()),
                PixelPoint(bottom_right.x(), bottom_right.y()),
                label,
            )
        except ValueError as error:
            self._health.setText(
                tr("source_profile_workspace.roi_was_not_created_value0", value0=error)
            )
            return
        self._reload_regions(self._pages[index].id)
        self._select_region(created.region_id)
        self.entities_changed.emit()

    def _commit_region_geometry(self, item: RoiGraphicsItem, rect: QRectF) -> None:
        try:
            revised = self._service.revise_region(
                item.region.revision_id,
                PixelPoint(rect.left(), rect.top()),
                PixelPoint(rect.right(), rect.bottom()),
            )
        except ValueError as error:
            self._health.setText(
                tr("source_profile_workspace.roi_bounds_were_not_saved_value0", value0=error)
            )
            if self._active_page_id is not None:
                self._reload_regions(self._active_page_id)
            return
        if self._active_page_id is not None:
            self._reload_regions(self._active_page_id)
            self._select_region(revised.region_id)
        self.entities_changed.emit()

    def _load_region_bounds(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None:
            return
        region = self._current_regions[current.data(Qt.ItemDataRole.UserRole)]
        self._label.setText(region.label or "")
        values = (
            region.top_left.x,
            region.top_left.y,
            region.bottom_right.x,
            region.bottom_right.y,
        )
        for control, value in zip(self._bounds, values, strict=True):
            control.setValue(value)
        axis = self._latest_axes_by_region.get(region.region_id)
        if axis is not None:
            self._section_side.setCurrentIndex(
                0 if axis.section_side is ProfileSectionSide.LEFT else 1
            )
        self._refresh_calibration_editor(region)
        self._refresh_digitisation_context(region)
        if not self._selection_syncing:
            self._active_evidence_selection = (SelectionKind.REGION, region.region_id)
            self._canvas.select_entity(SelectionKind.REGION, region.region_id)
            if self._selection_store is not None:
                self._selection_store.reveal(
                    SelectionKind.REGION,
                    region.region_id,
                    origin="source-profile.region-list",
                )

    def _update_coordinate_readout(self, point: PixelPoint) -> None:
        text = tr(
            "source_profile_workspace.cursor_x_value0_2f_px_y_value1_2f",
            value0=point.x,
            value1=point.y,
        )
        item = self._region_list.currentItem()
        if item is not None:
            region_id = item.data(Qt.ItemDataRole.UserRole)
            calibration = self._latest_calibrations_by_scale.get(region_id)
            if calibration is not None:
                text += tr(
                    "source_profile_workspace.x_value0_4g_value1_y_value2_4g_value3",
                    value0=point.x * calibration.units_per_pixel,
                    value1=calibration.unit.value,
                    value2=point.y * calibration.units_per_pixel,
                    value3=calibration.unit.value,
                )
            elif self._current_regions[region_id].role is RasterRegionRole.PROFILE:
                text += tr(
                    "source_profile_workspace.pixel_only_preview_uncalibrated_research_mode_is_explicit"
                )
        self._coordinate_readout.setText(text)

    def _show_region_preview(self, rect: QRectF) -> None:
        rect = rect.normalized().intersected(self._canvas.scene().sceneRect())
        self._coordinate_readout.setText(
            tr(
                "source_profile_workspace.roi_preview_x_value0_2f_y_value1_2f",
                value0=rect.left(),
                value1=rect.top(),
                value2=rect.width(),
                value3=rect.height(),
            )
        )

    def _start_axis_tool(self) -> None:
        item = self._region_list.currentItem()
        if item is None:
            self._health.setText(
                tr("source_profile_workspace.select_a_profile_roi_before_drawing_its_axis")
            )
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        if region.role is not RasterRegionRole.PROFILE:
            self._health.setText(
                tr("source_profile_workspace.a_profile_axis_can_only_be_attached_to")
            )
            return
        self._canvas.set_axis_tool()

    def _create_axis(self, start: QPointF, end: QPointF) -> None:
        item = self._region_list.currentItem()
        if item is None:
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        side = ProfileSectionSide(str(self._section_side.currentData()))
        current = self._latest_axes_by_region.get(region.region_id)
        parent_ids = (
            (region.revision_id,)
            if current is None
            else (
                region.revision_id,
                current.revision_id,
            )
        )
        provenance = Provenance(
            "manual.profile-axis",
            "reconstellate.desktop",
            parent_ids=parent_ids,
            implementation_version="1",
        )
        try:
            if current is None:
                self._service.define_axis(
                    region,
                    PixelPoint(start.x(), start.y()),
                    PixelPoint(end.x(), end.y()),
                    side,
                    provenance,
                )
            else:
                self._service.revise_axis(
                    current.revision_id,
                    region,
                    PixelPoint(start.x(), start.y()),
                    PixelPoint(end.x(), end.y()),
                    side,
                    provenance,
                )
        except ValueError as error:
            self._health.setText(
                tr("source_profile_workspace.axis_was_not_saved_value0", value0=error)
            )
            return
        self._canvas.set_roi_tool(None)
        self._reload_current_page()
        self.entities_changed.emit()

    def _start_calibration_tool(self) -> None:
        item = self._region_list.currentItem()
        if item is None:
            self._health.setText(
                tr("source_profile_workspace.select_a_scale_roi_before_drawing_its_measurement")
            )
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        if region.role is not RasterRegionRole.SCALE:
            self._health.setText(
                tr("source_profile_workspace.a_calibration_segment_can_only_be_attached_to")
            )
            return
        self._canvas.set_calibration_tool()

    def _create_calibration(self, start: QPointF, end: QPointF) -> None:
        item = self._region_list.currentItem()
        if item is None:
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        unit = LengthUnit(str(self._length_unit.currentData()))
        current = self._latest_calibrations_by_scale.get(region.region_id)
        if current is not None and not self._confirm_calibration_revision(
            current, self._service.calibration_dependency_summary(current.revision_id)
        ):
            self._canvas.set_roi_tool(None)
            return
        try:
            if current is None:
                self._service.define_calibration(
                    region,
                    PixelPoint(start.x(), start.y()),
                    PixelPoint(end.x(), end.y()),
                    self._real_length.value(),
                    unit,
                    self._calibration_uncertainty(),
                )
            else:
                revised = self._service.revise_calibration_segment(
                    current.revision_id,
                    region,
                    PixelPoint(start.x(), start.y()),
                    PixelPoint(end.x(), end.y()),
                )
        except ValueError as error:
            self._health.setText(
                tr("source_profile_workspace.calibration_was_not_saved_value0", value0=error)
            )
            return
        self._canvas.set_roi_tool(None)
        self._reload_current_page()
        if current is not None:
            self._show_calibration_change_status(revised)
        self.entities_changed.emit()

    def _apply_calibration_value(self) -> None:
        region = self._selected_scale_region()
        if region is None:
            self._calibration_error.setText(
                tr("source_profile_workspace.select_a_scale_roi_with_a_saved_calibration")
            )
            return
        current = self._latest_calibrations_by_scale.get(region.region_id)
        if current is None:
            self._calibration_error.setText(
                tr("source_profile_workspace.draw_a_scale_segment_first_value_changes_require")
            )
            return
        summary = self._service.calibration_dependency_summary(current.revision_id)
        if not self._confirm_calibration_revision(current, summary):
            return
        try:
            revised = self._service.revise_calibration_value(
                current.revision_id,
                region,
                self._real_length.value(),
                LengthUnit(str(self._length_unit.currentData())),
                self._calibration_uncertainty(),
            )
        except ValueError as error:
            self._calibration_error.setText(
                tr(
                    "source_profile_workspace.calibration_value_was_not_saved_value0_correct_the",
                    value0=error,
                )
            )
            return
        self._selected_calibration_by_scale[region.region_id] = revised.calibration_id
        self._reload_regions(region.page_id)
        self._select_region(region.region_id)
        self._show_calibration_change_status(revised)
        self.entities_changed.emit()

    def _apply_calibration_segment(self) -> None:
        region = self._selected_scale_region()
        if region is None:
            self._calibration_error.setText(
                tr("source_profile_workspace.select_a_scale_roi_with_a_saved_calibration_2")
            )
            return
        current = self._latest_calibrations_by_scale.get(region.region_id)
        if current is None:
            self._calibration_error.setText(
                tr("source_profile_workspace.draw_a_scale_segment_first_numeric_endpoint_editing")
            )
            return
        summary = self._service.calibration_dependency_summary(current.revision_id)
        if not self._confirm_calibration_revision(current, summary):
            return
        start_x, start_y, end_x, end_y = (
            control.value() for control in self._calibration_endpoints
        )
        try:
            revised = self._service.revise_calibration_segment(
                current.revision_id,
                region,
                PixelPoint(start_x, start_y),
                PixelPoint(end_x, end_y),
            )
        except ValueError as error:
            self._calibration_error.setText(
                tr(
                    "source_profile_workspace.calibration_segment_was_not_saved_value0_correct_the",
                    value0=error,
                )
            )
            return
        self._selected_calibration_by_scale[region.region_id] = revised.calibration_id
        self._reload_regions(region.page_id)
        self._select_region(region.region_id)
        self._show_calibration_change_status(revised)
        self.entities_changed.emit()

    def _cancel_calibration_edit(self) -> None:
        region = self._selected_scale_region()
        if region is None:
            return
        self._calibration_error.clear()
        self._refresh_calibration_editor(region)
        self._health.setText(
            tr(
                "source_profile_workspace.calibration_draft_discarded_persisted_values_were_restored"
            )
        )

    def _duplicate_calibration(self) -> None:
        region = self._selected_scale_region()
        if region is None:
            self._calibration_error.setText(
                tr("source_profile_workspace.select_a_scale_roi_before_duplicating_calibration")
            )
            return
        current = self._latest_calibrations_by_scale.get(region.region_id)
        if current is None:
            self._calibration_error.setText(
                tr("source_profile_workspace.there_is_no_calibration_to_duplicate")
            )
            return
        try:
            duplicate = self._service.duplicate_calibration(current.revision_id)
        except ValueError as error:
            self._calibration_error.setText(
                tr("source_profile_workspace.calibration_was_not_duplicated_value0", value0=error)
            )
            return
        self._selected_calibration_by_scale[region.region_id] = duplicate.calibration_id
        self._reload_regions(region.page_id)
        self._select_region(region.region_id)
        self._health.setText(
            tr(
                "source_profile_workspace.independent_calibration_alternative_created_no_candidates_or_results"
            )
        )
        self.entities_changed.emit()

    def _selected_scale_region(self) -> RasterRegionRevision | None:
        item = self._region_list.currentItem()
        if item is None:
            return None
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        return region if region.role is RasterRegionRole.SCALE else None

    def _calibration_uncertainty(self) -> float | None:
        value = self._length_uncertainty.value()
        return None if value == self._length_uncertainty.minimum() else value

    def _refresh_calibration_editor(self, region: RasterRegionRevision) -> None:
        self._calibration_selector.blockSignals(True)
        self._calibration_selector.clear()
        calibrations = self._calibrations_by_scale.get(region.region_id, ())
        for calibration in calibrations:
            self._calibration_selector.addItem(
                tr(
                    "source_profile_workspace.value0_r_value1_value2_6g_value3_px",
                    value0=str(calibration.calibration_id)[:8],
                    value1=calibration.revision,
                    value2=calibration.units_per_pixel,
                    value3=calibration.unit.value,
                ),
                str(calibration.calibration_id),
            )
        selected = self._latest_calibrations_by_scale.get(region.region_id)
        if selected is not None:
            index = self._calibration_selector.findData(str(selected.calibration_id))
            self._calibration_selector.setCurrentIndex(index)
        self._calibration_selector.setEnabled(region.role is RasterRegionRole.SCALE)
        self._calibration_selector.blockSignals(False)
        if region.role is RasterRegionRole.PROFILE:
            self._calibration_error.clear()
            self._calibration_summary.setText(
                tr("source_profile_workspace.profile_roi_is_currently_shown_in_pixels_pixel")
            )
            return
        self._load_selected_calibration(selected)

    def _calibration_selection_changed(self, _index: int) -> None:
        region = self._selected_scale_region()
        calibration_id = self._calibration_selector.currentData()
        if region is None or calibration_id is None:
            return
        calibration = self._current_calibrations.get(EntityId(str(calibration_id)))
        if calibration is None:
            return
        self._selected_calibration_by_scale[region.region_id] = calibration.calibration_id
        self._latest_calibrations_by_scale[region.region_id] = calibration
        self._load_selected_calibration(calibration)
        self._canvas.select_entity(SelectionKind.CALIBRATION, calibration.calibration_id)

    def _load_selected_calibration(self, calibration: CalibrationRevision | None) -> None:
        self._calibration_error.clear()
        if calibration is None:
            self._calibration_summary.setText(
                tr("source_profile_workspace.no_calibration_is_saved_for_this_roi_enter")
            )
            return
        for control, value in zip(
            self._calibration_endpoints,
            (
                calibration.pixel_start.x,
                calibration.pixel_start.y,
                calibration.pixel_end.x,
                calibration.pixel_end.y,
            ),
            strict=True,
        ):
            control.setValue(value)
        self._real_length.setValue(calibration.real_length)
        self._length_uncertainty.setValue(calibration.real_length_uncertainty or 0.0)
        unit_index = self._length_unit.findData(calibration.unit)
        if unit_index < 0:
            unit_index = self._length_unit.findData(calibration.unit.value)
        if unit_index >= 0:
            self._length_unit.setCurrentIndex(unit_index)
        dependencies = self._service.calibration_dependency_summary(calibration.revision_id)
        pixel_length = calibration.pixel_length
        uncertainty = (
            tr("source_profile_workspace.not_specified")
            if calibration.real_length_uncertainty is None
            else f"{calibration.real_length_uncertainty:g} {calibration.unit.value}"
        )
        self._calibration_summary.setText(
            tr(
                "source_profile_workspace.segment_value0_2f_value1_2f_value2_2f_value3",
                value0=calibration.pixel_start.x,
                value1=calibration.pixel_start.y,
                value2=calibration.pixel_end.x,
                value3=calibration.pixel_end.y,
                value4=pixel_length,
                value5=calibration.real_length,
                value6=calibration.unit.value,
                value7=calibration.units_per_pixel,
                value8=calibration.unit.value,
                value9=uncertainty,
                value10=dependencies.total,
            )
        )

    def _confirm_calibration_revision(
        self,
        calibration: CalibrationRevision,
        summary: CalibrationDependencySummary,
    ) -> bool:
        if not summary.has_dependencies:
            return True
        dependencies = "\n".join(summary.lines())
        answer = QMessageBox.question(
            self,
            tr("source_profile_workspace.revise_calibration"),
            tr(
                "source_profile_workspace.create_a_new_revision_of_calibration_value0_value1",
                value0=calibration.calibration_id,
                value1=dependencies,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer is QMessageBox.StandardButton.Yes

    def _show_calibration_change_status(self, calibration: CalibrationRevision) -> None:
        stale_count = sum(
            freshness.is_stale
            for freshness in self._service.list_page_evidence_freshness(calibration.page_id)
        )
        self._health.setText(
            tr(
                "source_profile_workspace.calibration_revision_value0_saved_value1_historical_evidence_result",
                value0=calibration.revision,
                value1=stale_count,
            )
        )

    def _build_digitisation_parameter_form(self) -> None:
        capability = self._digitisation_capability
        if capability is None:
            self._digitisation_backend.setText(
                tr(
                    "source_profile_workspace.backend_unavailable_no_raster_digitisation_implementation_is_configured"
                )
            )
            self._digitisation_advanced.setVisible(False)
            self._digitisation_reset.setEnabled(False)
            return
        self._digitisation_backend.setText(
            tr(
                "source_profile_workspace.backend_value0_value1",
                value0=capability.backend_id,
                value1=capability.backend_version,
            )
        )
        for spec in capability.parameters:
            if spec.kind is RasterParameterKind.BOOLEAN:
                control: QWidget = QCheckBox()
                control.setChecked(bool(spec.default))
            elif spec.kind is RasterParameterKind.CHOICE:
                choice = QComboBox()
                for value in spec.choices:
                    choice.addItem(value, value)
                choice.setCurrentIndex(choice.findData(str(spec.default)))
                control = choice
            else:
                numeric = QDoubleSpinBox()
                numeric.setDecimals(0 if spec.kind is RasterParameterKind.INTEGER else 6)
                numeric.setRange(
                    -1_000_000_000.0 if spec.minimum is None else spec.minimum,
                    1_000_000_000.0 if spec.maximum is None else spec.maximum,
                )
                numeric.setValue(float(spec.default))
                control = numeric
            control.setObjectName(f"source-profile.digitisation-parameter.{spec.name}")
            control.setToolTip(spec.description)
            self._digitisation_parameter_form.addRow(spec.label, control)
            self._digitisation_parameter_controls[spec.name] = control
            self._digitisation_parameter_specs[spec.name] = spec
        self._digitisation_advanced.setVisible(any(spec.advanced for spec in capability.parameters))
        self._set_advanced_parameters_visible(False)

    def _set_advanced_parameters_visible(self, visible: bool) -> None:
        for name, control in self._digitisation_parameter_controls.items():
            if not self._digitisation_parameter_specs[name].advanced:
                continue
            control.setVisible(visible)
            label = self._digitisation_parameter_form.labelForField(control)
            if label is not None:
                label.setVisible(visible)

    def _reset_digitisation_parameters(self) -> None:
        for name, spec in self._digitisation_parameter_specs.items():
            control = self._digitisation_parameter_controls[name]
            if isinstance(control, QCheckBox):
                control.setChecked(bool(spec.default))
            elif isinstance(control, QComboBox):
                control.setCurrentIndex(control.findData(str(spec.default)))
            elif isinstance(control, QDoubleSpinBox):
                control.setValue(float(spec.default))
        self._digitisation_job_status.setText(
            tr(
                "source_profile_workspace.backend_declared_default_parameters_restored_nothing_was_persisted"
            )
        )

    def _effective_digitisation_parameters(self) -> tuple[Parameter, ...]:
        capability = self._digitisation_capability
        if capability is None:
            raise ValueError("Raster digitisation backend is unavailable")
        values: dict[str, ScalarParameter] = {}
        for name, spec in self._digitisation_parameter_specs.items():
            control = self._digitisation_parameter_controls[name]
            if isinstance(control, QCheckBox):
                values[name] = control.isChecked()
            elif isinstance(control, QComboBox):
                values[name] = str(control.currentData())
            elif isinstance(control, QDoubleSpinBox):
                value = control.value()
                values[name] = int(value) if spec.kind is RasterParameterKind.INTEGER else value
        return capability.effective_parameters(values)

    def _refresh_digitisation_context(self, region: RasterRegionRevision) -> None:
        self._digitisation_mode.blockSignals(True)
        self._digitisation_mode.clear()
        self._digitisation_mode.addItem(tr("source_profile_workspace.choose_calibration"), "none")
        if region.role is RasterRegionRole.PROFILE:
            for calibration in self._current_calibrations.values():
                self._digitisation_mode.addItem(
                    tr(
                        "source_profile_workspace.value0_value1_6g_value2_px",
                        value0=str(calibration.calibration_id)[:8],
                        value1=calibration.units_per_pixel,
                        value2=calibration.unit.value,
                    ),
                    f"calibration:{calibration.calibration_id}",
                )
            self._digitisation_mode.addItem(
                tr("source_profile_workspace.pixel_only_research_mode_uncalibrated"), "pixel-only"
            )
            saved_mode = self._digitisation_mode_by_region.get(region.region_id, "none")
            index = self._digitisation_mode.findData(saved_mode)
            self._digitisation_mode.setCurrentIndex(max(index, 0))
        self._digitisation_mode.setEnabled(region.role is RasterRegionRole.PROFILE)
        self._digitisation_mode.blockSignals(False)
        self._show_digitisation_link_summary(region)
        self._update_digitisation_readiness()

    def _digitisation_mode_changed(self, _index: int) -> None:
        region = self._selected_profile_region()
        if region is not None:
            saved = self._digitisation_mode_by_region.get(region.region_id, "none")
            selected = str(self._digitisation_mode.currentData())
            if saved != selected:
                self._digitisation_link_summary.setText(
                    tr("source_profile_workspace.selection_changed_but_is_not_linked_yet_apply")
                )
        self._update_digitisation_readiness()

    def _apply_digitisation_mode(self) -> None:
        region = self._selected_profile_region()
        if region is None:
            return
        mode = str(self._digitisation_mode.currentData())
        if mode == "pixel-only":
            self._calibration_links.pop(region.region_id, None)
            self._digitisation_mode_by_region[region.region_id] = mode
            self._show_digitisation_link_summary(region)
            self._update_digitisation_readiness()
            return
        if not mode.startswith("calibration:"):
            self._digitisation_link_summary.setText(
                tr("source_profile_workspace.choose_a_same_page_calibration_or_explicit_pixel")
            )
            return
        calibration = self._current_calibrations.get(EntityId(mode.removeprefix("calibration:")))
        if calibration is None:
            self._digitisation_link_summary.setText(
                tr("source_profile_workspace.the_selected_calibration_is_unavailable")
            )
            return
        try:
            link = self._service.prepare_calibration_selection(
                region.revision_id,
                calibration.revision_id,
            )
        except ValueError as error:
            self._digitisation_link_summary.setText(
                tr("source_profile_workspace.calibration_was_not_linked_value0", value0=error)
            )
            return
        self._calibration_links[region.region_id] = link
        self._digitisation_mode_by_region[region.region_id] = mode
        self._canvas.select_entity(SelectionKind.CALIBRATION, calibration.calibration_id)
        self._show_digitisation_link_summary(region)
        self._update_digitisation_readiness()

    def _unlink_digitisation_calibration(self) -> None:
        region = self._selected_profile_region()
        if region is None:
            return
        self._calibration_links.pop(region.region_id, None)
        self._digitisation_mode_by_region[region.region_id] = "none"
        self._digitisation_mode.blockSignals(True)
        self._digitisation_mode.setCurrentIndex(max(self._digitisation_mode.findData("none"), 0))
        self._digitisation_mode.blockSignals(False)
        self._show_digitisation_link_summary(region)
        self._update_digitisation_readiness()

    def _show_digitisation_link_summary(self, region: RasterRegionRevision) -> None:
        mode = self._digitisation_mode_by_region.get(region.region_id, "none")
        if mode == "pixel-only":
            self._digitisation_link_summary.setText(
                tr(
                    "source_profile_workspace.explicit_pixel_only_research_mode_accepted_geometry_remains"
                )
            )
            return
        link = self._calibration_links.get(region.region_id)
        if link is None:
            self._digitisation_link_summary.setText(
                tr("source_profile_workspace.no_calibration_is_linked_to_this_profile_roi")
            )
            return
        calibration = self._current_calibrations.get(link.calibration_id)
        if calibration is None or calibration.revision_id != link.calibration_revision_id:
            self._digitisation_link_summary.setText(
                tr(
                    "source_profile_workspace.linked_calibration_revision_is_historical_explicitly_choose_the"
                )
            )
            return
        reused_by = sum(
            candidate.calibration_id == link.calibration_id
            for candidate in self._calibration_links.values()
        )
        dependencies = self._service.calibration_dependency_summary(calibration.revision_id)
        self._digitisation_link_summary.setText(
            tr(
                "source_profile_workspace.linked_value0_r_value1_from_scale_roi_value2",
                value0=calibration.calibration_id,
                value1=calibration.revision,
                value2=calibration.scale_region_id,
                value3=reused_by,
                value4=dependencies.total,
            )
        )

    def _selected_profile_region(self) -> RasterRegionRevision | None:
        item = self._region_list.currentItem()
        if item is None:
            return None
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        return region if region.role is RasterRegionRole.PROFILE else None

    def _selected_digitisation_calibration(self) -> CalibrationRevision | None:
        region = self._selected_profile_region()
        if region is None:
            return None
        link = self._calibration_links.get(region.region_id)
        if link is None:
            return None
        calibration = self._current_calibrations.get(link.calibration_id)
        if calibration is None or calibration.revision_id != link.calibration_revision_id:
            return None
        return calibration

    def _update_digitisation_readiness(self) -> None:
        region = self._selected_profile_region()
        axis = None if region is None else self._latest_axes_by_region.get(region.region_id)
        calibration = self._selected_digitisation_calibration()
        pixel_only = (
            region is not None
            and self._digitisation_mode_by_region.get(region.region_id) == "pixel-only"
        )
        readiness = assess_raster_digitisation_readiness(
            source_availability=None if self._source is None else self._source.availability,
            profile_region_revision_id=None if region is None else region.revision_id,
            axis_revision_id=None if axis is None else axis.revision_id,
            calibration_revision_id=(None if calibration is None else calibration.revision_id),
            pixel_only=pixel_only,
            capability=self._digitisation_capability,
        )
        self._digitisation_readiness.setText(readiness.message)
        busy = any(
            job.state
            in {
                DigitisationJobState.QUEUED,
                DigitisationJobState.RUNNING,
                DigitisationJobState.CANCELLING,
            }
            for job in self._digitisation_jobs
        )
        self._digitisation_run.setEnabled(readiness.ready and not busy)
        self._digitisation_cancel.setEnabled(
            any(
                job.state in {DigitisationJobState.QUEUED, DigitisationJobState.RUNNING}
                for job in self._digitisation_jobs
            )
        )
        self._digitisation_retry.setEnabled(
            any(job.state is DigitisationJobState.FAILED for job in self._digitisation_jobs)
            and not busy
        )
        self._digitisation_batch.setEnabled(
            self._digitisation_capability is not None
            and self._source is not None
            and self._source.availability is SourceAvailability.AVAILABLE
            and len(self._selected_profile_regions()) >= 2
            and not busy
        )

    def _run_digitisation(self) -> None:
        region = self._selected_profile_region()
        if region is None:
            self._update_digitisation_readiness()
            return
        try:
            snapshot = self._digitisation_snapshot(region)
        except ValueError as error:
            self._digitisation_job_status.setText(
                tr("source_profile_workspace.invalid_request_value0", value0=error)
            )
            return
        self._digitisation_candidates.clear()
        self._launch_digitisation(snapshot)

    def _run_batch_digitisation(self) -> None:
        regions = self._selected_profile_regions()
        if len(regions) < 2:
            self._digitisation_job_status.setText(
                tr("source_profile_workspace.batch_requires_at_least_two_selected_profile_rois")
            )
            return
        modes = {
            self._digitisation_mode_by_region.get(region.region_id, "none") for region in regions
        }
        if len({region.page_id for region in regions}) != 1 or len(modes) != 1:
            self._digitisation_job_status.setText(
                tr("source_profile_workspace.batch_rejected_selected_profile_rois_must_share_one")
            )
            return
        try:
            snapshots = tuple(self._digitisation_snapshot(region) for region in regions)
        except ValueError as error:
            self._digitisation_job_status.setText(
                tr("source_profile_workspace.batch_rejected_value0", value0=error)
            )
            return
        self._digitisation_batch_sequence += 1
        batch_id = f"digitisation-batch-{self._digitisation_batch_sequence}"
        self._digitisation_candidates.clear()
        for snapshot in snapshots:
            self._launch_digitisation(snapshot, batch_id=batch_id)
        self._update_batch_status(batch_id)

    def _selected_profile_regions(self) -> tuple[RasterRegionRevision, ...]:
        return tuple(
            region
            for item in self._region_list.selectedItems()
            if (region := self._current_regions.get(item.data(Qt.ItemDataRole.UserRole)))
            is not None
            and region.role is RasterRegionRole.PROFILE
        )

    def _digitisation_snapshot(
        self, region: RasterRegionRevision
    ) -> RasterDigitisationLaunchSnapshot:
        capability = self._digitisation_capability
        if capability is None:
            raise ValueError("Raster digitisation backend is unavailable")
        axis = self._latest_axes_by_region.get(region.region_id)
        if axis is None:
            raise ValueError(f"Profile ROI {region.region_id} has no axis")
        mode = self._digitisation_mode_by_region.get(region.region_id, "none")
        calibration = None
        if mode.startswith("calibration:"):
            link = self._calibration_links.get(region.region_id)
            if link is not None:
                candidate = self._current_calibrations.get(link.calibration_id)
                if candidate is not None and candidate.revision_id == link.calibration_revision_id:
                    calibration = candidate
        pixel_only = mode == "pixel-only"
        if calibration is None and not pixel_only:
            raise ValueError(
                f"Profile ROI {region.region_id} needs an explicit current calibration or "
                "pixel-only mode"
            )
        rendered_page = self._rendered_pages.get(region.page_id)
        if rendered_page is None:
            raise ValueError("Profile page pixels are not loaded")
        parameters = self._effective_digitisation_parameters()
        request = self._service.freeze_raster_request(
            profile_region_revision_id=region.revision_id,
            axis_revision_id=axis.revision_id,
            calibration_revision_id=(None if calibration is None else calibration.revision_id),
            pixel_only=pixel_only,
            rendered_page=rendered_page,
            parameters=parameters,
        )
        return RasterDigitisationLaunchSnapshot(
            region.page_id,
            region.region_id,
            region.revision_id,
            axis.axis_id,
            axis.revision_id,
            axis.section_side,
            None if calibration is None else calibration.calibration_id,
            None if calibration is None else calibration.revision_id,
            pixel_only,
            capability.backend_id,
            capability.backend_version,
            parameters,
            request,
            source_id=None if self._source is None else self._source.id,
        )

    def _launch_digitisation(
        self,
        snapshot: RasterDigitisationLaunchSnapshot,
        *,
        batch_id: str | None = None,
        previous_job_id: str | None = None,
    ) -> None:
        port = self._digitisation_port
        if port is None or not self._accept_job_results:
            self._digitisation_job_status.setText(
                tr("source_profile_workspace.project_session_is_not_available_for_launch")
            )
            return
        self._digitisation_sequence += 1
        job_id = f"digitisation-{self._digitisation_sequence}"
        token = self._project_session_token
        job = DigitisationJobPresentation(
            job_id,
            snapshot,
            DigitisationJobState.QUEUED,
            "Queued with frozen inputs.",
            None if token is None else token.project_id,
            None if token is None else token.generation,
            batch_id,
            previous_job_id,
        )
        self._digitisation_jobs.append(job)
        self._active_digitisation_job = len(self._digitisation_jobs) - 1
        self._set_digitisation_job(
            replace(
                job,
                state=DigitisationJobState.RUNNING,
                message=tr("source_profile_workspace.backend_is_running"),
            )
        )
        self._submit_progress_operation(
            job_id,
            ActiveOperation(
                job_id,
                RASTER_DIGITISATION_KIND,
                str(snapshot.profile_region_id),
                OperationState.RUNNING,
            ),
            None if token is None else str(token.project_id),
            str(snapshot.profile_region_id),
            lambda control: port.prepare(
                snapshot,
                control.report,
                control.cancellation_requested,
            ),
            lambda progress: self._progress_digitisation(job_id, progress),
            lambda result: self._finish_digitisation(job_id, result),
            lambda error: self._fail_digitisation(job_id, error, "backend"),
        )
        self._update_digitisation_readiness()

    def _progress_digitisation(
        self,
        job_id: str,
        progress: BackgroundTaskProgress,
    ) -> None:
        job = self._digitisation_job(job_id)
        if job is None or job.state is not DigitisationJobState.RUNNING:
            return
        count = (
            ""
            if progress.current is None or progress.total is None
            else tr(
                "source_profile_workspace.progress_count_value0_value1",
                value0=progress.current,
                value1=progress.total,
            )
        )
        self._set_digitisation_job(
            replace(
                job,
                message=tr(
                    "source_profile_workspace.value0_value1_value2_2",
                    value0=progress.stage,
                    value1=count,
                    value2=progress.message_key,
                ),
            )
        )

    def _retry_failed_digitisation(self) -> None:
        job = self._current_digitisation_job()
        if job is None or job.state is not DigitisationJobState.FAILED:
            job = next(
                (
                    candidate
                    for candidate in reversed(self._digitisation_jobs)
                    if candidate.state is DigitisationJobState.FAILED
                ),
                None,
            )
        if job is None:
            return
        self._launch_digitisation(job.snapshot, previous_job_id=job.job_id)

    def _cancel_digitisation(self) -> None:
        job = self._current_digitisation_job()
        if job is None or job.state not in {
            DigitisationJobState.QUEUED,
            DigitisationJobState.RUNNING,
        }:
            job = next(
                (
                    candidate
                    for candidate in reversed(self._digitisation_jobs)
                    if candidate.state
                    in {DigitisationJobState.QUEUED, DigitisationJobState.RUNNING}
                ),
                None,
            )
        if job is None:
            return
        self._cancel_operation(job.job_id)
        self._set_digitisation_job(
            replace(
                job,
                snapshot=replace(job.snapshot, request=None),
                state=DigitisationJobState.CANCELLED,
                message=tr(
                    "source_profile_workspace.cancellation_requested_any_late_result_is_ignored_and"
                ),
            )
        )
        self._update_digitisation_readiness()

    def _finish_digitisation(self, job_id: str, result: object) -> None:
        job = self._digitisation_job(job_id)
        if job is None:
            return
        if not self._job_session_is_current(job):
            return
        if job.state in {DigitisationJobState.CANCELLING, DigitisationJobState.CANCELLED}:
            self._update_digitisation_readiness()
            return
        if not isinstance(result, PreparedRasterDigitisation):
            self._fail_digitisation(job_id, TypeError("Unexpected backend result"), "backend")
            return
        if result.snapshot != job.snapshot:
            self._fail_digitisation(
                job_id,
                ValueError("Prepared result does not match the frozen request"),
                "backend",
            )
            return
        try:
            if self._digitisation_port is None:
                raise RuntimeError("Digitisation port is no longer available")
            self._digitisation_port.persist(result)
        except Exception as error:
            self._fail_digitisation(job_id, error, "persistence")
            return
        diagnostics = " ".join(result.diagnostics)
        if not result.candidates:
            state = DigitisationJobState.NO_CANDIDATES
            message = tr(
                "source_profile_workspace.completed_with_no_candidates_adjust_parameters_or_run"
            )
        elif result.ambiguous:
            state = DigitisationJobState.COMPLETED
            message = tr(
                "source_profile_workspace.completed_with_value0_ambiguous_candidates_review_alternatives_before",
                value0=len(result.candidates),
            )
        else:
            state = DigitisationJobState.COMPLETED
            message = tr(
                "source_profile_workspace.completed_with_value0_candidate_s_none_was_accepted",
                value0=len(result.candidates),
            )
        if diagnostics:
            message = tr(
                "source_profile_workspace.value0_diagnostics_value1",
                value0=message,
                value1=diagnostics,
            )
        completed = replace(
            job,
            snapshot=replace(job.snapshot, request=None),
            state=state,
            message=message,
            candidates=result.candidates,
            effective_parameters=result.run.provenance.parameters,
        )
        self._set_digitisation_job(completed)
        self._refresh_digitisation_candidates(completed)
        if completed.batch_id is not None:
            self._update_batch_status(completed.batch_id)
        self.entities_changed.emit()
        self._update_digitisation_readiness()

    def _refresh_digitisation_candidates(self, focus: DigitisationJobPresentation) -> None:
        self._digitisation_candidates.clear()
        jobs = (
            tuple(job for job in self._digitisation_jobs if job.batch_id == focus.batch_id)
            if focus.batch_id is not None
            else (focus,)
        )
        grouped = len(jobs) > 1
        for job in jobs:
            if grouped:
                header = QListWidgetItem(
                    tr(
                        "source_profile_workspace.roi_value0_value1_value2",
                        value0=job.snapshot.profile_region_id,
                        value1=job.job_id,
                        value2=_catalog_value(_JOB_STATE_KEYS, job.state.value),
                    )
                )
                header.setFlags(header.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                header.setData(Qt.ItemDataRole.UserRole, None)
                self._digitisation_candidates.addItem(header)
            for candidate in job.candidates:
                self._add_digitisation_candidate(job, candidate)
        selectable = next(
            (
                row
                for row in range(self._digitisation_candidates.count())
                if self._digitisation_candidates.item(row).data(Qt.ItemDataRole.UserRole)
                is not None
            ),
            None,
        )
        if selectable is not None:
            self._digitisation_candidates.setCurrentRow(selectable)

    def _add_digitisation_candidate(
        self,
        job: DigitisationJobPresentation,
        candidate: RasterProfileCandidate,
    ) -> None:
        not_provided = tr("source_profile_workspace.not_provided")
        score = not_provided if candidate.raw_score is None else f"{candidate.raw_score.value:g}"
        confidence = candidate.provenance.uncertainty
        confidence_text = (
            not_provided
            if confidence is None or confidence.confidence is None
            else f"{confidence.confidence:.3f}"
        )
        topology = (
            tr("source_profile_workspace.topology_closed")
            if candidate.profile.geometry.closed
            else tr("source_profile_workspace.topology_open")
        )
        parameters = (
            ", ".join(
                f"{parameter.name}={parameter.value}" for parameter in job.effective_parameters
            )
            or tr("source_profile_workspace.none")
        )
        item = QListWidgetItem(
            tr(
                "source_profile_workspace.candidate_value0_score_value1_confidence_value2_value3",
                value0=candidate.rank,
                value1=score,
                value2=confidence_text,
                value3=topology,
            )
        )
        item.setData(Qt.ItemDataRole.UserRole, str(candidate.id))
        item.setToolTip(
            tr(
                "source_profile_workspace.candidate_value0_backend_value1_value2_run_value3_evidence",
                value0=candidate.id,
                value1=job.snapshot.backend_id,
                value2=job.snapshot.backend_version,
                value3=candidate.run_id,
                value4=candidate.evidence_id,
                value5=job.snapshot.source_id or not_provided,
                value6=job.snapshot.page_id,
                value7=job.snapshot.profile_region_id,
                value8=job.snapshot.axis_revision_id,
                value9=_catalog_value(_SECTION_SIDE_KEYS, job.snapshot.section_side.value),
                value10=job.snapshot.calibration_revision_id
                or tr("source_profile_workspace.pixel_only"),
                value11=len(candidate.profile.geometry.points),
                value12=topology,
                value13=candidate.profile.unit.value,
                value14=candidate.profile.coordinate_frame_id,
                value15=parameters,
                value16=candidate.provenance.created_at.isoformat(),
            )
        )
        self._digitisation_candidates.addItem(item)

    def _fail_digitisation(self, job_id: str, error: Exception, stage: str) -> None:
        job = self._digitisation_job(job_id)
        if job is None:
            return
        if not self._job_session_is_current(job):
            return
        if stage == "persistence":
            message = tr(
                "source_profile_workspace.persistence_failed_transient_geometry_is_not_shown_as",
                value0=type(error).__name__,
                value1=error,
            )
        elif isinstance(error, (FileNotFoundError, PermissionError)):
            message = tr(
                "source_profile_workspace.source_is_unavailable_check_or_relink_it_details",
                value0=error,
            )
        elif isinstance(error, RasterDigitisationDecodeError):
            message = tr(
                "source_profile_workspace.raster_decode_failed_value0_check_the_source_rendering",
                value0=error,
            )
        elif isinstance(error, RasterDigitisationUnavailableError):
            message = tr(
                "source_profile_workspace.raster_backend_is_unavailable_value0_check_optional_dependencies",
                value0=error,
            )
        elif isinstance(error, ValueError):
            message = tr(
                "source_profile_workspace.invalid_digitisation_request_result_value0", value0=error
            )
        else:
            message = tr(
                "source_profile_workspace.backend_failed_value0_value1_adjust_and_run_again",
                value0=type(error).__name__,
                value1=error,
            )
        failed = replace(
            job,
            state=DigitisationJobState.FAILED,
            message=message,
            error_type=type(error).__name__,
        )
        self._set_digitisation_job(failed)
        self._refresh_digitisation_candidates(failed)
        if failed.batch_id is not None:
            self._update_batch_status(failed.batch_id)
        self._update_digitisation_readiness()

    def _digitisation_candidate_selected(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None:
            return
        value = current.data(Qt.ItemDataRole.UserRole)
        if value is None:
            return
        candidate_id = EntityId(str(value))
        self._active_evidence_selection = (SelectionKind.CANDIDATE, candidate_id)
        if self._selection_store is not None:
            self._selection_store.reveal(
                SelectionKind.CANDIDATE,
                candidate_id,
                origin="source-profile.digitisation-results",
            )

    def _review_selected_candidate(self) -> None:
        current = self._digitisation_candidates.currentItem()
        if current is None:
            return
        value = current.data(Qt.ItemDataRole.UserRole)
        if value is not None:
            self.navigation_requested.emit(SelectionKind.CANDIDATE, EntityId(str(value)))

    def _digitisation_job(self, job_id: str) -> DigitisationJobPresentation | None:
        return next((item for item in self._digitisation_jobs if item.job_id == job_id), None)

    def _current_digitisation_job(self) -> DigitisationJobPresentation | None:
        if self._active_digitisation_job is None:
            return None
        return self._digitisation_jobs[self._active_digitisation_job]

    def _set_digitisation_job(self, job: DigitisationJobPresentation) -> None:
        index = next(
            index for index, item in enumerate(self._digitisation_jobs) if item.job_id == job.job_id
        )
        self._digitisation_jobs[index] = job
        self._active_digitisation_job = index
        self._digitisation_job_status.setText(
            tr(
                "source_profile_workspace.value0_owner_roi_value1_value2_value3",
                value0=job.job_id,
                value1=job.snapshot.profile_region_id,
                value2=_catalog_value(_JOB_STATE_KEYS, job.state.value),
                value3=job.message,
            )
        )
        self._digitisation_job_status.setToolTip(self._digitisation_job_details(job))

    @staticmethod
    def _digitisation_job_details(job: DigitisationJobPresentation) -> str:
        parameters = job.effective_parameters or job.snapshot.parameters
        parameter_text = (
            ", ".join(f"{parameter.name}={parameter.value}" for parameter in parameters)
            or tr("source_profile_workspace.none")
        )
        none = tr("source_profile_workspace.none")
        return tr(
            "source_profile_workspace.digitisation_job_details",
            value0=job.job_id,
            value1=_catalog_value(_JOB_STATE_KEYS, job.state.value),
            value2=job.snapshot.backend_id,
            value3=job.snapshot.backend_version,
            value4=job.snapshot.source_id or tr("source_profile_workspace.not_provided"),
            value5=job.snapshot.page_id,
            value6=job.snapshot.profile_region_revision_id,
            value7=job.snapshot.axis_revision_id,
            value8=_catalog_value(_SECTION_SIDE_KEYS, job.snapshot.section_side.value),
            value9=job.snapshot.calibration_revision_id
            or tr("source_profile_workspace.pixel_only"),
            value10=parameter_text,
            value11=job.previous_job_id or none,
            value12=job.error_type or none,
            value13=len(job.candidates),
            value14=job.message,
        )

    def _job_session_is_current(self, job: DigitisationJobPresentation) -> bool:
        if not self._accept_job_results:
            return False
        token = self._project_session_token
        if token is None:
            return job.owner_project_id is None and job.owner_session_generation is None
        return (
            job.owner_project_id == token.project_id
            and job.owner_session_generation == token.generation
        )

    def _update_batch_status(self, batch_id: str) -> None:
        jobs = tuple(job for job in self._digitisation_jobs if job.batch_id == batch_id)
        terminal = {
            DigitisationJobState.CANCELLED,
            DigitisationJobState.COMPLETED,
            DigitisationJobState.NO_CANDIDATES,
            DigitisationJobState.FAILED,
        }
        completed = sum(job.state in terminal for job in jobs)
        successful = sum(
            job.state in {DigitisationJobState.COMPLETED, DigitisationJobState.NO_CANDIDATES}
            for job in jobs
        )
        failed = sum(job.state is DigitisationJobState.FAILED for job in jobs)
        cancelled = sum(job.state is DigitisationJobState.CANCELLED for job in jobs)
        candidates = sum(len(job.candidates) for job in jobs)
        self._digitisation_job_status.setText(
            tr(
                "source_profile_workspace.value0_value1_value2_finished_value3_successful_value4_failed",
                value0=batch_id,
                value1=completed,
                value2=len(jobs),
                value3=successful,
                value4=failed,
                value5=cancelled,
                value6=candidates,
            )
        )
        self._digitisation_job_status.setToolTip(
            "\n\n".join(self._digitisation_job_details(job) for job in jobs)
        )

    def _apply_bounds(self) -> None:
        item = self._region_list.currentItem()
        if item is None:
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        left, top, right, bottom = (control.value() for control in self._bounds)
        try:
            revised = self._service.revise_region(
                region.revision_id, PixelPoint(left, top), PixelPoint(right, bottom)
            )
        except ValueError as error:
            self._health.setText(
                tr("source_profile_workspace.roi_bounds_were_not_saved_value0", value0=error)
            )
            return
        self._reload_regions(region.page_id)
        self._select_region(revised.region_id)
        self.entities_changed.emit()

    def _rename_selected(self) -> None:
        item = self._region_list.currentItem()
        if item is None:
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        try:
            revised = self._service.rename_region(region.revision_id, self._label.text())
        except ValueError as error:
            self._health.setText(
                tr("source_profile_workspace.roi_was_not_renamed_value0", value0=error)
            )
            return
        self._reload_regions(region.page_id)
        self._select_region(revised.region_id)
        self.entities_changed.emit()

    def _duplicate_selected(self) -> None:
        item = self._region_list.currentItem()
        if item is None:
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        try:
            duplicate = self._service.duplicate_region(region.revision_id)
        except ValueError as error:
            self._health.setText(
                tr("source_profile_workspace.roi_was_not_duplicated_value0", value0=error)
            )
            return
        self._reload_regions(region.page_id)
        self._select_region(duplicate.region_id)
        self.entities_changed.emit()

    def _nudge_selected(self, delta_x: float, delta_y: float) -> None:
        item = self._region_list.currentItem()
        if item is None:
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        try:
            revised = self._service.nudge_region(region.revision_id, delta_x, delta_y)
        except ValueError as error:
            self._health.setText(
                tr("source_profile_workspace.roi_was_not_moved_value0", value0=error)
            )
            return
        self._reload_regions(region.page_id)
        self._select_region(revised.region_id)
        self.entities_changed.emit()

    def _retire_selected(self) -> None:
        item = self._region_list.currentItem()
        if item is None:
            return
        region = self._current_regions[item.data(Qt.ItemDataRole.UserRole)]
        summary = self._service.region_dependency_summary(region.revision_id)
        if not self._confirm_region_retirement(region, summary):
            return
        try:
            self._service.retire_region(region.revision_id, confirm_dependencies=True)
        except RegionHasDependenciesError as error:
            self._health.setText(
                "ROI was not deleted because its dependency set changed; review and try again. "
                + ", ".join(error.summary.lines())
            )
            return
        if self._selection_store is not None:
            current = self._selection_store.current
            if current is not None and current.primary_id == region.region_id:
                self._selection_store.clear()
        self._active_evidence_selection = None
        self._reload_regions(region.page_id)
        self.entities_changed.emit()

    def _confirm_region_retirement(
        self,
        region: RasterRegionRevision,
        summary: RegionDependencySummary,
    ) -> bool:
        dependencies = "\n".join(summary.lines()) or "No dependent evidence or results."
        answer = QMessageBox.question(
            self,
            tr("source_profile_workspace.delete_roi"),
            tr(
                "source_profile_workspace.retire_value0_value1_dependent_records_are_retained_as",
                value0=region.label or region.region_id,
                value1=dependencies,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer is QMessageBox.StandardButton.Yes

    def _select_relative_profile_region(self, step: int) -> None:
        if self._source is None or step not in {-1, 1}:
            return
        ordered = tuple(
            (page.id, region)
            for page in self._pages
            for region in self._service.list_active_regions(page.id)
            if region.role is RasterRegionRole.PROFILE
        )
        if not ordered:
            self._health.setText(
                tr("source_profile_workspace.this_source_has_no_profile_roi_to_navigate")
            )
            return
        current_item = self._region_list.currentItem()
        current_id = None if current_item is None else current_item.data(Qt.ItemDataRole.UserRole)
        current_index = next(
            (
                index
                for index, (_page_id, region) in enumerate(ordered)
                if region.region_id == current_id
            ),
            -1 if step > 0 else 0,
        )
        page_id, region = ordered[(current_index + step) % len(ordered)]
        page_index = next(index for index, page in enumerate(self._pages) if page.id == page_id)
        if self._page_selector.currentIndex() != page_index:
            self._page_selector.setCurrentIndex(page_index)
        self._select_region(region.region_id)

    def _reload_current_page(self) -> None:
        index = self._page_selector.currentIndex()
        if 0 <= index < len(self._pages):
            self._activate_page(index)

    def _locate_page_for_selection(
        self, kind: SelectionKind, entity_id: EntityId
    ) -> tuple[EntityId, EntityId] | None:
        for source in self._service.list_sources():
            for page in self._service.list_pages(source.id):
                if kind is SelectionKind.REGION and any(
                    region.region_id == entity_id
                    for region in self._service.list_active_regions(page.id)
                ):
                    return source.id, page.id
                if kind is SelectionKind.AXIS and any(
                    axis.axis_id == entity_id for axis in self._service.list_current_axes(page.id)
                ):
                    return source.id, page.id
                if kind is SelectionKind.CALIBRATION and any(
                    calibration.calibration_id == entity_id
                    for calibration in self._service.list_current_calibrations(page.id)
                ):
                    return source.id, page.id
        return None

    def _apply_pending_selection(self, page_id: EntityId) -> None:
        selection = self._pending_selection
        if selection is None:
            return
        target_region_id = selection.primary_id
        if selection.kind is SelectionKind.AXIS:
            axis = next(
                (
                    item
                    for item in self._latest_axes_by_region.values()
                    if item.axis_id == selection.primary_id and item.page_id == page_id
                ),
                None,
            )
            if axis is None:
                return
            target_region_id = axis.profile_region_id
        if selection.kind is SelectionKind.CALIBRATION:
            calibration = self._current_calibrations.get(selection.primary_id)
            if calibration is not None and calibration.page_id != page_id:
                calibration = None
            if calibration is None:
                return
            target_region_id = calibration.scale_region_id
            self._selected_calibration_by_scale[target_region_id] = calibration.calibration_id
            self._latest_calibrations_by_scale[target_region_id] = calibration
        if self._select_region(target_region_id, select_canvas=False):
            self._canvas.select_entity(selection.kind, selection.primary_id)
            self._pending_selection = None

    def _select_region(self, region_id: EntityId, *, select_canvas: bool = True) -> bool:
        for row in range(self._region_list.count()):
            item = self._region_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == region_id:
                self._selection_syncing = not select_canvas
                try:
                    self._region_list.setCurrentItem(item)
                finally:
                    self._selection_syncing = False
                if select_canvas:
                    self._canvas.select_entity(SelectionKind.REGION, region_id)
                return True
        return False

    def _canvas_entity_selected(self, kind: SelectionKind, entity_id: EntityId) -> None:
        region_id: EntityId | None = None
        if kind is SelectionKind.REGION:
            region_id = entity_id
        elif kind is SelectionKind.AXIS:
            axis = next(
                (
                    item
                    for item in self._latest_axes_by_region.values()
                    if item.axis_id == entity_id
                ),
                None,
            )
            region_id = None if axis is None else axis.profile_region_id
        elif kind is SelectionKind.CALIBRATION:
            calibration = self._current_calibrations.get(entity_id)
            region_id = None if calibration is None else calibration.scale_region_id
            if calibration is not None:
                scale_region_id = calibration.scale_region_id
                self._selected_calibration_by_scale[scale_region_id] = calibration.calibration_id
                self._latest_calibrations_by_scale[scale_region_id] = calibration
        if region_id is not None:
            self._select_region(region_id, select_canvas=False)
        self._active_evidence_selection = (kind, entity_id)
        if self._selection_store is not None:
            self._selection_store.reveal(kind, entity_id, origin="source-profile.canvas")
        if kind is SelectionKind.CANDIDATE:
            self.navigation_requested.emit(kind, entity_id)

    def _canvas_selection_cleared(self) -> None:
        self._active_evidence_selection = None
        if self._selection_store is None:
            return
        current = self._selection_store.current
        if current is not None and current.kind in {
            SelectionKind.REGION,
            SelectionKind.AXIS,
            SelectionKind.CALIBRATION,
        }:
            self._selection_store.clear()
