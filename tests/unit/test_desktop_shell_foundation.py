from __future__ import annotations

import ast
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDockWidget, QMenu, QWidget
from reconstellate_core.identifiers import EntityId
from reconstellate_desktop.composition.application import (
    ApplicationComposition,
    create_application,
)
from reconstellate_desktop.main import create_main_window
from reconstellate_desktop.qt_source_adapters import qt_source_adapters
from reconstellate_desktop.shell.actions import (
    ActionContext,
    ActionDescriptor,
    ActionPlacement,
    ActionRegistry,
    ActionScope,
    create_default_action_registry,
)
from reconstellate_desktop.shell.config import (
    INSPECTOR_OBJECT_NAME,
    NAVIGATOR_OBJECT_NAME,
    OPERATIONS_OBJECT_NAME,
    WINDOW_OBJECT_NAME,
    WORKSPACE_HOST_OBJECT_NAME,
)
from reconstellate_desktop.shell.errors import DesktopErrorCode, map_desktop_error
from reconstellate_desktop.shell.notifications import ErrorPresenter, NotificationSurface
from reconstellate_desktop.shell.panels import OperationsResultsPanel
from reconstellate_desktop.shell.preferences import RecentProject, UiPreferences
from reconstellate_desktop.shell.project_session import (
    ProjectServiceBundle,
    ProjectSession,
    ProjectSessionState,
)
from reconstellate_desktop.shell.selection import (
    SelectionContext,
    SelectionKind,
    SelectionStore,
)
from reconstellate_desktop.shell.source_presentation import source_dialog_filter
from reconstellate_desktop.shell.workspaces import (
    WidgetWorkspaceController,
    WorkspaceCloseDecision,
    WorkspaceCloseReason,
    WorkspaceContext,
    WorkspaceDescriptor,
    WorkspaceHost,
    WorkspaceRegistry,
    unavailable_workspace,
)
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.attempt_recovery import (
    AttemptRecoveryService,
    RecoveryFailure,
    RecoveryReport,
)
from reconstellate_services.source_workspace import SourcePageWorkspaceService
from reconstellate_storage.project_bootstrap import ProjectBootstrapper
from reconstellate_storage.repositories import (
    SQLiteProfileLibraryRepository,
    SQLiteSourceDocumentRepository,
)


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    return create_application([])


def test_entry_point_import_and_composition_have_no_project_side_effects(tmp_path: Path) -> None:
    composition = ApplicationComposition.create_default(tmp_path / "preferences.json")
    window = create_main_window(composition)
    try:
        assert window.objectName() == WINDOW_OBJECT_NAME
        assert window.project_summary is None
        assert window.active_workspace_id is None
        assert not (tmp_path / "preferences.json").exists()
    finally:
        window.close()


def test_project_session_create_open_token_and_idempotent_close(tmp_path: Path) -> None:
    factory = ApplicationComposition.create_default().session_factory
    first = factory.create()
    summary = first.create_project(tmp_path / "project", "Lifecycle")
    token = first.token

    assert first.state is ProjectSessionState.OPEN
    assert summary.display_name == "Lifecycle"
    assert token is not None and first.is_current(token)
    assert first.capabilities.source_workspace
    assert first.services.source_pages.list_sources() == ()

    first.close()
    first.close()
    assert first.state is ProjectSessionState.CLOSED
    assert token is not None and not first.is_current(token)
    with pytest.raises(RuntimeError, match="open session"):
        _ = first.services

    reopened = factory.create()
    assert reopened.open_project(tmp_path / "project").project_id == summary.project_id
    reopened.close()


