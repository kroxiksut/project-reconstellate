"""Project-scoped resource ownership for the desktop adapter."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from reconstellate_core.identifiers import EntityId
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.accepted_profile_workflow import AcceptedProfileWorkflowService
from reconstellate_services.attempt_recovery import (
    AttemptRecoveryService,
    RecoveryReport,
)
from reconstellate_services.automatic_raster_digitisation import RasterDigitisationLaunchPort
from reconstellate_services.library_sources import ReferenceProfileImportService
from reconstellate_services.profile_fitting import (
    CandidateFitService,
    ProfileFittingService,
)
from reconstellate_services.profile_retrieval import CandidateSearchService, ProfileRetrievalService
from reconstellate_services.reference_corpus import ProfileIndexService
from reconstellate_services.repositories import ProfileReviewRepository
from reconstellate_services.source_workspace import SourcePageWorkspaceService


class ProjectSessionState(StrEnum):
    CLOSED = "closed"
    OPENING = "opening"
    OPEN = "open"
    CLOSING = "closing"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ProjectSummary:
    project_id: EntityId
    display_name: str
    root: Path


@dataclass(frozen=True, slots=True)
class ProjectCapabilities:
    source_workspace: bool
    profile_library: bool
    raster_media_types: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ProjectSessionToken:
    project_id: EntityId
    generation: int


@dataclass(frozen=True, slots=True)
class ProjectServiceBundle:
    source_pages: SourcePageWorkspaceService
    profile_library: AcceptedProfileLibraryService
    profile_review_repository: ProfileReviewRepository | None = None
    accepted_profile_workflow: AcceptedProfileWorkflowService | None = None
    raster_digitisation: RasterDigitisationLaunchPort | None = None
    attempt_recovery: AttemptRecoveryService | None = None
    profile_retrieval: ProfileRetrievalService | None = None
    profile_index: ProfileIndexService | None = None
    candidate_search: CandidateSearchService | None = None
    profile_fitting: ProfileFittingService | None = None
    candidate_fit: CandidateFitService | None = None
    reference_imports: ReferenceProfileImportService | None = None


class ProjectManifestPort(Protocol):
    @property
    def project_id(self) -> EntityId: ...

    @property
    def display_name(self) -> str: ...


class ProjectDatabasePort(Protocol):
    def connect(self) -> sqlite3.Connection: ...


class OpenProjectPort(Protocol):
    @property
    def root(self) -> Path: ...

    @property
    def manifest(self) -> ProjectManifestPort: ...

    @property
    def database(self) -> ProjectDatabasePort: ...


class ProjectBootstrapperPort(Protocol):
    def create(self, root: Path, display_name: str) -> OpenProjectPort: ...

    def open(self, root: Path) -> OpenProjectPort: ...


BundleBuilder = Callable[[sqlite3.Connection], ProjectServiceBundle]


class ProjectSession:
    """Own exactly one project connection and its project-scoped services."""

    def __init__(
        self,
        bootstrapper: ProjectBootstrapperPort,
        bundle_builder: BundleBuilder,
    ) -> None:
        self._bootstrapper = bootstrapper
        self._bundle_builder = bundle_builder
        self._state = ProjectSessionState.CLOSED
        self._project: OpenProjectPort | None = None
        self._connection: sqlite3.Connection | None = None
        self._services: ProjectServiceBundle | None = None
        self._recovery_report: RecoveryReport | None = None
        self._generation = 0

    @property
    def state(self) -> ProjectSessionState:
        return self._state

    @property
    def summary(self) -> ProjectSummary | None:
        if self._project is None:
            return None
        return ProjectSummary(
            self._project.manifest.project_id,
            self._project.manifest.display_name,
            self._project.root,
        )

    @property
    def services(self) -> ProjectServiceBundle:
        if self._state is not ProjectSessionState.OPEN or self._services is None:
            raise RuntimeError("Project services require an open session")
        return self._services

    @property
    def recovery_report(self) -> RecoveryReport | None:
        """What opening the project closed; attempts never survive their application."""
        return self._recovery_report

    @property
    def token(self) -> ProjectSessionToken | None:
        summary = self.summary
        return (
            None
            if summary is None or self._state is not ProjectSessionState.OPEN
            else ProjectSessionToken(summary.project_id, self._generation)
        )

    @property
    def capabilities(self) -> ProjectCapabilities:
        if self._services is None:
            return ProjectCapabilities(False, False, ())
        media_types = tuple(sorted(self._services.source_pages.supported_media_types()))
        return ProjectCapabilities(True, True, media_types)

    def create_project(self, root: Path, display_name: str) -> ProjectSummary:
        return self._open(lambda: self._bootstrapper.create(root, display_name))

    def open_project(self, root: Path) -> ProjectSummary:
        return self._open(lambda: self._bootstrapper.open(root))

    def is_current(self, token: ProjectSessionToken) -> bool:
        return token == self.token

    def close(self) -> None:
        if self._state is ProjectSessionState.CLOSED:
            return
        self._state = ProjectSessionState.CLOSING
        connection, self._connection = self._connection, None
        self._services = None
        self._recovery_report = None
        self._project = None
        self._generation += 1
        try:
            if connection is not None:
                connection.close()
        finally:
            self._state = ProjectSessionState.CLOSED

    def _open(self, acquire: Callable[[], OpenProjectPort]) -> ProjectSummary:
        if self._state is not ProjectSessionState.CLOSED:
            raise RuntimeError("Project session is already active")
        self._state = ProjectSessionState.OPENING
        connection: sqlite3.Connection | None = None
        recovery_report: RecoveryReport | None = None
        try:
            project = acquire()
            connection = project.database.connect()
            services = self._bundle_builder(connection)
            if services.attempt_recovery is not None:
                recovery_report = services.attempt_recovery.interrupt_abandoned()
        except Exception:
            if connection is not None:
                connection.close()
            self._project = None
            self._connection = None
            self._services = None
            self._state = ProjectSessionState.FAILED
            raise
        self._project = project
        self._connection = connection
        self._services = services
        self._recovery_report = recovery_report
        self._generation += 1
        self._state = ProjectSessionState.OPEN
        summary = self.summary
        if summary is None:
            raise RuntimeError("Opened project did not produce a summary")
        return summary

    def reset_failure(self) -> None:
        if self._state is ProjectSessionState.FAILED:
            self._state = ProjectSessionState.CLOSED


class ProjectSessionFactory:
    def __init__(
        self,
        bootstrapper: ProjectBootstrapperPort,
        bundle_builder: BundleBuilder,
    ) -> None:
        self._bootstrapper = bootstrapper
        self._bundle_builder = bundle_builder

    def create(self) -> ProjectSession:
        return ProjectSession(self._bootstrapper, self._bundle_builder)
