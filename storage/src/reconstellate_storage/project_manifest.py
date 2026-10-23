"""Safe creation and loading of the project-package manifest file."""

from __future__ import annotations

import json
from pathlib import Path

from reconstellate_contracts.project_manifest import (
    ProjectManifest,
    project_manifest_from_dict,
    project_manifest_to_dict,
)

PROJECT_MANIFEST_FILENAME = "project.reconstellate.json"


class ProjectManifestFile:
    """Persist a manifest without silently replacing an existing project entry point."""

    def __init__(self, project_root: Path) -> None:
        self.path = project_root / PROJECT_MANIFEST_FILENAME

    def create(self, manifest: ProjectManifest) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("x", encoding="utf-8") as file:
            json.dump(project_manifest_to_dict(manifest), file, indent=2, sort_keys=True)
            file.write("\n")

    def load(self) -> ProjectManifest:
        with self.path.open(encoding="utf-8") as file:
            payload = json.load(file)
        if not isinstance(payload, dict):
            raise ValueError("Project manifest root must be a JSON object")
        return project_manifest_from_dict(payload)