def test_project_open_closes_attempts_abandoned_by_an_earlier_session(tmp_path: Path) -> None:
    interrupted_at = datetime(2026, 10, 6, 9, 30, tzinfo=UTC)
    report = RecoveryReport(
        interrupted_at, failures=(RecoveryFailure("fit", "OperationalError", "x"),)
    )

    class Recovery:
        calls = 0

        def interrupt_abandoned(self) -> RecoveryReport:
            self.calls += 1
            return report

    recovery = Recovery()

    def build_services(connection: sqlite3.Connection) -> ProjectServiceBundle:
        return ProjectServiceBundle(
            SourcePageWorkspaceService(
                SQLiteSourceDocumentRepository(connection), qt_source_adapters()
            ),
            AcceptedProfileLibraryService(SQLiteProfileLibraryRepository(connection)),
            attempt_recovery=cast(AttemptRecoveryService, recovery),
        )

    session = ProjectSession(ProjectBootstrapper(), build_services)
    assert session.recovery_report is None

    session.create_project(tmp_path / "project", "Recovery")

    assert recovery.calls == 1
    assert session.recovery_report is not None
    assert session.recovery_report is report
    assert session.recovery_report.failures[0].kind == "fit"

    session.close()
    assert session.recovery_report is None
    session.open_project(tmp_path / "project")
    assert recovery.calls == 2
    assert session.recovery_report is report
    session.close()


def test_project_session_failed_open_cleans_state_and_can_reset() -> None:
    class BrokenBootstrapper:
        def create(self, root: Path, display_name: str):
            del root, display_name
            raise PermissionError("blocked")

        def open(self, root: Path):
            del root
            raise FileNotFoundError("missing")

    session = ProjectSession(
        BrokenBootstrapper(),
        lambda _connection: pytest.fail("bundle builder must not run"),
    )
    with pytest.raises(FileNotFoundError, match="missing"):
        session.open_project(Path("missing"))
    assert session.state is ProjectSessionState.FAILED
    assert session.summary is None
    assert session.token is None
    session.reset_failure()
    assert session.state is ProjectSessionState.CLOSED


def test_selection_store_validates_project_deduplicates_and_propagates_origin() -> None:
    project_id = EntityId("project")
    source_id = EntityId("source")
    store = SelectionStore()
    events: list[SelectionContext | None] = []
    unsubscribe = store.subscribe(events.append)
    store.bind_project(project_id)
    selection = SelectionContext(
        project_id,
        SelectionKind.SOURCE,
        (source_id,),
        source_id,
        "navigator",
    )

    assert store.select(selection)
    assert not store.select(selection)
    assert store.current == selection
    assert events == [selection]
    with pytest.raises(ValueError, match="another project"):
        store.select(
            SelectionContext(
                EntityId("other"),
                SelectionKind.SOURCE,
                (source_id,),
                source_id,
                "canvas",
            )
        )
    assert store.clear()
    assert events[-1] is None
    unsubscribe()


def test_action_registry_validates_duplicates_preconditions_and_handlers() -> None:
    registry = ActionRegistry()
    descriptor = ActionDescriptor(
        "entity.refresh", "shell.actions.check_source", scope=ActionScope.PROJECT
    )
    calls: list[str] = []
    registry.register(descriptor, lambda: calls.append("called"))
    assert descriptor.text == "Check source"

    with pytest.raises(ValueError, match="Duplicate"):
        registry.register(descriptor)
    with pytest.raises(RuntimeError, match="requires"):
        registry.invoke(descriptor.id, project_open=False)
    registry.invoke(descriptor.id, project_open=True)
    assert calls == ["called"]
    assert tuple(item.id for item in create_default_action_registry().list()) == (
        "project.new",
        "project.open",
        "project.close",
        "source.register",
        "source.check",
        "source.relink",
        "source.cancel-registration",
        "view.reset-layout",
        "view.reset-workspace",
        "view.clear-filters",
        "view.fit-page",
        "view.actual-size",
        "view.previous-view",
        "view.previous-region",
        "view.next-region",
    )
    shortcuts = tuple(
        item.shortcut
        for item in create_default_action_registry().list()
        if item.shortcut is not None
    )
    assert len(shortcuts) == len(set(shortcuts))
    assert not {"Ctrl+Z", "Ctrl+Y", "Esc", "Delete"} & set(shortcuts)


def test_action_registry_rejects_shortcut_conflicts_before_qactions_exist() -> None:
    registry = ActionRegistry()
    registry.register(
        ActionDescriptor(
            "project.first",
            "shell.actions.new_project",
            shortcut="Ctrl+Shift+P",
        )
    )

    with pytest.raises(ValueError, match="Shortcut conflict"):
        registry.register(
            ActionDescriptor(
                "project.second",
                "shell.actions.open_project",
                shortcut=" ctrl+shift+p ",
            )
        )


