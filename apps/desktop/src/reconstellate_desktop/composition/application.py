"""Explicit application composition for production and test desktop shells."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtWidgets import QApplication
from reconstellate_domains.archaeology import POTTERY_PROFILE_DRAWING_TOLERANCE_MM
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.accepted_profile_workflow import AcceptedProfileWorkflowService
from reconstellate_services.attempt_recovery import AttemptRecoveryService
from reconstellate_services.combined_profile_workflow import CombinedProfileWorkflowService
from reconstellate_services.library_sources import ReferenceProfileImportService
from reconstellate_services.operation_lifecycle import (
    OperationClosePolicy,
    OperationLoss,
    OperationStopRule,
)
from reconstellate_services.profile_descriptor_backend import BoundingBoxOutlineDescriptorBackend
from reconstellate_services.profile_fitting import (
    CandidateFitService,
    ProfileFittingService,
)
from reconstellate_services.profile_fitting_backend import (
    CalibratedPolylineIntervalFittingBackend,
)
from reconstellate_services.profile_retrieval import CandidateSearchService, ProfileRetrievalService
from reconstellate_services.reference_corpus import (
    ProfileDescriptorService,
    ProfileIndexService,
    ReferenceCorpusService,
)
from reconstellate_services.source_workspace import SourcePageWorkspaceService
from reconstellate_storage.project_bootstrap import ProjectBootstrapper
from reconstellate_storage.repositories import (
    SQLiteCombinedProfileMatchingRepository,
    SQLiteHypothesisRunRepository,
    SQLiteProfileLibraryRepository,
    SQLiteSourceDocumentRepository,
)

from reconstellate_desktop.background import BackgroundRunner, QtBackgroundRunner
from reconstellate_desktop.composition.raster_digitisation import OpenCVRasterDigitisationPort
from reconstellate_desktop.localization import tr
from reconstellate_desktop.matching_workspace import (
    PROFILE_FIT_KIND,
    PROFILE_RETRIEVAL_KIND,
    CandidateSearchWorkspace,
)
from reconstellate_desktop.profile_library_workspace import ProfileLibraryWorkspace
from reconstellate_desktop.profile_review_workspace import ProfileReviewWorkspace
from reconstellate_desktop.qt_source_adapters import qt_source_adapters
from reconstellate_desktop.shell.actions import ActionRegistry, create_default_action_registry
from reconstellate_desktop.shell.close_guard import ProjectCloseGuardDecider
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
from reconstellate_desktop.source_profile_workspace import (
    PAGE_RENDER_KIND,
    RASTER_DIGITISATION_KIND,
    SOURCE_INSPECTION_KIND,
    SourceProfileWorkspace,
)


def default_operation_close_policies() -> dict[str, OperationClosePolicy]:
    """Every job kind the composed workspaces launch, with the rule its service defines.

    None of these jobs keeps a checkpoint, so an application that stops the job leaves
    nothing to continue. Inspection, digitisation, a candidate search and an exact fit
    write their result once, at the end, and lose the whole attempt; a page rasterisation
    only rebuilds a view that is requested again and loses nothing.
    """

    return {
        SOURCE_INSPECTION_KIND: OperationClosePolicy(
            SOURCE_INSPECTION_KIND,
            OperationStopRule.END_WITHOUT_RESULT,
            OperationLoss.WHOLE_ATTEMPT,
        ),
        PAGE_RENDER_KIND: OperationClosePolicy(
            PAGE_RENDER_KIND, OperationStopRule.END_WITHOUT_RESULT, OperationLoss.NOTHING
        ),
        RASTER_DIGITISATION_KIND: OperationClosePolicy(
            RASTER_DIGITISATION_KIND,
            OperationStopRule.END_WITHOUT_RESULT,
            OperationLoss.WHOLE_ATTEMPT,
        ),
        PROFILE_RETRIEVAL_KIND: OperationClosePolicy(
            PROFILE_RETRIEVAL_KIND,
            OperationStopRule.END_WITHOUT_RESULT,
            OperationLoss.WHOLE_ATTEMPT,
        ),
        PROFILE_FIT_KIND: OperationClosePolicy(
            PROFILE_FIT_KIND,
            OperationStopRule.END_WITHOUT_RESULT,
            OperationLoss.WHOLE_ATTEMPT,
        ),
    }


@dataclass(slots=True)
class ApplicationComposition:
    session_factory: ProjectSessionFactory
    selection: SelectionStore
    actions: ActionRegistry
    workspaces: WorkspaceRegistry
    background: BackgroundRunner
    preferences: UiPreferences
    close_decider: WorkspaceCloseDecider | None = None
    close_guard_decider: ProjectCloseGuardDecider | None = None
    operation_close_policies: Mapping[str, OperationClosePolicy] = field(
        default_factory=default_operation_close_policies
    )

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
        # Profile matching shares the project connection: fitting, retrieval and the
        # combined workflow write their attempts next to the library they read.
        matching_repository = SQLiteCombinedProfileMatchingRepository(connection)
        retrieval = ProfileRetrievalService(
            matching_repository, ReferenceCorpusService(library_repository)
        )
        # One fitting service serves the workspace and the reopen pass alike.
        fitting = ProfileFittingService(
            matching_repository, CalibratedPolylineIntervalFittingBackend()
        )
        index = ProfileIndexService(
            library_repository,
            ProfileDescriptorService(library_repository),
            BoundingBoxOutlineDescriptorBackend(),
        )
        return ProjectServiceBundle(
            source_pages,
            profile_library,
            source_repository,
            AcceptedProfileWorkflowService(source_repository, profile_library),
            OpenCVRasterDigitisationPort(source_repository),
            attempt_recovery=AttemptRecoveryService(
                fitting=fitting,
                retrieval=retrieval,
                combined=CombinedProfileWorkflowService(matching_repository),
                runs=SQLiteHypothesisRunRepository(connection),
            ),
            profile_retrieval=retrieval,
            profile_index=index,
            candidate_search=CandidateSearchService(retrieval, index),
            profile_fitting=fitting,
            # The tolerance of a published pottery drawing belongs to the domain pack.
            candidate_fit=CandidateFitService(
                fitting, residual_tolerance_mm=POTTERY_PROFILE_DRAWING_TOLERANCE_MM
            ),
            reference_imports=ReferenceProfileImportService(library_repository),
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
        return WidgetWorkspaceController(
            ProfileLibraryWorkspace(
                context.services.profile_library, context.services.reference_imports
            )
        )

    def matching_factory(context: WorkspaceContext) -> WorkspaceController:
        retrieval = context.services.profile_retrieval
        index = context.services.profile_index
        search = context.services.candidate_search
        fitting = context.services.profile_fitting
        fit = context.services.candidate_fit
        if (
            retrieval is None
            or index is None
            or search is None
            or fitting is None
            or fit is None
        ):
            return unavailable_workspace(
                tr("shell.workspaces.matching_services_are_unavailable")
            )
        return WidgetWorkspaceController(
            CandidateSearchWorkspace(
                context.services.profile_library,
                search,
                retrieval,
                fit,
                fitting,
                index,
                background,
            )
        )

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
            matching_factory,
            (SelectionKind.PROFILE,),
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
