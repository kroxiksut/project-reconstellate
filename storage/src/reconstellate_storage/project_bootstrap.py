"""Creation and opening of a local project package and its SQLite metadata store."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from reconstellate_contracts.project_manifest import ProjectManifest
from reconstellate_core.identifiers import EntityId

from reconstellate_storage.database import SQLiteProjectDatabase
from reconstellate_storage.project_manifest import ProjectManifestFile


@dataclass(frozen=True, slots=True)
class OpenProject:
    root: Path
    manifest: ProjectManifest
    database: SQLiteProjectDatabase


class ProjectBootstrapper:
    """Create or open a project without treating source assets as package contents."""

    def create(self, root: Path, display_name: str) -> OpenProject:
        project_root = root.expanduser().resolve()
        manifest_file = ProjectManifestFile(project_root)
        if manifest_file.path.exists():
            raise FileExistsError(f"Project manifest already exists: {manifest_file.path}")
        manifest = ProjectManifest(
            project_id=EntityId.new(),
            display_name=display_name,
            created_at=datetime.now(UTC),
        )
        manifest_file.create(manifest)
        database = SQLiteProjectDatabase(project_root / manifest.database_path)
        database.initialise()
        return OpenProject(root=project_root, manifest=manifest, database=database)

    def open(self, root: Path) -> OpenProject:
        project_root = root.expanduser().resolve(strict=True)
        manifest = ProjectManifestFile(project_root).load()
        database = SQLiteProjectDatabase(project_root / manifest.database_path)
        if not database.path.is_file():
            raise FileNotFoundError(f"Project metadata database is missing: {database.path}")
        database.initialise()
        return OpenProject(root=project_root, manifest=manifest, database=database)