def test_action_descriptor_rejects_incoherent_scope_contracts() -> None:
    with pytest.raises(ValueError, match="selection targets"):
        ActionDescriptor(
            "source.invalid",
            "shell.actions.check_source",
            scope=ActionScope.PROJECT,
            target_selection_kinds=frozenset({"source"}),
        )
    with pytest.raises(ValueError, match="operation job"):
        ActionDescriptor(
            "source.invalid-job",
            "shell.actions.cancel_source_inspection",
            scope=ActionScope.PROJECT,
            required_job_id="source-registration",
        )
    with pytest.raises(ValueError, match="workspace command"):
        ActionDescriptor(
            "view.invalid-workspace",
            "shell.actions.reset_current_workspace_view",
            scope=ActionScope.PROJECT,
            required_workspace_command="reset-view",
        )


def test_checkable_action_state_comes_from_context_only_for_checkable_descriptor() -> None:
    registry = ActionRegistry()
    registry.register(
        ActionDescriptor(
            "view.layers",
            "shell.actions.reset_layout",
            checkable=True,
            placements=frozenset({ActionPlacement.MENU, ActionPlacement.TOOLBAR}),
        )
    )
    registry.register(ActionDescriptor("view.static", "shell.actions.reset_layout"))
    context = ActionContext(checked_action_ids=frozenset({"view.layers", "view.static"}))

    assert registry.state("view.layers", context).checked
    assert not registry.state("view.static", context).checked


def test_action_placement_does_not_imply_a_menu_entry() -> None:
    descriptor = ActionDescriptor(
        "view.toolbar-only",
        "shell.actions.reset_layout",
        placements=frozenset({ActionPlacement.TOOLBAR}),
    )

    assert descriptor.toolbar
    assert not descriptor.in_menu


def test_action_policy_reports_capability_selection_and_job_reasons() -> None:
    registry = create_default_action_registry()
    project = ActionContext(project_open=True, capabilities=frozenset({"source_workspace"}))

    check = registry.state("source.check", project)
    assert not check.enabled
    assert check.reason == "Select a source first."
    assert registry.state(
        "source.check",
        ActionContext(
            project_open=True,
            capabilities=frozenset({"source_workspace"}),
            selection_kind="source",
        ),
    ).enabled
    hidden = registry.state(
        "view.clear-filters",
        ActionContext(project_open=True, active_workspace_id="source-profile"),
    )
    assert not hidden.enabled and not hidden.visible
    contributed = registry.state(
        "view.clear-filters",
        ActionContext(
            project_open=True,
            active_workspace_id="profile-library",
            workspace_commands=frozenset({"clear-filters"}),
        ),
    )
    assert contributed.enabled and contributed.visible
    assert not registry.state("source.cancel-registration", project).enabled
    assert registry.state(
        "source.cancel-registration",
        ActionContext(
            project_open=True,
            capabilities=frozenset({"source_workspace"}),
            active_job_ids=frozenset({"source-registration"}),
        ),
    ).enabled


def test_source_dialog_filter_follows_active_capabilities() -> None:
    value = source_dialog_filter(("image/png", "image/tiff", "application/pdf"))
    assert "*.tif" in value
    assert "*.webp" in value
    assert "*.pdf" in value
    assert "CorelDRAW" not in value
    assert "*.cdr" not in value

    with_cdr = source_dialog_filter(("application/vnd.corel-draw",))
    assert "CorelDRAW" in with_cdr
    assert "*.cdr" in with_cdr


@pytest.mark.parametrize(
    ("error", "code"),
    (
        (FileExistsError("exists"), DesktopErrorCode.PROJECT_EXISTS),
        (FileNotFoundError("missing"), DesktopErrorCode.PROJECT_MISSING),
        (PermissionError("denied"), DesktopErrorCode.PERMISSION),
        (ValueError("invalid"), DesktopErrorCode.INVALID_INPUT),
        (RuntimeError("unexpected"), DesktopErrorCode.UNEXPECTED),
    ),
)
def test_error_mapping_always_supplies_recovery_and_details(
    error: Exception, code: DesktopErrorCode
) -> None:
    presentation = map_desktop_error(error)

    assert presentation.code is code
    assert presentation.title
    assert presentation.message
    assert presentation.recovery
    assert type(error).__name__ in presentation.technical_details


