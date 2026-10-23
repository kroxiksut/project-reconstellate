"""Canonical shell action registry independent of menus and toolbars."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from reconstellate_desktop.localization import resolve_translation_key, tr


@dataclass(frozen=True, slots=True)
class ActionContext:
    project_open: bool = False
    capabilities: frozenset[str] = frozenset()
    selection_kind: str | None = None
    active_workspace_id: str | None = None
    active_job_ids: frozenset[str] = frozenset()
    dirty: bool = False
    workspace_commands: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ActionState:
    enabled: bool
    visible: bool = True
    checked: bool = False
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ActionDescriptor:
    id: str
    text_key: str
    shortcut: str | None = None
    requires_project: bool = False
    menu: str = "Project"
    toolbar: bool = False
    required_capability: str | None = None
    required_selection_kind: str | None = None
    required_job_id: str | None = None
    required_workspace_command: str | None = None

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.text_key.strip():
            raise ValueError("Action id and text key must not be empty")

    @property
    def text(self) -> str:
        return resolve_translation_key(self.text_key)


class ActionRegistry:
    def __init__(self) -> None:
        self._descriptors: dict[str, ActionDescriptor] = {}
        self._handlers: dict[str, Callable[[], None]] = {}

    def register(
        self, descriptor: ActionDescriptor, handler: Callable[[], None] | None = None
    ) -> None:
        if descriptor.id in self._descriptors:
            raise ValueError(f"Duplicate action id: {descriptor.id}")
        self._descriptors[descriptor.id] = descriptor
        if handler is not None:
            self._handlers[descriptor.id] = handler

    def bind(self, action_id: str, handler: Callable[[], None]) -> None:
        self.get(action_id)
        self._handlers[action_id] = handler

    def get(self, action_id: str) -> ActionDescriptor:
        try:
            return self._descriptors[action_id]
        except KeyError as error:
            raise KeyError(f"Unknown action id: {action_id}") from error

    def list(self) -> tuple[ActionDescriptor, ...]:
        return tuple(self._descriptors.values())

    def state(self, action_id: str, context: ActionContext) -> ActionState:
        descriptor = self.get(action_id)
        reason: str | None = None
        workspace_command_available = (
            descriptor.required_workspace_command is None
            or descriptor.required_workspace_command in context.workspace_commands
        )
        visible = workspace_command_available
        if descriptor.requires_project and not context.project_open:
            reason = tr("shell.actions.open_or_create_a_project_first")
        elif (
            descriptor.required_capability is not None
            and descriptor.required_capability not in context.capabilities
        ):
            reason = tr("shell.actions.this_project_does_not_provide_the_required_capability")
        elif (
            descriptor.required_selection_kind is not None
            and descriptor.required_selection_kind != context.selection_kind
        ):
            reason = tr(
                "shell.actions.select_a_value0_first", value0=descriptor.required_selection_kind
            )
        elif (
            descriptor.required_job_id is not None
            and descriptor.required_job_id not in context.active_job_ids
        ):
            reason = tr("shell.actions.there_is_no_matching_operation_to_cancel")
        elif not workspace_command_available:
            reason = tr("shell.actions.the_active_workspace_does_not_provide_this_command")
        return ActionState(reason is None, visible=visible, reason=reason)

    def invoke(
        self,
        action_id: str,
        context: ActionContext | None = None,
        *,
        project_open: bool | None = None,
    ) -> None:
        if context is None:
            context = ActionContext(project_open=bool(project_open))
        state = self.state(action_id, context)
        if not state.enabled:
            raise RuntimeError(
                f"Action requires an available command context: {action_id}. "
                f"{state.reason or 'Action is unavailable.'}"
            )
        handler = self._handlers.get(action_id)
        if handler is None:
            raise RuntimeError(f"Action has no bound handler: {action_id}")
        handler()


def create_default_action_registry() -> ActionRegistry:
    registry = ActionRegistry()
    for descriptor in (
        ActionDescriptor("project.new", "shell.actions.new_project", "Ctrl+N", toolbar=True),
        ActionDescriptor("project.open", "shell.actions.open_project", "Ctrl+O", toolbar=True),
        ActionDescriptor("project.close", "shell.actions.close_project", "Ctrl+Shift+W", True),
        ActionDescriptor(
            "source.register",
            "shell.actions.register_source",
            "Ctrl+I",
            True,
            "Data",
            True,
            "source_workspace",
        ),
        ActionDescriptor(
            "source.check",
            "shell.actions.check_source",
            None,
            True,
            "Data",
            False,
            "source_workspace",
            "source",
        ),
        ActionDescriptor(
            "source.relink",
            "shell.actions.relink_source",
            None,
            True,
            "Data",
            False,
            "source_workspace",
            "source",
        ),
        ActionDescriptor(
            "source.cancel-registration",
            "shell.actions.cancel_source_inspection",
            None,
            True,
            "Data",
            False,
            "source_workspace",
            None,
            "source-registration",
        ),
        ActionDescriptor("view.reset-layout", "shell.actions.reset_layout", None, menu="View"),
        ActionDescriptor(
            "view.reset-workspace",
            "shell.actions.reset_current_workspace_view",
            None,
            True,
            "View",
            required_workspace_command="reset-view",
        ),
        ActionDescriptor(
            "view.clear-filters",
            "shell.actions.clear_current_workspace_filters",
            None,
            True,
            "View",
            required_workspace_command="clear-filters",
        ),
        ActionDescriptor(
            "view.fit-page",
            "shell.actions.fit_page",
            "Ctrl+0",
            True,
            "View",
            required_workspace_command="fit-page",
        ),
        ActionDescriptor(
            "view.actual-size",
            "shell.actions.actual_size_100",
            "Ctrl+1",
            True,
            "View",
            required_workspace_command="actual-size",
        ),
        ActionDescriptor(
            "view.previous-view",
            "shell.actions.previous_canvas_view",
            "Alt+Left",
            True,
            "View",
            required_workspace_command="previous-view",
        ),
        ActionDescriptor(
            "view.previous-region",
            "shell.actions.previous_profile_roi",
            "Ctrl+PgUp",
            True,
            "View",
            required_workspace_command="previous-region",
        ),
        ActionDescriptor(
            "view.next-region",
            "shell.actions.next_profile_roi",
            "Ctrl+PgDown",
            True,
            "View",
            required_workspace_command="next-region",
        ),
    ):
        registry.register(descriptor)
    return registry
