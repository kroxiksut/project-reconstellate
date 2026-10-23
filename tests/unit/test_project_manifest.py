from __future__ import annotations

from datetime import UTC, datetime

import pytest
from reconstellate_contracts.project_manifest import (
    ProjectManifest,
    SourceAssetPolicy,
    project_manifest_from_dict,
    project_manifest_to_dict,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_storage.project_manifest import ProjectManifestFile


def make_manifest() -> ProjectManifest:
    return ProjectManifest(
        project_id=EntityId("project-1"),
        display_name="Demo project",
        created_at=datetime(2026, 8, 30, 12, 0, tzinfo=UTC),
        source_asset_policy=SourceAssetPolicy.EXTERNAL_REFERENCES_ONLY,
    )


def test_project_manifest_round_trips_and_refuses_overwrite(tmp_path) -> None:
    manifest_file = ProjectManifestFile(tmp_path)
    manifest = make_manifest()

    manifest_file.create(manifest)

    assert manifest_file.load() == manifest
    with pytest.raises(FileExistsError):
        manifest_file.create(manifest)


@pytest.mark.parametrize("database_path", ["../metadata/project.sqlite3", "C:\\project.sqlite3"])
def test_project_manifest_rejects_paths_outside_package(database_path: str) -> None:
    with pytest.raises(ValueError):
        ProjectManifest(
            project_id=EntityId("project-1"),
            display_name="Demo project",
            created_at=datetime(2026, 8, 30, 12, 0, tzinfo=UTC),
            database_path=database_path,
        )


def test_project_manifest_rejects_unknown_schema_version() -> None:
    payload = project_manifest_to_dict(make_manifest())
    payload["schema_version"] = 2

    with pytest.raises(ValueError):
        project_manifest_from_dict(payload)