def test_error_presenter_uses_operations_for_known_errors_and_diagnostic_for_unexpected() -> None:
    presenter = ErrorPresenter(lambda: "diag-42")

    known = presenter.present("Relink failed", ValueError("bad"), affected_entity="source")
    unexpected = presenter.present("Refresh failed", RuntimeError("boom"))

    assert known.surface is NotificationSurface.OPERATIONS
    assert known.affected_entity == "source"
    assert known.diagnostic_id is None
    assert unexpected.surface is NotificationSurface.MODAL
    assert unexpected.diagnostic_id == "diag-42"
    assert "diag-42" in unexpected.technical_details


def test_operations_panel_keeps_user_warning_separate_from_technical_details() -> None:
    panel = OperationsResultsPanel()
    try:
        panel.add_warning_with_details(
            "Source relink failed · choose another file",
            technical_details="SourceIdentityMismatchError: hashes differ",
            diagnostic_id="diag-source",
        )
        assert panel.latest_technical_details() == ("SourceIdentityMismatchError: hashes differ")
        assert "SourceIdentityMismatchError" not in panel._lists["warnings"].item(0).text()  # noqa: SLF001,E501
    finally:
        panel.deleteLater()


def test_workspace_registry_orders_rejects_duplicates_and_has_fallback() -> None:
    registry = WorkspaceRegistry()
    later = WorkspaceDescriptor(
        "later",
        "shell.workspaces.profile_library",
        20,
        lambda _context: unavailable_workspace("later"),
    )
    first = WorkspaceDescriptor(
        "first",
        "shell.workspaces.source_profile",
        10,
        lambda _context: unavailable_workspace("first"),
    )
    registry.register(later)
    registry.register(first)

    assert tuple(item.id for item in registry.list()) == ("first", "later")
    with pytest.raises(ValueError, match="Duplicate"):
        registry.register(first)


def test_workspace_registry_filters_capabilities_and_selects_first_available() -> None:
    registry = WorkspaceRegistry()
    registry.register(
        WorkspaceDescriptor(
            "source",
            "shell.workspaces.source_profile",
            10,
            lambda _context: unavailable_workspace("source"),
            required_capability="source_workspace",
        )
    )
    registry.register(
        WorkspaceDescriptor(
            "library",
            "shell.workspaces.profile_library",
            20,
            lambda _context: unavailable_workspace("library"),
            required_capability="profile_library",
        )
    )
    from reconstellate_desktop.shell.project_session import ProjectCapabilities

    capabilities = ProjectCapabilities(False, True, ())
    assert tuple(item.id for item in registry.available(capabilities)) == ("library",)
    assert registry.default(capabilities).id == "library"
    with pytest.raises(RuntimeError, match="No workspace"):
        registry.default(ProjectCapabilities(False, False, ()))


def test_workspace_host_guards_dirty_switch_and_disposes_every_controller() -> None:
    events: list[str] = []

    class Controller(WidgetWorkspaceController):
        def __init__(self, name: str) -> None:
            super().__init__(QWidget())
            self.name = name
            self.closable = True

        def activate(self, selection) -> None:
            del selection
            events.append(f"activate:{self.name}")

        def suspend(self) -> None:
            events.append(f"suspend:{self.name}")

        def can_close(self) -> bool:
            return self.closable

        def dispose(self) -> None:
            events.append(f"dispose:{self.name}")
            super().dispose()

    registry = WorkspaceRegistry()
    controllers = {name: Controller(name) for name in ("first", "second")}
    for order, name in enumerate(controllers):
        registry.register(
            WorkspaceDescriptor(
                name,
                "shell.workspaces.source_profile",
                order,
                lambda _context, key=name: controllers[key],
            )
        )

    def broken_factory(_context):
        raise RuntimeError("broken workspace")

    registry.register(
        WorkspaceDescriptor("broken", "shell.workspaces.profile_review", 30, broken_factory)
    )
    from reconstellate_desktop.shell.project_session import (
        ProjectServiceBundle,
        ProjectSessionToken,
        ProjectSummary,
    )

    host = WorkspaceHost(registry)
    project_id = EntityId("project")
    selection = SelectionStore()
    selection.bind_project(project_id)
    context = WorkspaceContext(
        ProjectSummary(project_id, "Test", Path("project")),
        ProjectSessionToken(project_id, 1),
        cast(ProjectServiceBundle, object()),
        selection,
    )
    try:
        host.bind_project(context)
        assert host.activate("first") is controllers["first"]
        controllers["first"].closable = False
        with pytest.raises(RuntimeError, match="unsaved"):
            host.activate("second")
        assert host.active_id == "first"
        controllers["first"].closable = True
        assert host.activate("second") is controllers["second"]
        broken = host.activate("broken")
        assert broken.root_widget.objectName() == "reconstellate.workspace-unavailable"
        host.bind_project(None)
        assert host.active_id is None
        assert events == [
            "activate:first",
            "suspend:first",
            "activate:second",
            "suspend:second",
            "dispose:first",
            "dispose:second",
        ]
    finally:
        host.deleteLater()


