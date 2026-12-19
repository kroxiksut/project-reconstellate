"""Desktop shell orchestration without domain, SQL or numerical logic."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QGuiApplication, QMoveEvent, QResizeEvent
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QToolBar,
    QWidget,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.sources import ExternalSource
from reconstellate_services.operation_lifecycle import (
    ProjectCloseChoice,
    plan_project_close,
    project_recovery,
)

from reconstellate_desktop.localization import tr
from reconstellate_desktop.shell.actions import ActionContext
from reconstellate_desktop.shell.close_guard import (
    ProjectCloseGuardDialog,
    ProjectCloseGuardPresentation,
    present_project_close,
)
from reconstellate_desktop.shell.config import (
    INSPECTOR_OBJECT_NAME,
    JOB_STATUS_OBJECT_NAME,
    MAIN_TOOLBAR_OBJECT_NAME,
    NAVIGATOR_OBJECT_NAME,
    OPERATIONS_OBJECT_NAME,
    PROJECT_STATUS_OBJECT_NAME,
    SELECTION_STATUS_OBJECT_NAME,
    WINDOW_OBJECT_NAME,
    WINDOW_SIZE,
    WINDOW_TITLE,
    WORKSPACE_HOST_OBJECT_NAME,
    WORKSPACE_STATUS_OBJECT_NAME,
)
from reconstellate_desktop.shell.notifications import ErrorPresenter, NotificationSurface
from reconstellate_desktop.shell.panels import (
    InspectorHost,
    NavigatorItemPresentation,
    OperationPresentation,
    OperationsResultsPanel,
    ProjectNavigator,
    ResultPresentation,
    build_source_navigator_items,
)
from reconstellate_desktop.shell.preferences import RecentProject
from reconstellate_desktop.shell.project_session import (
    ProjectSession,
    ProjectSessionState,
    ProjectSummary,
)
from reconstellate_desktop.shell.recovery_queue import present_recovery
from reconstellate_desktop.shell.selection import SelectionContext, SelectionKind
from reconstellate_desktop.shell.source_presentation import source_dialog_filter
from reconstellate_desktop.shell.workspaces import (
    EntityChangeViewPort,
    EntityRefreshViewPort,
    NavigationRequestViewPort,
    OperationQueueViewPort,
    ProfileLibraryViewPort,
    SourceWorkspaceViewPort,
    WorkspaceCloseDecision,
    WorkspaceCloseReason,
    WorkspaceCloseRequest,
    WorkspaceContext,
    WorkspaceHost,
    WorkspaceStateViewPort,
)

if TYPE_CHECKING:
    from reconstellate_desktop.composition.application import ApplicationComposition


class ReconstellateMainWindow(QMainWindow):
    """Coordinate shell components and delegate all project work to services."""

    def __init__(self, composition: ApplicationComposition | None = None) -> None:
        super().__init__()
        if composition is None:
            from reconstellate_desktop.composition.application import ApplicationComposition

            composition = ApplicationComposition.create_default()
        self._composition = composition
        self._session: ProjectSession | None = None
        self._source_widget: SourceWorkspaceViewPort | None = None
        self._library_widget: ProfileLibraryViewPort | None = None
        self._navigation_views: set[int] = set()
        self._entity_change_views: set[int] = set()
        self._entity_refresh_views: dict[int, EntityRefreshViewPort] = {}
        self._restored_workspace_views: set[int] = set()
        self._library_views: set[int] = set()
        self._operation_queue_views: dict[int, OperationQueueViewPort] = {}
        self._active_job_ids: set[str] = set()
        self._tearing_down_project = False
        self._error_presenter = ErrorPresenter()
        self._docks: dict[str, QDockWidget] = {}
        self._menus: dict[str, QMenu] = {}
        self._preferences_ready = False
        self._preferences_timer = QTimer(self)
        self._preferences_timer.setSingleShot(True)
        self._preferences_timer.setInterval(350)
        self._preferences_timer.timeout.connect(self._save_window_preferences)
        self.setObjectName(WINDOW_OBJECT_NAME)
        self.setWindowTitle(WINDOW_TITLE)
        self.resize(*WINDOW_SIZE)

        self._workspace_host = WorkspaceHost(composition.workspaces, self)
        self._workspace_host.setObjectName(WORKSPACE_HOST_OBJECT_NAME)
        self.setCentralWidget(self._workspace_host)
        self._navigator = ProjectNavigator(self)
        self._inspector = InspectorHost(
            self,
            action_text=lambda action_id: composition.actions.get(action_id).text,
        )
        self._operations = OperationsResultsPanel(self)
        self._create_docks()
        self._create_status_bar()
        self._create_actions()
        self._default_window_state = self.saveState()
        self._navigator.entity_selected.connect(self._select_entity)
        self._navigator.entity_activated.connect(self._open_entity)
        self._inspector.action_requested.connect(self._invoke_action)
        self._operations.operation_action_requested.connect(self._operation_action_requested)
        self._operations.result_action_requested.connect(self._result_action_requested)
        self._unsubscribe_selection = composition.selection.subscribe(self._selection_changed)
        self._set_no_project_state()
        self._restore_window_preferences()
        self._preferences_ready = True

    @property
    def project_summary(self) -> ProjectSummary | None:
        return None if self._session is None else self._session.summary

    @property
    def active_workspace_id(self) -> str | None:
        return self._workspace_host.active_id

    @property
    def registered_source_count(self) -> int:
        if self._session is None:
            return 0
        return len(self._session.services.source_pages.list_sources())

    @property
    def available_workspace_ids(self) -> tuple[str, ...]:
        if self._session is None:
            return ()
        return tuple(
            item.id for item in self._composition.workspaces.available(self._session.capabilities)
        )

    def activate_workspace(self, workspace_id: str) -> None:
        self._activate_workspace(workspace_id)

    def create_project_at(self, root: Path, display_name: str) -> ProjectSummary:
        """Compatibility API retained while callers migrate to canonical actions."""

        candidate = self._composition.session_factory.create()
        summary = candidate.create_project(root, display_name)
        self._activate_session(candidate, summary)
        return summary

    def open_project_at(self, root: Path) -> ProjectSummary:
        candidate = self._composition.session_factory.create()
        summary = candidate.open_project(root)
        self._activate_session(candidate, summary)
        return summary

    def register_source_path(
        self, path: Path, selected_indexes: tuple[int, ...] | None = None
    ) -> None:
        widget = self._require_source_widget()
        source = widget.register_path(path, selected_indexes)
        if source is None:
            return
        self._refresh_sources()
        self._navigator.select_source(source.id)

    def close_project(self) -> bool:
        return self._close_project(WorkspaceCloseReason.CLOSE_PROJECT)

    def _close_project(self, reason: WorkspaceCloseReason) -> bool:
        if self._session is None:
            return True
        if not self._workspace_host.resolve_close(reason, self._decide_workspace_close):
            return False
        if not self._resolve_active_operations():
            return False
        self._save_project_view()
        self._cancel_all_operations()
        self._tearing_down_project = True
        self._composition.selection.bind_project(None)
        self._tearing_down_project = False
        self._workspace_host.bind_project(None)
        self._source_widget = None
        self._library_widget = None
        self._operation_queue_views.clear()
        self._navigator.clear_project()
        self._operations.clear_project()
        self._session.close()
        self._session = None
        self._set_no_project_state()
        return True

    def closeEvent(self, event: QCloseEvent) -> None:  # type: ignore[override]
        if not self._close_project(WorkspaceCloseReason.CLOSE_APPLICATION):
            event.ignore()
            return
        self._preferences_timer.stop()
        self._save_window_preferences()
        background = self._composition.background
        shutdown = getattr(background, "shutdown", None)
        if callable(shutdown):
            shutdown()
        self._unsubscribe_selection()
        super().closeEvent(event)

    def moveEvent(self, event: QMoveEvent) -> None:  # type: ignore[override]
        super().moveEvent(event)
        self._schedule_preferences_save()

    def resizeEvent(self, event: QResizeEvent) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._schedule_preferences_save()

    def _create_docks(self) -> None:
        navigator_dock = QDockWidget(tr("shell.main_window.project_navigator"), self)
        navigator_dock.setObjectName(NAVIGATOR_OBJECT_NAME)
        navigator_dock.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        navigator_dock.setMinimumWidth(220)
        navigator_dock.setWidget(self._navigator)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, navigator_dock)
        navigator_dock.visibilityChanged.connect(self._schedule_preferences_save)
        navigator_dock.dockLocationChanged.connect(self._schedule_preferences_save)
        self._docks["navigator"] = navigator_dock

        inspector_dock = QDockWidget(tr("shell.main_window.inspector"), self)
        inspector_dock.setObjectName(INSPECTOR_OBJECT_NAME)
        inspector_dock.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        inspector_dock.setMinimumWidth(260)
        inspector_dock.setWidget(self._inspector)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, inspector_dock)
        inspector_dock.visibilityChanged.connect(self._schedule_preferences_save)
        inspector_dock.dockLocationChanged.connect(self._schedule_preferences_save)
        self._docks["inspector"] = inspector_dock

        operations_dock = QDockWidget(tr("shell.main_window.operations_results"), self)
        operations_dock.setObjectName(OPERATIONS_OBJECT_NAME)
        operations_dock.setAllowedAreas(
            Qt.DockWidgetArea.BottomDockWidgetArea | Qt.DockWidgetArea.TopDockWidgetArea
        )
        operations_dock.setMinimumHeight(120)
        operations_dock.setWidget(self._operations)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, operations_dock)
        operations_dock.visibilityChanged.connect(self._schedule_preferences_save)
        operations_dock.dockLocationChanged.connect(self._schedule_preferences_save)
        self._docks["operations"] = operations_dock

    def _create_status_bar(self) -> None:
        self._project_status = QLabel(tr("shell.main_window.no_project"))
        self._workspace_status = QLabel(tr("shell.main_window.workspace_none"))
        self._selection_status = QLabel(tr("shell.main_window.selection_none"))
        self._job_status = QLabel(tr("shell.main_window.jobs_0"))
        self._project_status.setObjectName(PROJECT_STATUS_OBJECT_NAME)
        self._workspace_status.setObjectName(WORKSPACE_STATUS_OBJECT_NAME)
        self._selection_status.setObjectName(SELECTION_STATUS_OBJECT_NAME)
        self._job_status.setObjectName(JOB_STATUS_OBJECT_NAME)
        for widget in (
            self._project_status,
            self._workspace_status,
            self._selection_status,
            self._job_status,
        ):
            self.statusBar().addPermanentWidget(widget)

    def _create_actions(self) -> None:
        handlers = {
            "project.new": self._choose_project_location,
            "project.open": self._choose_existing_project,
            "project.close": self.close_project,
            "source.register": self._choose_source,
            "source.check": self._check_selected_source,
            "source.relink": self._relink_selected_source,
            "source.cancel-registration": self._cancel_source_registration,
            "view.reset-layout": self.reset_layout,
            "view.reset-workspace": lambda: self._workspace_host.invoke_active_command(
                "reset-view"
            ),
            "view.clear-filters": lambda: self._workspace_host.invoke_active_command(
                "clear-filters"
            ),
            "view.fit-page": lambda: self._workspace_host.invoke_active_command("fit-page"),
            "view.actual-size": lambda: self._workspace_host.invoke_active_command("actual-size"),
            "view.previous-view": lambda: self._workspace_host.invoke_active_command(
                "previous-view"
            ),
            "view.previous-region": lambda: self._workspace_host.invoke_active_command(
                "previous-region"
            ),
            "view.next-region": lambda: self._workspace_host.invoke_active_command("next-region"),
        }
        menu_labels = {
            "Project": tr("shell.main_window.menu_project"),
            "Edit": tr("shell.main_window.menu_edit"),
            "Data": tr("shell.main_window.menu_data"),
            "View": tr("shell.main_window.menu_view"),
            "Workspace": tr("shell.main_window.menu_workspace"),
            "Tools": tr("shell.main_window.menu_tools"),
            "Help": tr("shell.main_window.menu_help"),
        }
        for name, label in menu_labels.items():
            menu = self.menuBar().addMenu(label)
            menu.setObjectName(f"menu.{name.casefold()}")
            self._menus[name] = menu
        self._recent_menu = self._menus["Project"].addMenu(tr("shell.main_window.open_recent"))
        self._recent_menu.setObjectName("menu.project.recent")
        toolbar = QToolBar(tr("shell.main_window.main"), self)
        toolbar.setObjectName(MAIN_TOOLBAR_OBJECT_NAME)
        self.addToolBar(toolbar)
        self._qt_actions: dict[str, QAction] = {}
        for descriptor in self._composition.actions.list():
            handler = handlers[descriptor.id]
            self._composition.actions.bind(descriptor.id, handler)
            action = QAction(descriptor.text, self)
            action.setObjectName(descriptor.id)
            action.setCheckable(descriptor.checkable)
            if descriptor.shortcut:
                action.setShortcut(descriptor.shortcut)
                action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            action.triggered.connect(
                lambda _checked=False, action_id=descriptor.id: self._invoke_action(action_id)
            )
            if descriptor.in_menu:
                self._menus[descriptor.menu].addAction(action)
            if descriptor.toolbar:
                toolbar.addAction(action)
            self._qt_actions[descriptor.id] = action
        for descriptor in self._composition.workspaces.list():
            action = self._menus["Workspace"].addAction(descriptor.title)
            action.setObjectName(f"workspace.{descriptor.id}")
            action.triggered.connect(
                lambda _checked=False, workspace_id=descriptor.id: self._activate_workspace(
                    workspace_id
                )
            )
        self._menus["View"].addSeparator()
        for panel_id, dock in self._docks.items():
            action = dock.toggleViewAction()
            action.setObjectName(f"view.panel.{panel_id}")
            self._menus["View"].addAction(action)
        self._rebuild_recent_menu()
        self._update_action_state()

    def _invoke_action(self, action_id: str) -> None:
        try:
            self._composition.actions.invoke(
                action_id,
                self._command_context(),
            )
        except (OSError, RuntimeError, ValueError) as error:
            self._show_error(tr("shell.main_window.action_could_not_be_completed"), error)

    def _activate_session(self, candidate: ProjectSession, summary: ProjectSummary) -> None:
        if self._session is not None and not self._workspace_host.resolve_close(
            WorkspaceCloseReason.SWITCH_PROJECT,
            self._decide_workspace_close,
        ):
            candidate.close()
            raise RuntimeError("Current workspace has unsaved changes")
        if not self._resolve_active_operations():
            candidate.close()
            raise RuntimeError("Current workspace has active operations")
        previous = self._session
        if previous is not None:
            self._save_project_view()
            self._cancel_all_operations()
        self._tearing_down_project = True
        self._composition.selection.bind_project(summary.project_id)
        self._tearing_down_project = False
        if previous is not None:
            self._workspace_host.bind_project(None)
            previous.close()
            # The queue belongs to the project: the next one lists only its own rows, and
            # its recovery rows are presented below.
            self._operations.clear_project()
        self._session = candidate
        token = candidate.token
        if token is None:
            raise RuntimeError("Open project session has no token")
        context = WorkspaceContext(
            summary,
            token,
            candidate.services,
            self._composition.selection,
        )
        self._workspace_host.bind_project(context)
        self._navigation_views.clear()
        self._entity_change_views.clear()
        self._entity_refresh_views.clear()
        self._restored_workspace_views.clear()
        self._library_views.clear()
        self._operation_queue_views.clear()
        view = self._composition.preferences.project_view(str(summary.project_id))
        available_ids = {
            item.id for item in self._composition.workspaces.available(candidate.capabilities)
        }
        preferred = view.last_workspace_id or self._composition.preferences.last_workspace_id
        workspace_id = (
            preferred
            if preferred in available_ids
            else self._composition.workspaces.default(candidate.capabilities).id
        )
        self._activate_workspace(workspace_id)
        self._refresh_sources()
        self._project_status.setText(
            tr("shell.main_window.project_value0", value0=summary.display_name)
        )
        self._composition.preferences.add_recent(
            RecentProject(summary.display_name, str(summary.root), datetime.now(UTC))
        )
        self._restore_project_selection(view.last_selection)
        self._rebuild_recent_menu()
        self._save_preferences_best_effort()
        self._update_action_state()
        self._present_recovery(candidate.recovery_report)

    def _activate_workspace(self, workspace_id: str) -> None:
        if self._session is None:
            return
        if self._workspace_host.active_id not in {
            None,
            workspace_id,
        } and not self._workspace_host.resolve_close(
            WorkspaceCloseReason.SWITCH_WORKSPACE,
            self._decide_workspace_close,
            active_only=True,
        ):
            return
        controller = self._workspace_host.activate(workspace_id)
        self._wire_workspace_root(workspace_id, controller.root_widget)

    def _wire_workspace_root(self, workspace_id: str, root: QWidget) -> None:
        root_identity = id(root)
        summary = self.project_summary
        if (
            summary is not None
            and isinstance(root, WorkspaceStateViewPort)
            and root_identity not in self._restored_workspace_views
        ):
            view = self._composition.preferences.project_view(str(summary.project_id))
            settings = (view.workspace_settings or {}).get(workspace_id, {})
            root.restore_workspace_state(settings)
            self._restored_workspace_views.add(root_identity)
        if (
            isinstance(root, NavigationRequestViewPort)
            and root_identity not in self._navigation_views
        ):
            root.connect_navigation_requested(self._select_entity)
            self._navigation_views.add(root_identity)
        if (
            isinstance(root, EntityChangeViewPort)
            and root_identity not in self._entity_change_views
        ):
            root.connect_entities_changed(self._refresh_project_entities)
            self._entity_change_views.add(root_identity)
        if isinstance(root, EntityRefreshViewPort):
            self._entity_refresh_views[root_identity] = root
        if isinstance(root, SourceWorkspaceViewPort):
            self._source_widget = root
        elif isinstance(root, ProfileLibraryViewPort):
            self._library_widget = root
            if root_identity not in self._library_views:
                root.connect_evidence_requested(self._reveal_library_evidence)
                self._library_views.add(root_identity)
            root.refresh()
        if isinstance(root, OperationQueueViewPort):
            # One subscription per workspace root: it is wired again on every activation.
            if root_identity not in self._operation_queue_views:
                root.connect_operation_changed(self._operations.upsert_operation)
            self._operation_queue_views[root_identity] = root
        self._workspace_status.setText(
            tr("shell.main_window.workspace_value0", value0=workspace_id)
        )
        self._composition.preferences.last_workspace_id = workspace_id
        summary = self.project_summary
        if summary is not None and not self._tearing_down_project:
            self._composition.preferences.project_view(
                str(summary.project_id)
            ).last_workspace_id = workspace_id
        self._update_action_state()

    def _select_source(self, source_id: EntityId) -> None:
        self._select_entity(SelectionKind.SOURCE, source_id)

    def _select_entity(self, kind: SelectionKind, entity_id: EntityId) -> None:
        summary = self.project_summary
        if summary is None:
            return
        previous = self._composition.selection.current
        context = SelectionContext(
            summary.project_id,
            kind,
            (entity_id,),
            entity_id,
            "navigator",
        )
        self._composition.selection.select(context)
        try:
            workspace_id = self._workspace_host.route_selection(context)
        except (OSError, RuntimeError, ValueError) as error:
            self._composition.selection.restore(previous)
            self._show_error(tr("shell.main_window.selection_could_not_be_opened"), error)
            return
        root = self._workspace_host.active_root_widget
        if root is not None:
            self._wire_workspace_root(workspace_id, root)

    def _open_entity(self, kind: SelectionKind, entity_id: EntityId) -> None:
        self._select_entity(kind, entity_id)

    def _open_source(self, source_id: EntityId) -> None:
        self._select_source(source_id)
        widget = self._require_source_widget()
        try:
            widget.open_source(source_id)
        except (OSError, ValueError) as error:
            self._show_error(tr("shell.main_window.source_could_not_be_opened"), error)

    def _selection_changed(self, selection: SelectionContext | None) -> None:
        if selection is not None and self._navigator.has_entity(
            selection.kind, selection.primary_id
        ):
            self._navigator.select_entity(
                selection.kind,
                selection.primary_id,
                publish=False,
            )
        source = (
            self._find_source(selection.primary_id)
            if selection is not None and selection.kind is SelectionKind.SOURCE
            else None
        )
        if source is None:
            self._inspector.show_selection(selection)
        else:
            self._inspector.show_source(source)
        self._selection_status.setText(
            tr("shell.main_window.selection_none")
            if selection is None
            else tr(
                "shell.main_window.selection_value0_value1",
                value0=selection.kind.value,
                value1=selection.primary_id,
            )
        )
        summary = self.project_summary
        if summary is not None and not self._tearing_down_project:
            view = self._composition.preferences.project_view(str(summary.project_id))
            view.last_selection = (
                None
                if selection is None
                else {"kind": selection.kind.value, "entity_id": str(selection.primary_id)}
            )
        self._update_action_state()

    def _refresh_sources(self) -> None:
        if self._session is None:
            self._navigator.clear_project()
            return
        self._apply_source_navigator_items(
            build_source_navigator_items(self._session.services.source_pages)
        )

    def _apply_source_navigator_items(self, items: tuple[NavigatorItemPresentation, ...]) -> None:
        selected = self._composition.selection.current
        self._navigator.set_items(items)
        if selected is not None:
            if self._navigator.has_entity(selected.kind, selected.primary_id):
                self._navigator.select_entity(selected.kind, selected.primary_id, publish=False)
            elif selected.kind in {
                SelectionKind.SOURCE,
                SelectionKind.PAGE,
                SelectionKind.REGION,
                SelectionKind.AXIS,
                SelectionKind.CALIBRATION,
                SelectionKind.CANDIDATE,
            }:
                self._composition.selection.clear()

    def _refresh_project_entities(self) -> None:
        if self._session is None:
            self._navigator.clear_project()
            return
        try:
            navigator_items = build_source_navigator_items(self._session.services.source_pages)
            for view in tuple(self._entity_refresh_views.values()):
                view.refresh_entities()
            if self._library_widget is not None:
                self._library_widget.refresh()
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self._navigator.clear_project()
            self._composition.selection.clear()
            self._workspace_host.setEnabled(False)
            self._workspace_host.setToolTip(
                tr("shell.main_window.project_views_are_unavailable_until_a_successful_refresh")
            )
            self._show_error(tr("shell.main_window.project_views_could_not_be_refreshed"), error)
            return
        self._apply_source_navigator_items(navigator_items)
        self._workspace_host.setEnabled(True)
        self._workspace_host.setToolTip("")

    def _require_source_widget(self) -> SourceWorkspaceViewPort:
        if self._session is None:
            raise RuntimeError("Open or create a project before using sources")
        if self._source_widget is None:
            self._activate_workspace("source-profile")
        if self._source_widget is None:
            raise RuntimeError("Source Profile workspace is unavailable")
        return self._source_widget

    def _choose_project_location(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self, tr("shell.main_window.choose_an_empty_project_folder")
        )
        if not directory:
            return
        name, accepted = QInputDialog.getText(
            self, tr("shell.main_window.project_name"), tr("shell.main_window.project_name_2")
        )
        if not accepted:
            return
        self.create_project_at(Path(directory), name)

    def _choose_existing_project(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self, tr("shell.main_window.choose_a_project_folder")
        )
        if directory:
            self.open_project_at(Path(directory))

    def _choose_source(self) -> None:
        if self._session is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("shell.main_window.register_an_external_source"),
            filter=source_dialog_filter(self._session.capabilities.raster_media_types),
        )
        if not path:
            return
        widget = self._require_source_widget()
        self._active_job_ids.add("source-registration")
        self._operations.upsert_operation(
            OperationPresentation(
                "source-registration",
                tr("shell.main_window.inspect_value0", value0=Path(path).name),
                tr("shell.main_window.running"),
                ("cancel",),
            )
        )
        self._update_action_state()
        widget.register_path_async(
            Path(path),
            lambda source: self._finish_source_registration(source),
            self._fail_source_registration,
        )

    def _finish_source_registration(self, source: ExternalSource | None) -> None:
        self._active_job_ids.discard("source-registration")
        status = (
            tr("shell.main_window.cancelled")
            if source is None
            else tr("shell.main_window.completed")
        )
        self._operations.upsert_operation(
            OperationPresentation(
                "source-registration",
                tr("shell.main_window.register_external_source"),
                status,
            )
        )
        if source is not None:
            self._registered_source(source.id)
            self._operations.upsert_result(
                ResultPresentation(
                    f"source:{source.id}",
                    tr("shell.main_window.registered_source_value0", value0=Path(source.path).name),
                    tr("shell.main_window.persisted"),
                    ("open",),
                )
            )
            self.statusBar().showMessage(
                tr("shell.main_window.source_registered_as_an_external_reference_the_file"), 8000
            )
        self._update_action_state()

    def _fail_source_registration(self, error: Exception) -> None:
        self._active_job_ids.discard("source-registration")
        self._operations.upsert_operation(
            OperationPresentation(
                "source-registration",
                tr("shell.main_window.register_external_source"),
                tr("shell.main_window.failed"),
            )
        )
        self._show_error(tr("shell.main_window.source_registration_failed"), error)
        self._update_action_state()

    def _cancel_source_registration(self) -> None:
        if "source-registration" not in self._active_job_ids:
            return
        self._require_source_widget().cancel_source_inspection()
        self._active_job_ids.discard("source-registration")
        self._operations.upsert_operation(
            OperationPresentation(
                "source-registration",
                tr("shell.main_window.register_external_source"),
                tr("shell.main_window.cancellation_requested"),
            )
        )
        self._update_action_state()

    def _operation_action_requested(self, operation_id: str, action_id: str) -> None:
        if operation_id == "source-registration" and action_id == "cancel":
            self._cancel_source_registration()
            return
        if action_id == "cancel" and any(
            view.cancel_operation(operation_id)
            for view in self._operation_queue_views.values()
        ):
            return
        raise ValueError(f"Unsupported operation action: {operation_id}/{action_id}")

    def _result_action_requested(self, result_id: str, action_id: str) -> None:
        if result_id.startswith("source:") and action_id == "open":
            self._open_source(EntityId(result_id.removeprefix("source:")))
            return
        raise ValueError(f"Unsupported result action: {result_id}/{action_id}")

    def _registered_source(self, source_id: EntityId) -> None:
        self._refresh_sources()
        self._navigator.select_source(source_id)

    def _selected_source_id(self) -> EntityId | None:
        selection = self._composition.selection.current
        return (
            selection.primary_id
            if selection is not None and selection.kind is SelectionKind.SOURCE
            else None
        )

    def _check_selected_source(self) -> None:
        source_id = self._selected_source_id()
        if source_id is None:
            return
        try:
            checked = self._require_source_widget().check_source(source_id)
            self._refresh_sources()
            self._navigator.select_source(source_id)
            self._inspector.show_source(checked)
            self.statusBar().showMessage(
                tr("shell.main_window.source_check_value0", value0=checked.availability.value), 7000
            )
        except (OSError, RuntimeError, ValueError) as error:
            self._show_error(
                tr("shell.main_window.source_check_failed"), error, affected_entity=str(source_id)
            )

    def _relink_selected_source(self) -> None:
        if self._selected_source_id() is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, tr("shell.main_window.relink_external_source"))
        if not path:
            return
        try:
            source_id = self._selected_source_id()
            if source_id is None:
                return
            relinked = self._require_source_widget().relink_source(source_id, Path(path))
            self._refresh_sources()
            self._navigator.select_source(source_id)
            self._inspector.show_source(relinked)
            self.statusBar().showMessage(
                tr("shell.main_window.source_relinked_without_changing_derived_evidence"), 7000
            )
        except (OSError, ValueError) as error:
            self._show_error(
                tr("shell.main_window.source_relink_failed"), error, affected_entity=str(source_id)
            )

    def _reveal_library_evidence(self, source_id: EntityId, evidence_id: EntityId) -> None:
        self._activate_workspace("source-profile")
        self._navigator.select_source(source_id)
        self.statusBar().showMessage(
            tr("shell.main_window.evidence_value0", value0=evidence_id), 5000
        )

    def _set_no_project_state(self) -> None:
        self._project_status.setText(tr("shell.main_window.no_project"))
        self._workspace_status.setText(tr("shell.main_window.workspace_none"))
        self._selection_status.setText(tr("shell.main_window.selection_none"))
        self._inspector.show_no_project()
        self._update_action_state()

    def _update_action_state(self) -> None:
        self._job_status.setText(
            tr("shell.main_window.jobs_value0", value0=len(self._active_job_ids))
        )
        context = self._command_context()
        for descriptor in self._composition.actions.list():
            state = self._composition.actions.state(descriptor.id, context)
            action = self._qt_actions[descriptor.id]
            action.setEnabled(state.enabled)
            action.setVisible(state.visible)
            action.setChecked(state.checked)
            action.setToolTip(state.reason or descriptor.text)
            action.setStatusTip(state.reason or descriptor.text)

    def _command_context(self) -> ActionContext:
        project_open = self._session is not None and self._session.state is ProjectSessionState.OPEN
        capabilities: set[str] = set()
        if project_open and self._session is not None:
            project_capabilities = self._session.capabilities
            if project_capabilities.source_workspace:
                capabilities.add("source_workspace")
            if project_capabilities.profile_library:
                capabilities.add("profile_library")
        selection = self._composition.selection.current
        return ActionContext(
            project_open=project_open,
            capabilities=frozenset(capabilities),
            selection_kind=None if selection is None else selection.kind.value,
            active_workspace_id=self.active_workspace_id,
            active_job_ids=frozenset(self._active_job_ids),
            dirty=not self._workspace_host.can_close(),
            workspace_commands=self._workspace_host.active_command_ids,
        )

    def _show_error(
        self, title: str, error: Exception, *, affected_entity: str | None = None
    ) -> None:
        presentation = self._error_presenter.present(title, error, affected_entity=affected_entity)
        affected = f" · entity {affected_entity}" if affected_entity else ""
        self._operations.add_warning_with_details(
            f"{presentation.title}{affected} · {presentation.recovery}",
            critical=presentation.surface is NotificationSurface.MODAL,
            technical_details=presentation.technical_details,
            diagnostic_id=presentation.diagnostic_id,
        )
        self.statusBar().showMessage(
            tr(
                "shell.main_window.value0_value1",
                value0=presentation.title,
                value1=presentation.recovery,
            ),
            10000,
        )
        if presentation.surface is NotificationSurface.MODAL and self.isVisible():
            QMessageBox.critical(
                self,
                WINDOW_TITLE,
                tr(
                    "shell.main_window.value0_value1_value2",
                    value0=presentation.message,
                    value1=presentation.recovery,
                    value2=presentation.technical_details,
                ),
            )

    def _restore_window_preferences(self) -> None:
        preferences = self._composition.preferences
        if preferences.window_geometry:
            restored = self.restoreGeometry(
                QByteArray.fromBase64(preferences.window_geometry.encode("ascii"))
            )
            if not restored or not self._has_visible_window_area():
                self._reset_window_geometry()
        if preferences.window_state:
            restored = self.restoreState(
                QByteArray.fromBase64(preferences.window_state.encode("ascii"))
            )
            if not restored:
                self.restoreState(self._default_window_state)

    def _save_window_preferences(self) -> None:
        preferences = self._composition.preferences
        preferences.window_geometry = bytes(self.saveGeometry().toBase64().data()).decode("ascii")
        preferences.window_state = bytes(self.saveState().toBase64().data()).decode("ascii")
        self._save_preferences_best_effort()

    def _schedule_preferences_save(self, *_args: object) -> None:
        if self._preferences_ready:
            self._preferences_timer.start()

    def reset_layout(self) -> None:
        self.restoreState(self._default_window_state)
        for dock in self._docks.values():
            dock.setVisible(True)
        self._reset_window_geometry()

    def _reset_window_geometry(self) -> None:
        self.resize(*WINDOW_SIZE)
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.move(
                available.x() + max((available.width() - self.width()) // 2, 0),
                available.y() + max((available.height() - self.height()) // 2, 0),
            )

    def _has_visible_window_area(self) -> bool:
        geometry = self.frameGeometry()
        return any(
            geometry.intersected(screen.availableGeometry()).width() >= 80
            and geometry.intersected(screen.availableGeometry()).height() >= 80
            for screen in QGuiApplication.screens()
        )

    def _find_source(self, source_id: EntityId) -> ExternalSource | None:
        if self._session is None:
            return None
        return next(
            (
                source
                for source in self._session.services.source_pages.list_sources()
                if source.id == source_id
            ),
            None,
        )

    def _restore_project_selection(self, saved: dict[str, str] | None) -> None:
        if saved is None:
            return
        try:
            kind = SelectionKind(saved.get("kind", ""))
            entity_id = EntityId(saved.get("entity_id", ""))
        except (TypeError, ValueError):
            return
        summary = self.project_summary
        if summary is None:
            return
        view = self._composition.preferences.project_view(str(summary.project_id))
        if not self._navigator.has_entity(kind, entity_id):
            view.last_selection = None
            return
        context = SelectionContext(
            summary.project_id,
            kind,
            (entity_id,),
            entity_id,
            "restore",
        )
        try:
            self._composition.selection.select(context)
            self._workspace_host.apply_active_selection(context)
        except (OSError, RuntimeError, ValueError) as error:
            self._composition.selection.clear()
            view.last_selection = None
            self._operations.add_warning_with_details(
                "Saved selection could not be restored; opened a safe workspace state.",
                technical_details=f"{type(error).__name__}: {error}",
            )
            return
        workspace_id = self._workspace_host.active_id
        root = self._workspace_host.active_root_widget
        if workspace_id is not None and root is not None:
            self._wire_workspace_root(workspace_id, root)
        self._navigator.select_entity(kind, entity_id, publish=False)

    def _save_project_view(self) -> None:
        summary = self.project_summary
        if summary is None:
            return
        view = self._composition.preferences.project_view(str(summary.project_id))
        view.last_workspace_id = self.active_workspace_id
        selection = self._composition.selection.current
        view.last_selection = (
            None
            if selection is None
            else {"kind": selection.kind.value, "entity_id": str(selection.primary_id)}
        )
        if isinstance(self._source_widget, WorkspaceStateViewPort):
            settings = dict(view.workspace_settings or {})
            settings["source-profile"] = self._source_widget.export_workspace_state()
            view.workspace_settings = settings
        active_id = self._workspace_host.active_id
        active_root = self._workspace_host.active_root_widget
        if active_id is not None and isinstance(active_root, WorkspaceStateViewPort):
            settings = dict(view.workspace_settings or {})
            settings[active_id] = active_root.export_workspace_state()
            view.workspace_settings = settings

    def _rebuild_recent_menu(self) -> None:
        self._recent_menu.clear()
        if not self._composition.preferences.recent_projects:
            empty = self._recent_menu.addAction(tr("shell.main_window.no_recent_projects"))
            empty.setEnabled(False)
            return
        for recent in self._composition.preferences.recent_projects:
            available = Path(recent.root).is_dir()
            submenu = self._recent_menu.addMenu(
                recent.display_name
                if available
                else tr("shell.main_window.value0_unavailable", value0=recent.display_name)
            )
            submenu.setToolTip(recent.root)
            open_action = submenu.addAction(tr("shell.main_window.open"))
            open_action.setEnabled(available)
            open_action.triggered.connect(
                lambda _checked=False, root=recent.root: self.open_project_at(Path(root))
            )
            locate_action = submenu.addAction(tr("shell.main_window.locate"))
            locate_action.triggered.connect(
                lambda _checked=False, root=recent.root: self._choose_recent_location(root)
            )
            remove_action = submenu.addAction(tr("shell.main_window.remove_from_recent"))
            remove_action.triggered.connect(
                lambda _checked=False, root=recent.root: self.remove_recent_project(root)
            )

    def remove_recent_project(self, root: str) -> None:
        self._composition.preferences.remove_recent(root)
        self._rebuild_recent_menu()
        self._save_preferences_best_effort()

    def locate_recent_project(self, old_root: str, new_root: Path) -> None:
        if not new_root.is_dir():
            raise ValueError(f"Located project folder does not exist: {new_root}")
        recent = next(
            (
                item
                for item in self._composition.preferences.recent_projects
                if item.root == old_root
            ),
            None,
        )
        if recent is None:
            return
        self._composition.preferences.remove_recent(old_root)
        self._composition.preferences.add_recent(
            RecentProject(recent.display_name, str(new_root.resolve()), datetime.now(UTC))
        )
        self._rebuild_recent_menu()
        self._save_preferences_best_effort()

    def _choose_recent_location(self, old_root: str) -> None:
        directory = QFileDialog.getExistingDirectory(
            self, tr("shell.main_window.locate_project_folder")
        )
        if directory:
            self.locate_recent_project(old_root, Path(directory))

    def _save_preferences_best_effort(self) -> None:
        try:
            self._composition.preferences.save()
        except OSError as error:
            self.statusBar().showMessage(
                tr("shell.main_window.ui_preferences_were_not_saved_value0", value0=error), 7000
            )

    def _decide_workspace_close(
        self,
        request: WorkspaceCloseRequest,
    ) -> WorkspaceCloseDecision:
        if self._composition.close_decider is not None:
            return self._composition.close_decider(request)
        if not self.isVisible():
            return WorkspaceCloseDecision.CANCEL
        buttons = QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel
        if request.can_save:
            buttons |= QMessageBox.StandardButton.Save
        selected = QMessageBox.warning(
            self,
            WINDOW_TITLE,
            tr(
                "shell.main_window.value0_workspace_value1",
                value0=request.message,
                value1=request.workspace_id,
            ),
            buttons,
            QMessageBox.StandardButton.Cancel,
        )
        if selected is QMessageBox.StandardButton.Save:
            return WorkspaceCloseDecision.SAVE
        if selected is QMessageBox.StandardButton.Discard:
            return WorkspaceCloseDecision.DISCARD
        return WorkspaceCloseDecision.CANCEL

    def _resolve_active_operations(self) -> bool:
        """Ask what closing loses; the project closes only after the choice to close."""

        operations = self._workspace_host.active_operations()
        if not operations:
            return True
        try:
            plan = plan_project_close(operations, self._composition.operation_close_policies)
        except ValueError as error:
            self._show_error(tr("shell.main_window.operation_close_policy_missing"), error)
            return False
        if not plan.lost_if_closed_now:
            # Closing still cancels such jobs in the teardown below; a job that loses
            # nothing gives the researcher nothing to decide.
            return True
        choice = self._decide_project_close(present_project_close(plan))
        if choice is ProjectCloseChoice.RETURN_TO_PROJECT:
            return False
        if choice is ProjectCloseChoice.STOP_THEN_CLOSE:
            # Offered only for a job that stops at stage boundaries; no composed job does,
            # and waiting for those boundaries needs a job coordinator.
            raise NotImplementedError("Waiting for stage boundaries requires a job coordinator")
        return True

    def _decide_project_close(
        self, presentation: ProjectCloseGuardPresentation
    ) -> ProjectCloseChoice:
        if self._composition.close_guard_decider is not None:
            return self._composition.close_guard_decider(presentation)
        if not self.isVisible():
            return ProjectCloseChoice.RETURN_TO_PROJECT
        dialog = ProjectCloseGuardDialog(presentation, self)
        dialog.exec()
        return dialog.choice()

    def _present_recovery(self, report) -> None:
        if report is None:
            return
        presented = present_recovery(project_recovery(report))
        for item in presented.interrupted:
            self._operations.upsert_operation(item)
        for message in presented.warnings:
            self._operations.add_warning(message)
        if presented.summary is not None:
            self.statusBar().showMessage(presented.summary, 8000)

    def _cancel_all_operations(self) -> None:
        if self._source_widget is not None:
            self._source_widget.teardown_project()
        for view in self._operation_queue_views.values():
            view.teardown_project()
        self._active_job_ids.clear()
