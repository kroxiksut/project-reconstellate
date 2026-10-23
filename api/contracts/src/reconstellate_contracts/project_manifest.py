"""Versioned manifest contract for a portable Reconstellate project package."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import PurePosixPath

from reconstellate_core.identifiers import EntityId

PROJECT_MANIFEST_SCHEMA_VERSION = 1
DEFAULT_DATABASE_PATH = "metadata/project.sqlite3"
DEFAULT_DERIVED_ASSETS_PATH = "assets"


class SourceAssetPolicy(StrEnum):
    """Whether source assets may be copied into a portable package."""

    EXTERNAL_REFERENCES_ONLY = "external-references-only"
    EXPLICIT_INCLUDE = "explicit-include"


@dataclass(frozen=True, slots=True)
class ProjectManifest:
    """The small, portable entry point for one local project."""

    project_id: EntityId
    display_name: str
    created_at: datetime
    database_path: str = DEFAULT_DATABASE_PATH
    derived_assets_path: str = DEFAULT_DERIVED_ASSETS_PATH
    source_asset_policy: SourceAssetPolicy = SourceAssetPolicy.EXTERNAL_REFERENCES_ONLY
    schema_version: int = PROJECT_MANIFEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROJECT_MANIFEST_SCHEMA_VERSION:
            raise ValueError(f"Unsupported project manifest schema version: {self.schema_version}")
        if not self.display_name or self.display_name.isspace():
            raise ValueError("Project display name must not be empty")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("Project manifest timestamp must be timezone-aware")
        _validate_package_path(self.database_path, "Database")
        _validate_package_path(self.derived_assets_path, "Derived-assets")


def project_manifest_to_dict(manifest: ProjectManifest) -> dict[str, object]:
    return {
        "schema_version": manifest.schema_version,
        "project_id": str(manifest.project_id),
        "display_name": manifest.display_name,
        "created_at": manifest.created_at.isoformat(),
        "database_path": manifest.database_path,
        "derived_assets_path": manifest.derived_assets_path,
        "source_asset_policy": manifest.source_asset_policy.value,
    }


def project_manifest_from_dict(payload: dict[str, object]) -> ProjectManifest:
    try:
        schema_version = payload["schema_version"]
        project_id = EntityId(str(payload["project_id"]))
        display_name = str(payload["display_name"])
        created_at = datetime.fromisoformat(str(payload["created_at"]))
        database_path = str(payload["database_path"])
        derived_assets_path = str(payload["derived_assets_path"])
        source_asset_policy = SourceAssetPolicy(str(payload["source_asset_policy"]))
    except KeyError as error:
        raise ValueError(f"Project manifest is missing required field: {error.args[0]}") from error
    if isinstance(schema_version, bool) or not isinstance(schema_version, int):
        raise ValueError("Project manifest schema_version must be an integer")
    return ProjectManifest(
        project_id=project_id,
        display_name=display_name,
        created_at=created_at,
        database_path=database_path,
        derived_assets_path=derived_assets_path,
        source_asset_policy=source_asset_policy,
        schema_version=schema_version,
    )


def _validate_package_path(value: str, label: str) -> None:
    if not value or value.isspace() or "\\" in value:
        raise ValueError(f"{label} path must be a non-empty POSIX relative path")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or path == PurePosixPath("."):
        raise ValueError(f"{label} path must stay inside the project package")
