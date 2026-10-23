"""Explicit application composition for production and test desktop shells."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtWidgets import QApplication
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.accepted_profile_workflow import AcceptedProfileWorkflowService
from reconstellate_services.source_workspace import SourcePageWorkspaceService
from reconstellate_storage.project_bootstrap import ProjectBootstrapper
from reconstellate_storage.repositories import (
    SQLiteProfileLibraryRepository,
    SQLiteSourceDocumentRepository,
)

from reconstellate_desktop.background import BackgroundRunner, QtBackgroundRunner
from reconstellate_desktop.composition.raster_digitisation import OpenCVRasterDigitisationPort
from reconstellate_desktop.localization import tr
from reconstellate_desktop.profile_library_workspace import ProfileLibraryWorkspace
from reconstellate_desktop.profile_review_workspace import ProfileReviewWorkspace
from reconstellate_desktop.qt_source_adapters import qt_source_adapters
from reconstellate_desktop.shell.actions import ActionRegistry, create_default_action_registry
from reconstellate_desktop.shell.preferences import UiPreferences
from reconstellate_desktop.shell.project_session import (
    ProjectServiceBundle,
    ProjectSessionFactory,
)
from reconstellate_desktop.shell.selection import SelectionKind, SelectionStore
from reconstellate_desktop.shell.workspaces import (
    WidgetWorkspaceController,
    WorkspaceCloseDecider,
    WorkspaceContext,
    WorkspaceController,
    WorkspaceDescriptor,
    WorkspaceRegistry,
    unavailable_workspace,
)
from reconstellate_desktop.source_profile_workspace import SourceProfileWorkspace


@dataclass(slots=True)
class ApplicationComposition:
    session_factory: ProjectSessionFactory
    selection: SelectionStore
    actions: ActionRegistry
    workspaces: WorkspaceRegistry
    background: BackgroundRunner
    preferences: UiPreferences
    close_decider: WorkspaceCloseDecider | None = None

    @classmethod
    def create_default(cls, preferences_path: Path | None = None) -> ApplicationComposition:
        background = QtBackgroundRunner()
        registry = _workspace_registry(background)
        return cls(
            _project_session_factory(),
            SelectionStore(),
            create_default_action_registry(),
            registry,
            background,
            UiPreferences.load(preferences_path)
            if preferences_path is not None
            else UiPreferences(),
        )

    def create_main_window(self):
        from reconstellate_desktop.shell.main_window import ReconstellateMainWindow

        return ReconstellateMainWindow(self)


def create_application(arguments: list[str] | None = None) -> QApplication:
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        return instance
    return QApplication(arguments or [])


def _project_session_factory() -> ProjectSessionFactory:
    adapters = qt_source_adapters()

    def build_services(connection: sqlite3.Connection) -> ProjectServiceBundle:
        source_repository = SQLiteSourceDocumentRepository(connection)
        library_repository = SQLiteProfileLibraryRepository(connection)
        source_pages = SourcePageWorkspaceService(source_repository, adapters)
        profile_library = AcceptedProfileLibraryService(library_repository)
        return ProjectServiceBundle(
            source_pages,
            profile_library,
            source_repository,
            AcceptedProfileWorkflowService(source_repository, profile_library),
            OpenCVRasterDigitisationPort(source_repository),
        )

    return ProjectSessionFactory(ProjectBootstrapper(), build_services)


def _workspace_registry(background: BackgroundRunner) -> WorkspaceRegistry:
    registry = WorkspaceRegistry()

    def source_factory(context: WorkspaceContext) -> WidgetWorkspaceController:
        return WidgetWorkspaceController(
            SourceProfileWorkspace(
                context.services.source_pages,
                background_runner=background,
                selection_store=context.selection,
                digitisation_port=context.services.raster_digitisation,
                project_session_token=context.token,
            )
        )

    def library_factory(context: WorkspaceContext) -> WidgetWorkspaceController:
        return WidgetWorkspaceController(ProfileLibraryWorkspace(context.services.profile_library))

    def review_factory(context: WorkspaceContext) -> WorkspaceController:
        repository = context.services.profile_review_repository
        workflow = context.services.accepted_profile_workflow
        if repository is None or workflow is None:
            return unavailable_workspace(
                tr("shell.workspaces.profile_review_services_are_unavailable")
            )
        return WidgetWorkspaceController(
            ProfileReviewWorkspace(
                repository,
                accepted_workflow=workflow,
                library_service=context.services.profile_library,
                query_service=context.services.source_pages,
                selection_store=context.selection,
                project_session_token=context.token,
            )
        )

    registry.register(
        WorkspaceDescriptor(
            "source-profile",
            "shell.workspaces.source_profile",
            0,
            source_factory,
            (
                SelectionKind.SOURCE,
                SelectionKind.PAGE,
                SelectionKind.REGION,
                SelectionKind.AXIS,
                SelectionKind.CALIBRATION,
            ),
            "source_workspace",
        )
    )
    registry.register(
        WorkspaceDescriptor(
            "profile-review",
            "shell.workspaces.profile_review",
            5,
            review_factory,
            (SelectionKind.CANDIDATE,),
            "source_workspace",
        )
    )
    registry.register(
        WorkspaceDescriptor(
            "profile-library",
            "shell.workspaces.profile_library",
            10,
            library_factory,
            (SelectionKind.PROFILE, SelectionKind.COLLECTION),
            "profile_library",
        )
    )
    registry.register(
        WorkspaceDescriptor(
            "mesh",
            "shell.workspaces.mesh",
            20,
            lambda _context: unavailable_workspace(
                tr("shell.workspaces.mesh_is_not_connected")
            ),
            unavailable_message_key="shell.workspaces.mesh_is_not_available",
        )
    )
    registry.register(
        WorkspaceDescriptor(
            "matching",
            "shell.workspaces.matching",
            30,
            lambda _context: unavailable_workspace(
                tr("shell.workspaces.matching_is_not_connected")
            ),
            unavailable_message_key="shell.workspaces.matching_is_not_available",
        )
    )
    registry.register(
        WorkspaceDescriptor(
            "reconstruction",
            "shell.workspaces.reconstruction",
            40,
            lambda _context: unavailable_workspace(
                tr("shell.workspaces.reconstruction_is_not_connected")
            ),
            unavailable_message_key="shell.workspaces.reconstruction_is_not_available",
        )
    )
    registry.register(
        WorkspaceDescriptor(
            "benchmark",
            "shell.workspaces.benchmark",
            50,
            lambda _context: unavailable_workspace(
                tr("shell.workspaces.benchmark_is_not_connected")
            ),
            unavailable_message_key="shell.workspaces.benchmark_is_not_available",
        )
    )
    return registry
