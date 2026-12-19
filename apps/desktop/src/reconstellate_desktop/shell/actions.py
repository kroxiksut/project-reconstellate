"""Canonical shell action registry independent of menus and toolbars."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from re import fullmatch

from reconstellate_desktop.localization import resolve_translation_key, tr


class ActionScope(StrEnum):
    APPLICATION = "application"
    PROJECT = "project"
    WORKSPACE = "workspace"
    SELECTION = "selection"
    OPERATION = "operation"


class ActionPlacement(StrEnum):
    MENU = "menu"
    TOOLBAR = "toolbar"


@dataclass(frozen=True, slots=True)
class ActionContext:
    project_open: bool = False
    capabilities: frozenset[str] = frozenset()
    selection_kind: str | None = None
    active_workspace_id: str | None = None
    active_job_ids: frozenset[str] = frozenset()
    dirty: bool = False
    workspace_commands: frozenset[str] = frozenset()
    checked_action_ids: frozenset[str] = frozenset()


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
    scope: ActionScope = ActionScope.APPLICATION
    menu: str = "Project"
    placements: frozenset[ActionPlacement] = frozenset({ActionPlacement.MENU})
    icon_id: str | None = None
    target_selection_kinds: frozenset[str] = frozenset()
    checkable: bool = False
    required_capability: str | None = None
    required_job_id: str | None = None
    required_workspace_command: str | None = None

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.text_key.strip():
            raise ValueError("Action id and text key must not be empty")
        if fullmatch(r"[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*", self.id) is None:
            raise ValueError(f"Action id is not stable: {self.id}")
        if self.shortcut is not None and not self.shortcut.strip():
            raise ValueError("Action shortcut must not be blank")
        if not self.placements:
            raise ValueError("Action requires at least one placement")
        if (
            self.icon_id is not None
            and fullmatch(r"[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*", self.icon_id) is None
        ):
            raise ValueError(f"Action icon id is not stable: {self.icon_id}")
        if self.target_selection_kinds and self.scope is not ActionScope.SELECTION:
            raise ValueError("Action selection targets require selection scope")
        if self.required_job_id is not None and self.scope is not ActionScope.OPERATION:
            raise ValueError("Action operation job requires operation scope")
        if self.required_workspace_command is not None and self.scope is not ActionScope.WORKSPACE:
            raise ValueError("Action workspace command requires workspace scope")

    @property
    def requires_project(self) -> bool:
        return self.scope is not ActionScope.APPLICATION

    @property
    def toolbar(self) -> bool:
        return ActionPlacement.TOOLBAR in self.placements

    @property
    def in_menu(self) -> bool:
        return ActionPlacement.MENU in self.placements

    @property
    def text(self) -> str:
        return resolve_translation_key(self.text_key)


class ActionRegistry:
    def __init__(self) -> None:
        self._descriptors: dict[str, ActionDescriptor] = {}
        self._handlers: dict[str, Callable[[], None]] = {}
        self._shortcut_owners: dict[str, str] = {}

    def register(
        self, descriptor: ActionDescriptor, handler: Callable[[], None] | None = None
    ) -> None:
        if descriptor.id in self._descriptors:
            raise ValueError(f"Duplicate action id: {descriptor.id}")
        shortcut_key = self._shortcut_key(descriptor.shortcut)
        if shortcut_key is not None and shortcut_key in self._shortcut_owners:
            raise ValueError(
                f"Shortcut conflict: {descriptor.shortcut} is already used by "
                f"{self._shortcut_owners[shortcut_key]}"
            )
        self._descriptors[descriptor.id] = descriptor
        if shortcut_key is not None:
            self._shortcut_owners[shortcut_key] = descriptor.id
        if handler is not None:
            self._handlers[descriptor.id] = handler

    @staticmethod
    def _shortcut_key(shortcut: str | None) -> str | None:
        if shortcut is None:
            return None
        return "".join(shortcut.split()).casefold()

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
        elif descriptor.target_selection_kinds and (
            context.selection_kind not in descriptor.target_selection_kinds
        ):
            reason = tr(
                "shell.actions.select_a_value0_first",
                value0=" / ".join(sorted(descriptor.target_selection_kinds)),
            )
        elif (
            descriptor.required_job_id is not None
            and descriptor.required_job_id not in context.active_job_ids
        ):
            reason = tr("shell.actions.there_is_no_matching_operation_to_cancel")
        elif not workspace_command_available:
            reason = tr("shell.actions.the_active_workspace_does_not_provide_this_command")
        checked = descriptor.checkable and descriptor.id in context.checked_action_ids
        return ActionState(reason is None, visible=visible, checked=checked, reason=reason)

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
        ActionDescriptor(
            "project.new",
            "shell.actions.new_project",
            "Ctrl+N",
            placements=frozenset({ActionPlacement.MENU, ActionPlacement.TOOLBAR}),
            icon_id="project.new",
        ),
        ActionDescriptor(
            "project.open",
            "shell.actions.open_project",
            "Ctrl+O",
            placements=frozenset({ActionPlacement.MENU, ActionPlacement.TOOLBAR}),
            icon_id="project.open",
        ),
        ActionDescriptor(
            "project.close",
            "shell.actions.close_project",
            "Ctrl+Shift+W",
            scope=ActionScope.PROJECT,
            icon_id="project.close",
        ),
        ActionDescriptor(
            "source.register",
            "shell.actions.register_source",
            "Ctrl+I",
            scope=ActionScope.PROJECT,
            menu="Data",
            placements=frozenset({ActionPlacement.MENU, ActionPlacement.TOOLBAR}),
            icon_id="source.register",
            required_capability="source_workspace",
        ),
        ActionDescriptor(
            "source.check",
            "shell.actions.check_source",
            scope=ActionScope.SELECTION,
            menu="Data",
            icon_id="source.check",
            target_selection_kinds=frozenset({"source"}),
            required_capability="source_workspace",
        ),
        ActionDescriptor(
            "source.relink",
            "shell.actions.relink_source",
            scope=ActionScope.SELECTION,
            menu="Data",
            icon_id="source.relink",
            target_selection_kinds=frozenset({"source"}),
            required_capability="source_workspace",
        ),
        ActionDescriptor(
            "source.cancel-registration",
            "shell.actions.cancel_source_inspection",
            scope=ActionScope.OPERATION,
            menu="Data",
            icon_id="source.cancel-registration",
            required_capability="source_workspace",
            required_job_id="source-registration",
        ),
        ActionDescriptor(
            "view.reset-layout",
            "shell.actions.reset_layout",
            menu="View",
            icon_id="view.reset-layout",
        ),
        ActionDescriptor(
            "view.reset-workspace",
            "shell.actions.reset_current_workspace_view",
            scope=ActionScope.WORKSPACE,
            menu="View",
            icon_id="view.reset-workspace",
            required_workspace_command="reset-view",
        ),
        ActionDescriptor(
            "view.clear-filters",
            "shell.actions.clear_current_workspace_filters",
            scope=ActionScope.WORKSPACE,
            menu="View",
            icon_id="view.clear-filters",
            required_workspace_command="clear-filters",
        ),
        ActionDescriptor(
            "view.fit-page",
            "shell.actions.fit_page",
            "Ctrl+0",
            scope=ActionScope.WORKSPACE,
            menu="View",
            icon_id="view.fit-page",
            required_workspace_command="fit-page",
        ),
        ActionDescriptor(
            "view.actual-size",
            "shell.actions.actual_size_100",
            "Ctrl+1",
            scope=ActionScope.WORKSPACE,
            menu="View",
            icon_id="view.actual-size",
            required_workspace_command="actual-size",
        ),
        ActionDescriptor(
            "view.previous-view",
            "shell.actions.previous_canvas_view",
            "Alt+Left",
            scope=ActionScope.WORKSPACE,
            menu="View",
            icon_id="view.previous-view",
            required_workspace_command="previous-view",
        ),
        ActionDescriptor(
            "view.previous-region",
            "shell.actions.previous_profile_roi",
            "Ctrl+PgUp",
            scope=ActionScope.WORKSPACE,
            menu="View",
            icon_id="view.previous-region",
            required_workspace_command="previous-region",
        ),
        ActionDescriptor(
            "view.next-region",
            "shell.actions.next_profile_roi",
            "Ctrl+PgDown",
            scope=ActionScope.WORKSPACE,
            menu="View",
            icon_id="view.next-region",
            required_workspace_command="next-region",
        ),
    ):
        registry.register(descriptor)
    return registry
