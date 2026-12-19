"""Persistence adapters for project metadata and provenance."""

from reconstellate_storage.database import SQLiteProjectDatabase
from reconstellate_storage.migrations import CURRENT_SCHEMA_VERSION, apply_migrations
from reconstellate_storage.project_bootstrap import OpenProject, ProjectBootstrapper
from reconstellate_storage.project_manifest import ProjectManifestFile
from reconstellate_storage.repositories import (
    SQLiteAnalysisWorkflowRepository,
    SQLiteDerivedWorkflowRepository,
    SQLiteExternalSourceRepository,
    SQLiteFragmentPlacementRepository,
    SQLiteHypothesisRunRepository,
    SQLiteProfileLibraryRepository,
    SQLiteProfileRepository,
    SQLiteTransformRepository,
)

__all__ = [
    "CURRENT_SCHEMA_VERSION",
    "OpenProject",
    "ProjectBootstrapper",
    "ProjectManifestFile",
    "SQLiteAnalysisWorkflowRepository",
    "SQLiteDerivedWorkflowRepository",
    "SQLiteExternalSourceRepository",
    "SQLiteFragmentPlacementRepository",
    "SQLiteHypothesisRunRepository",
    "SQLiteProfileLibraryRepository",
    "SQLiteProfileRepository",
    "SQLiteProjectDatabase",
    "SQLiteTransformRepository",
    "apply_migrations",
]