def test_workspace_close_contract_supports_cancel_save_and_discard() -> None:
    class DirtyWidget(QWidget):
        def __init__(self, *, can_save: bool) -> None:
            super().__init__()
            self.dirty = True
            self.can_save = can_save
            self.saved = 0
            self.discarded = 0

        @property
        def has_unsaved_changes(self) -> bool:
            return self.dirty

        @property
        def can_save_changes(self) -> bool:
            return self.can_save

        def save_changes(self) -> bool:
            self.saved += 1
            self.dirty = False
            return True

        def discard_changes(self) -> None:
            self.discarded += 1
            self.dirty = False

    savable = DirtyWidget(can_save=True)
    controller = WidgetWorkspaceController(savable)
    request = controller.close_request("editor", WorkspaceCloseReason.CLOSE_PROJECT)
    assert request is not None and request.can_save
    assert not controller.resolve_close(WorkspaceCloseDecision.CANCEL)
    assert controller.resolve_close(WorkspaceCloseDecision.SAVE)
    assert savable.saved == 1

    discard_only = DirtyWidget(can_save=False)
    controller = WidgetWorkspaceController(discard_only)
    request = controller.close_request("review", WorkspaceCloseReason.SWITCH_WORKSPACE)
    assert request is not None and not request.can_save
    assert controller.resolve_close(WorkspaceCloseDecision.DISCARD)
    assert discard_only.discarded == 1
    savable.deleteLater()
    discard_only.deleteLater()


def test_main_window_uses_injected_dirty_close_decision(tmp_path: Path) -> None:
    class DirtyWidget(QWidget):
        dirty = True
        can_save_changes = False
        discarded = 0

        @property
        def has_unsaved_changes(self) -> bool:
            return self.dirty

        def save_changes(self) -> bool:
            return False

        def discard_changes(self) -> None:
            self.discarded += 1
            self.dirty = False

    dirty = DirtyWidget()
    registry = WorkspaceRegistry()
    registry.register(
        WorkspaceDescriptor(
            "dirty",
            "shell.workspaces.profile_review",
            0,
            lambda _context: WidgetWorkspaceController(dirty),
        )
    )
    composition = ApplicationComposition.create_default()
    composition.workspaces = registry
    decisions: list[WorkspaceCloseDecision] = [WorkspaceCloseDecision.CANCEL]
    composition.close_decider = lambda _request: decisions[-1]
    window = create_main_window(composition)
    try:
        window.create_project_at(tmp_path / "dirty-project", "Dirty")
        assert not window.close_project()
        assert window.project_summary is not None
        decisions.append(WorkspaceCloseDecision.DISCARD)
        assert window.close_project()
        assert dirty.discarded == 1
        assert window.project_summary is None
    finally:
        dirty.dirty = False
        window.close()


def test_existing_manifest_and_invalid_open_preserve_active_project(tmp_path: Path) -> None:
    window = create_main_window(ApplicationComposition.create_default())
    try:
        first = window.create_project_at(tmp_path / "project", "First")
        with pytest.raises(FileExistsError, match="manifest"):
            window.create_project_at(tmp_path / "project", "Replacement")
        assert window.project_summary == first

        with pytest.raises(FileNotFoundError):
            window.open_project_at(tmp_path / "missing")
        assert window.project_summary == first

        assert window.close_project()
        reopened = window.open_project_at(tmp_path / "project")
        assert reopened.project_id == first.project_id
    finally:
        window.close()


