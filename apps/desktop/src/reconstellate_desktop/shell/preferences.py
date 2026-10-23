"""Versioned desktop-only preferences kept outside project metadata."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

UI_PREFERENCES_SCHEMA_VERSION = 2


@dataclass(frozen=True, slots=True)
class RecentProject:
    display_name: str
    root: str
    last_opened_at: datetime

    def __post_init__(self) -> None:
        if not self.display_name.strip() or not self.root.strip():
            raise ValueError("Recent project requires display name and root")
        if self.last_opened_at.tzinfo is None or self.last_opened_at.utcoffset() is None:
            raise ValueError("Recent project timestamp must be timezone-aware")


@dataclass(slots=True)
class ProjectViewState:
    last_workspace_id: str | None = None
    last_selection: dict[str, str] | None = None
    workspace_settings: dict[str, dict[str, str]] | None = None


class UiPreferences:
    def __init__(self, path: Path | None = None, maximum_recent: int = 10) -> None:
        if maximum_recent < 1:
            raise ValueError("Maximum recent projects must be positive")
        self.path = path
        self.maximum_recent = maximum_recent
        self.recent_projects: tuple[RecentProject, ...] = ()
        self.last_workspace_id: str | None = None
        self.last_selection: dict[str, str] | None = None
        self.window_geometry: str | None = None
        self.window_state: str | None = None
        self.theme: str | None = None
        self.project_views: dict[str, ProjectViewState] = {}

    def add_recent(self, project: RecentProject) -> None:
        others = tuple(item for item in self.recent_projects if item.root != project.root)
        self.recent_projects = (project, *others)[: self.maximum_recent]

    def remove_recent(self, root: str) -> None:
        self.recent_projects = tuple(item for item in self.recent_projects if item.root != root)

    def project_view(self, project_id: str) -> ProjectViewState:
        return self.project_views.setdefault(project_id, ProjectViewState())

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": UI_PREFERENCES_SCHEMA_VERSION,
            "recent_projects": [
                {
                    "display_name": item.display_name,
                    "root": item.root,
                    "last_opened_at": item.last_opened_at.isoformat(),
                }
                for item in self.recent_projects
            ],
            "last_workspace_id": self.last_workspace_id,
            "last_selection": self.last_selection,
            "window_geometry": self.window_geometry,
            "window_state": self.window_state,
            "theme": self.theme,
            "project_views": {
                project_id: {
                    "last_workspace_id": state.last_workspace_id,
                    "last_selection": state.last_selection,
                    "workspace_settings": state.workspace_settings,
                }
                for project_id, state in self.project_views.items()
            },
        }
        temporary = self.path.with_name(f".{self.path.name}.tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )
        temporary.replace(self.path)

    @classmethod
    def load(cls, path: Path, maximum_recent: int = 10) -> UiPreferences:
        result = cls(path, maximum_recent)
        if not path.is_file():
            return result
        try:
            payload: Any = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                return result
            version = payload.get("schema_version")
            if version not in {1, UI_PREFERENCES_SCHEMA_VERSION}:
                return result
            raw_recent = payload.get("recent_projects", [])
            if not isinstance(raw_recent, list):
                return result
            result.recent_projects = tuple(
                RecentProject(
                    str(item["display_name"]),
                    str(item["root"]),
                    datetime.fromisoformat(str(item["last_opened_at"])),
                )
                for item in raw_recent[:maximum_recent]
                if isinstance(item, dict)
            )
            result.last_workspace_id = _optional_text(payload, "last_workspace_id")
            raw_selection = payload.get("last_selection")
            result.last_selection = (
                {str(key): str(value) for key, value in raw_selection.items()}
                if isinstance(raw_selection, dict)
                else None
            )
            result.window_geometry = _optional_text(payload, "window_geometry")
            result.window_state = _optional_text(payload, "window_state")
            result.theme = _optional_text(payload, "theme")
            raw_views = payload.get("project_views", {})
            if isinstance(raw_views, dict):
                result.project_views = {
                    str(project_id): ProjectViewState(
                        _optional_text(item, "last_workspace_id"),
                        _string_mapping(item.get("last_selection")),
                        _nested_string_mapping(item.get("workspace_settings")),
                    )
                    for project_id, item in raw_views.items()
                    if isinstance(item, dict)
                }
        except (OSError, ValueError, KeyError, TypeError):
            return cls(path, maximum_recent)
        return result


def _optional_text(payload: dict[str, Any], key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) else None


def _string_mapping(value: Any) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    return {str(key): str(item) for key, item in value.items()}


def _nested_string_mapping(value: Any) -> dict[str, dict[str, str]] | None:
    if not isinstance(value, dict):
        return None
    return {
        str(key): mapped
        for key, item in value.items()
        if (mapped := _string_mapping(item)) is not None
    }
