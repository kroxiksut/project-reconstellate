"""Workspace descriptors, registry and lazy Qt host."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from PySide6.QtWidgets import QLabel, QStackedWidget, QVBoxLayout, QWidget
from reconstellate_core.identifiers import EntityId
from reconstellate_core.sources import ExternalSource
from reconstellate_services.operation_lifecycle import ActiveOperation

from reconstellate_desktop.localization import resolve_translation_key, tr
from reconstellate_desktop.shell.project_session import (
    ProjectCapabilities,
    ProjectServiceBundle,
    ProjectSessionToken,
    ProjectSummary,
)
from reconstellate_desktop.shell.selection import SelectionContext, SelectionKind, SelectionStore

if TYPE_CHECKING:
    from reconstellate_desktop.shell.panels import OperationPresentation


@dataclass(frozen=True, slots=True)
class WorkspaceContext:
    project: ProjectSummary
    token: ProjectSessionToken
    services: ProjectServiceBundle
    selection: SelectionStore


class WorkspaceCloseReason(StrEnum):
    SWITCH_WORKSPACE = "switch_workspace"
    CLOSE_PROJECT = "close_project"
    SWITCH_PROJECT = "switch_project"
    CLOSE_APPLICATION = "close_application"


class WorkspaceCloseDecision(StrEnum):
    SAVE = "save"
    DISCARD = "discard"
    CANCEL = "cancel"


@dataclass(frozen=True, slots=True)
class WorkspaceCloseRequest:
    workspace_id: str
    reason: WorkspaceCloseReason
    can_save: bool
    message: str


WorkspaceCloseDecider = Callable[[WorkspaceCloseRequest], WorkspaceCloseDecision]


class WorkspaceController(Protocol):
    @property
    def root_widget(self) -> QWidget: ...

    def activate(self, selection: SelectionContext | None) -> None: ...

    def suspend(self) -> None: ...

    def active_operations(self) -> tuple[ActiveOperation, ...]: ...

    def can_close(self) -> bool: ...

    def close_request(
        self,
        workspace_id: str,
        reason: WorkspaceCloseReason,
    ) -> WorkspaceCloseRequest | None: ...

    def resolve_close(self, decision: WorkspaceCloseDecision) -> bool: ...

    def dispose(self) -> None: ...

    @property
    def command_ids(self) -> frozenset[str]: ...

    def invoke_command(self, command_id: str) -> None: ...


@runtime_checkable
class SourceWorkspaceViewPort(Protocol):
    @property
    def source(self) -> ExternalSource | None: ...

    def register_path(
        self,
        path: Path,
        selected_indexes: tuple[int, ...] | None = None,
    ) -> ExternalSource | None: ...

    def register_path_async(
        self,
        path: Path,
        completed: Callable[[ExternalSource | None], None],
        failed: Callable[[Exception], None],
    ) -> None: ...

    def open_source(self, source_id: EntityId) -> None: ...

    def check_source(self, source_id: EntityId) -> ExternalSource: ...

    def relink_source(self, source_id: EntityId, candidate_path: Path) -> ExternalSource: ...

    def cancel_source_inspection(self) -> None: ...

    def teardown_project(self) -> None: ...

    def refresh_entities(self) -> None: ...

    def apply_selection(self, selection: SelectionContext) -> None: ...

    def connect_entities_changed(self, callback: Callable[[], None]) -> None: ...


@runtime_checkable
class ProfileLibraryViewPort(Protocol):
    @property
    def filter_text(self) -> str: ...

    def set_filter_text(self, value: str) -> None: ...

    def refresh(self, *_args: object) -> None: ...

    def clear_filters(self) -> None: ...

    def connect_evidence_requested(
        self,
        callback: Callable[[EntityId, EntityId], None],
    ) -> None: ...


@runtime_checkable
class OperationReportingViewPort(Protocol):
    def active_operations(self) -> tuple[ActiveOperation, ...]: ...


@runtime_checkable
class OperationQueueViewPort(Protocol):
    """A workspace that places its jobs in the shell's operations queue.

    It reports every change of its rows, takes back a cancel requested from the queue and
    stops its jobs before the shell closes the project.
    """

    def connect_operation_changed(
        self, callback: Callable[[OperationPresentation], None]
    ) -> None: ...

    def cancel_operation(self, operation_id: str) -> bool: ...

    def teardown_project(self) -> None: ...


@runtime_checkable
class DirtyWorkspaceViewPort(Protocol):
    @property
    def has_unsaved_changes(self) -> bool: ...

    @property
    def can_save_changes(self) -> bool: ...

    def save_changes(self) -> bool: ...

    def discard_changes(self) -> None: ...


@runtime_checkable
class SelectionAwareWorkspaceViewPort(Protocol):
    def apply_selection(self, selection: SelectionContext) -> None: ...


@runtime_checkable
class NavigationRequestViewPort(Protocol):
    def connect_navigation_requested(
        self,
        callback: Callable[[SelectionKind, EntityId], None],
    ) -> None: ...


@runtime_checkable
class EntityChangeViewPort(Protocol):
    def connect_entities_changed(self, callback: Callable[[], None]) -> None: ...


@runtime_checkable
class EntityRefreshViewPort(Protocol):
    def refresh_entities(self) -> None: ...


@runtime_checkable
class WorkspaceStateViewPort(Protocol):
    def export_workspace_state(self) -> dict[str, str]: ...

    def restore_workspace_state(self, state: dict[str, str]) -> None: ...


WorkspaceFactory = Callable[[WorkspaceContext], WorkspaceController]


@dataclass(frozen=True, slots=True)
class WorkspaceDescriptor:
    id: str
    title_key: str
    order: int
    factory: WorkspaceFactory
    supported_selection_kinds: tuple[SelectionKind, ...] = ()
    required_capability: str | None = None
    unavailable_message_key: str | None = None

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.title_key.strip() or self.order < 0:
            raise ValueError("Workspace descriptor identity, title and order are invalid")

    @property
    def title(self) -> str:
        return resolve_translation_key(self.title_key)

    @property
    def unavailable_message(self) -> str | None:
        return (
            None
            if self.unavailable_message_key is None
            else resolve_translation_key(self.unavailable_message_key)
        )


class WorkspaceRegistry:
    def __init__(self) -> None:
        self._items: dict[str, WorkspaceDescriptor] = {}

    def register(self, descriptor: WorkspaceDescriptor) -> None:
        if descriptor.id in self._items:
            raise ValueError(f"Duplicate workspace id: {descriptor.id}")
        self._items[descriptor.id] = descriptor

    def get(self, workspace_id: str) -> WorkspaceDescriptor:
        try:
            return self._items[workspace_id]
        except KeyError as error:
            raise KeyError(f"Unknown workspace id: {workspace_id}") from error

    def list(self) -> tuple[WorkspaceDescriptor, ...]:
        return tuple(sorted(self._items.values(), key=lambda item: (item.order, item.id)))

    def available(self, capabilities: ProjectCapabilities) -> tuple[WorkspaceDescriptor, ...]:
        return tuple(
            item
            for item in self.list()
            if item.required_capability is None
            or bool(getattr(capabilities, item.required_capability, False))
        )

    def default(self, capabilities: ProjectCapabilities) -> WorkspaceDescriptor:
        available = self.available(capabilities)
        if not available:
            raise RuntimeError("No workspace is available for this project")
        return available[0]


class WidgetWorkspaceController:
    _COMMAND_METHODS = {
        "reset-view": "reset_view",
        "fit-page": "fit_page",
        "actual-size": "actual_size",
        "previous-view": "previous_view",
        "previous-region": "previous_region",
        "next-region": "next_region",
        "clear-filters": "clear_filters",
    }

    def __init__(self, widget: QWidget) -> None:
        self._widget = widget

    @property
    def root_widget(self) -> QWidget:
        return self._widget

    def activate(self, selection: SelectionContext | None) -> None:
        if selection is not None and isinstance(self._widget, SelectionAwareWorkspaceViewPort):
            self._widget.apply_selection(selection)

    def suspend(self) -> None:
        pass

    def active_operations(self) -> tuple[ActiveOperation, ...]:
        if isinstance(self._widget, OperationReportingViewPort):
            return self._widget.active_operations()
        return ()

    def can_close(self) -> bool:
        return not (
            isinstance(self._widget, DirtyWorkspaceViewPort) and self._widget.has_unsaved_changes
        )

    def close_request(
        self,
        workspace_id: str,
        reason: WorkspaceCloseReason,
    ) -> WorkspaceCloseRequest | None:
        if self.can_close():
            return None
        view = self._widget
        can_save = isinstance(view, DirtyWorkspaceViewPort) and view.can_save_changes
        return WorkspaceCloseRequest(
            workspace_id,
            reason,
            can_save,
            tr("shell.workspaces.this_workspace_has_unsaved_changes"),
        )

    def resolve_close(self, decision: WorkspaceCloseDecision) -> bool:
        if self.can_close():
            return True
        if decision is WorkspaceCloseDecision.CANCEL:
            return False
        view = self._widget
        if not isinstance(view, DirtyWorkspaceViewPort):
            return False
        if decision is WorkspaceCloseDecision.SAVE:
            return view.can_save_changes and view.save_changes() and self.can_close()
        view.discard_changes()
        return self.can_close()

    def dispose(self) -> None:
        self._widget.deleteLater()

    @property
    def command_ids(self) -> frozenset[str]:
        return frozenset(
            command_id
            for command_id, method_name in self._COMMAND_METHODS.items()
            if callable(getattr(self._widget, method_name, None))
        )

    def invoke_command(self, command_id: str) -> None:
        if command_id not in self.command_ids:
            raise RuntimeError(f"Active workspace does not provide command: {command_id}")
        method_name = self._COMMAND_METHODS[command_id]
        method = getattr(self._widget, method_name)
        method()


def unavailable_workspace(message: str) -> WorkspaceController:
    label = QLabel(message)
    label.setWordWrap(True)
    label.setObjectName("reconstellate.workspace-unavailable")
    return WidgetWorkspaceController(label)


class WorkspaceHost(QWidget):
    def __init__(self, registry: WorkspaceRegistry, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._registry = registry
        self._context: WorkspaceContext | None = None
        self._controllers: dict[str, WorkspaceController] = {}
        self._active_id: str | None = None
        self._stack = QStackedWidget(self)
        self._empty = QLabel(tr("shell.workspaces.open_or_create_a_project_to_begin"))
        self._empty.setObjectName("reconstellate.workspace-empty")
        self._empty.setWordWrap(True)
        self._stack.addWidget(self._empty)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._stack)

    @property
    def active_id(self) -> str | None:
        return self._active_id

    @property
    def active_root_widget(self) -> QWidget | None:
        if self._active_id is None:
            return None
        return self._controllers[self._active_id].root_widget

    @property
    def active_command_ids(self) -> frozenset[str]:
        if self._active_id is None:
            return frozenset()
        return self._controllers[self._active_id].command_ids

    def invoke_active_command(self, command_id: str) -> None:
        if self._active_id is None:
            raise RuntimeError("Workspace command requires an active workspace")
        self._controllers[self._active_id].invoke_command(command_id)

    def apply_active_selection(self, selection: SelectionContext) -> None:
        if self._active_id is None:
            raise RuntimeError("Selection restore requires an active workspace")
        self._controllers[self._active_id].activate(selection)

    def bind_project(self, context: WorkspaceContext | None) -> None:
        if not self.can_close():
            raise RuntimeError("Active workspace refused project close")
        self.dispose_project()
        self._context = context
        if context is None:
            self._stack.setCurrentWidget(self._empty)

    def activate(self, workspace_id: str) -> WorkspaceController:
        context = self._context
        if context is None:
            raise RuntimeError("Workspace activation requires an open project")
        descriptor = self._registry.get(workspace_id)
        if (
            self._active_id is not None
            and self._active_id != workspace_id
            and not self._controllers[self._active_id].can_close()
        ):
            raise RuntimeError("Active workspace has unsaved changes")
        controller = self._controllers.get(workspace_id)
        if controller is None:
            if descriptor.required_capability and not bool(
                getattr(_capabilities(context), descriptor.required_capability, False)
            ):
                controller = unavailable_workspace(
                    descriptor.unavailable_message
                    or tr("shell.workspaces.this_workspace_is_unavailable")
                )
            else:
                try:
                    controller = descriptor.factory(context)
                except Exception as error:
                    controller = unavailable_workspace(
                        tr(
                            "shell.workspaces.workspace_failed_to_start_value0_value1",
                            value0=type(error).__name__,
                            value1=error,
                        )
                    )
            self._controllers[workspace_id] = controller
            self._stack.addWidget(controller.root_widget)
        if self._active_id is not None and self._active_id in self._controllers:
            self._controllers[self._active_id].suspend()
        self._active_id = workspace_id
        self._stack.setCurrentWidget(controller.root_widget)
        controller.activate(context.selection.current)
        return controller

    def route_selection(self, selection: SelectionContext) -> str:
        descriptor = next(
            (
                item
                for item in self._registry.list()
                if selection.kind in item.supported_selection_kinds
            ),
            None,
        )
        if descriptor is None:
            descriptor = self._registry.default(_capabilities_required(self._context))
        self.activate(descriptor.id)
        return descriptor.id

    def active_operations(self) -> tuple[ActiveOperation, ...]:
        return tuple(
            operation
            for controller in self._controllers.values()
            for operation in controller.active_operations()
        )

    def can_close(self) -> bool:
        return all(controller.can_close() for controller in self._controllers.values())

    def resolve_close(
        self,
        reason: WorkspaceCloseReason,
        decider: WorkspaceCloseDecider,
        *,
        active_only: bool = False,
    ) -> bool:
        items = (
            ((self._active_id, self._controllers[self._active_id]),)
            if active_only and self._active_id is not None
            else tuple(self._controllers.items())
        )
        for workspace_id, controller in items:
            request = controller.close_request(workspace_id, reason)
            if request is None:
                continue
            decision = decider(request)
            if decision is WorkspaceCloseDecision.SAVE and not request.can_save:
                return False
            if not controller.resolve_close(decision):
                return False
        return True

    def dispose_project(self) -> None:
        for controller in self._controllers.values():
            controller.dispose()
        self._controllers.clear()
        self._active_id = None
        self._context = None


def _capabilities(context: WorkspaceContext) -> ProjectCapabilities:
    return ProjectCapabilities(
        source_workspace=True,
        profile_library=True,
        raster_media_types=context.services.source_pages.supported_media_types(),
    )


def _capabilities_required(context: WorkspaceContext | None) -> ProjectCapabilities:
    if context is None:
        return ProjectCapabilities(False, False, ())
    return _capabilities(context)