def test_ui_preferences_round_trip_mru_dedup_and_corrupt_recovery(tmp_path: Path) -> None:
    path = tmp_path / "ui.json"
    preferences = UiPreferences(path, maximum_recent=2)
    preferences.add_recent(RecentProject("One", "C:/one", datetime(2026, 1, 1, tzinfo=UTC)))
    preferences.add_recent(RecentProject("Two", "C:/two", datetime(2026, 1, 2, tzinfo=UTC)))
    preferences.add_recent(RecentProject("One renamed", "C:/one", datetime(2026, 1, 3, tzinfo=UTC)))
    preferences.last_workspace_id = "source-profile"
    preferences.window_geometry = "geometry"
    preferences.theme = "system"
    view = preferences.project_view("project-1")
    view.last_workspace_id = "source-profile"
    view.last_selection = {"kind": "source", "entity_id": "source-1"}
    view.workspace_settings = {"source-profile": {"layer": "raster"}}
    preferences.save()

    reopened = UiPreferences.load(path, maximum_recent=2)
    assert tuple(item.display_name for item in reopened.recent_projects) == (
        "One renamed",
        "Two",
    )
    assert reopened.last_workspace_id == "source-profile"
    assert reopened.window_geometry == "geometry"
    assert reopened.theme == "system"
    assert reopened.project_view("project-1").last_selection == {
        "kind": "source",
        "entity_id": "source-1",
    }
    assert reopened.project_view("project-1").workspace_settings == {
        "source-profile": {"layer": "raster"}
    }
    assert not path.with_name(f".{path.name}.tmp").exists()

    path.write_text("not json", encoding="utf-8")
    assert UiPreferences.load(path).recent_projects == ()

    path.write_text('{"schema_version":999}', encoding="utf-8")
    assert UiPreferences.load(path).project_views == {}


def test_main_window_stable_shell_panels_and_project_switch(tmp_path: Path) -> None:
    window = create_main_window(ApplicationComposition.create_default())
    try:
        first = window.create_project_at(tmp_path / "first", "First")
        second = window.create_project_at(tmp_path / "second", "Second")

        assert first.project_id != second.project_id
        assert window.project_summary == second
        assert window.findChild(QWidget, NAVIGATOR_OBJECT_NAME) is not None
        assert window.findChild(QWidget, INSPECTOR_OBJECT_NAME) is not None
        assert window.findChild(QWidget, OPERATIONS_OBJECT_NAME) is not None
        assert window.findChild(QWidget, WORKSPACE_HOST_OBJECT_NAME) is not None
        assert window.findChild(QMenu, "menu.project") is not None
        assert window.findChild(QMenu, "menu.data") is not None
        assert window.findChild(QMenu, "menu.view") is not None
        assert window.findChild(QMenu, "menu.workspace") is not None
        assert window.findChild(QMenu, "menu.tools") is not None
        assert window.findChild(QMenu, "menu.help") is not None
        check_action = window.findChild(QAction, "source.check")
        assert check_action is not None
        assert check_action.isEnabled() is False
        assert "Select a source" in check_action.toolTip()
        new_action = window.findChild(QAction, "project.new")
        assert new_action is not None
        assert new_action.shortcut().toString() == "Ctrl+N"
        assert new_action.shortcutContext() is Qt.ShortcutContext.WindowShortcut
        reset_workspace = window.findChild(QAction, "view.reset-workspace")
        clear_filters = window.findChild(QAction, "view.clear-filters")
        assert reset_workspace is not None and reset_workspace.isVisible()
        assert clear_filters is not None and not clear_filters.isVisible()
        reset_identity = id(reset_workspace)
        window.activate_workspace("profile-library")
        assert id(window.findChild(QAction, "view.reset-workspace")) == reset_identity
        assert clear_filters.isVisible() and clear_filters.isEnabled()
        assert window._library_widget is not None  # noqa: SLF001
        window._library_widget.set_filter_text("nothing")  # noqa: SLF001
        clear_filters.trigger()
        assert window._library_widget.filter_text == ""  # noqa: SLF001
        navigator_dock = window.findChild(QDockWidget, NAVIGATOR_OBJECT_NAME)
        assert navigator_dock is not None
        navigator_dock.hide()
        assert navigator_dock.isHidden()
        window.reset_layout()
        assert not navigator_dock.isHidden()
        window._show_error(  # noqa: SLF001
            "Validation failed", ValueError("technical-only-detail"), affected_entity="source"
        )
        assert "technical-only-detail" in (
            window._operations.latest_technical_details() or ""  # noqa: SLF001
        )
        assert window.close_project()
        assert window.project_summary is None
    finally:
        window.close()


def test_recent_project_missing_locate_and_remove_are_preferences_only(tmp_path: Path) -> None:
    preferences_path = tmp_path / "ui.json"
    composition = ApplicationComposition.create_default(preferences_path)
    missing = tmp_path / "missing-project"
    located = tmp_path / "located-project"
    located.mkdir()
    composition.preferences.add_recent(
        RecentProject("Missing", str(missing), datetime(2026, 2, 1, tzinfo=UTC))
    )
    window = create_main_window(composition)
    try:
        recent_menu = window.findChild(QMenu, "menu.project.recent")
        assert recent_menu is not None
        window.locate_recent_project(str(missing), located)
        assert composition.preferences.recent_projects[0].root == str(located.resolve())
        window.remove_recent_project(str(located.resolve()))
        assert composition.preferences.recent_projects == ()
        assert located.is_dir()
    finally:
        window.close()


def test_project_close_shortcut_uses_window_scope_offscreen(tmp_path: Path) -> None:
    window = create_main_window(ApplicationComposition.create_default())
    try:
        window.create_project_at(tmp_path / "project", "Shortcut")
        window.show()
        window.activateWindow()
        QApplication.processEvents()

        QTest.keyClick(
            window,
            Qt.Key.Key_W,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )
        QApplication.processEvents()

        assert window.project_summary is None
        # QTest leaves the shortcut's modifiers pressed for every later test, and Qt reads the
        # keyboard state when a table row is selected: release them so the keyboard is as it was.
        QTest.keyRelease(window, Qt.Key.Key_Shift, Qt.KeyboardModifier.NoModifier)
        QTest.keyRelease(window, Qt.Key.Key_Control, Qt.KeyboardModifier.NoModifier)
        assert QApplication.keyboardModifiers() is Qt.KeyboardModifier.NoModifier
    finally:
        window.close()


def test_project_workspace_and_valid_source_selection_restore_after_reopen(
    tmp_path: Path,
) -> None:
    preferences_path = tmp_path / "ui.json"
    composition = ApplicationComposition.create_default(preferences_path)
    window = create_main_window(composition)
    project_root = tmp_path / "project"
    source_path = tmp_path / "source.png"
    image = QImage(8, 8, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(source_path), cast(bytes, "PNG"))
    try:
        summary = window.create_project_at(project_root, "Restore")
        window.register_source_path(source_path, (0,))
        source_widget = window._source_widget  # noqa: SLF001
        assert source_widget is not None
        source = source_widget.source
        assert source is not None
        window.activate_workspace("profile-library")
        project_id = str(summary.project_id)
        assert window.close_project()
        composition.preferences.save()
        assert composition.preferences.project_view(project_id).last_selection == {
            "kind": "source",
            "entity_id": str(source.id),
        }
    finally:
        window.close()

    reopened = create_main_window(ApplicationComposition.create_default(preferences_path))
    try:
        reopened.open_project_at(project_root)
        assert reopened.active_workspace_id == "profile-library"
        assert reopened._composition.selection.current is not None  # noqa: SLF001
        assert reopened._composition.selection.current.primary_id == source.id  # noqa: SLF001
    finally:
        reopened.close()


def test_desktop_shell_does_not_import_sqlite_or_storage_repositories() -> None:
    shell_root = Path(__file__).parents[2] / "apps" / "desktop" / "src" / "reconstellate_desktop"
    forbidden: list[tuple[str, str]] = []
    paths = (
        shell_root / "shell" / "main_window.py",
        shell_root / "shell" / "panels.py",
        shell_root / "main.py",
    )
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = tuple(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                names = (node.module or "",)
            else:
                continue
            for name in names:
                if name == "sqlite3" or name.startswith("reconstellate_storage.repositories"):
                    forbidden.append((path.name, name))
    assert forbidden == []
