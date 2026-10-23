from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

FORBIDDEN_IMPORTS_BY_SOURCE = {
    Path("core/src"): {
        "PySide6",
        "sqlite3",
        "reconstellate_backends",
        "reconstellate_contracts",
        "reconstellate_desktop",
        "reconstellate_services",
        "reconstellate_storage",
    },
    Path("services/src"): {
        "PySide6",
        "sqlite3",
        "reconstellate_backends",
        "reconstellate_desktop",
        "reconstellate_storage",
    },
    Path("api/contracts/src"): {
        "PySide6",
        "sqlite3",
        "reconstellate_backends",
        "reconstellate_desktop",
        "reconstellate_services",
        "reconstellate_storage",
    },
    Path("backends/src"): {"PySide6", "sqlite3", "reconstellate_desktop"},
    Path("storage/src"): {"PySide6", "reconstellate_desktop"},
    Path("domains"): {
        "PySide6",
        "sqlite3",
        "reconstellate_backends",
        "reconstellate_desktop",
        "reconstellate_services",
        "reconstellate_storage",
    },
}


def imported_roots(source_file: Path) -> set[str]:
    tree = ast.parse(source_file.read_text(encoding="utf-8"), filename=str(source_file))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.partition(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.partition(".")[0])
    return roots


def test_package_dependency_direction() -> None:
    violations: list[str] = []
    for source_root, forbidden_imports in FORBIDDEN_IMPORTS_BY_SOURCE.items():
        for source_file in source_root.rglob("*.py"):
            forbidden_found = imported_roots(source_file) & forbidden_imports
            if forbidden_found:
                violations.append(f"{source_file}: {sorted(forbidden_found)}")
    assert not violations, "Forbidden package dependencies:\n" + "\n".join(violations)


def test_desktop_concrete_dependencies_are_confined_to_composition() -> None:
    desktop_root = Path("apps/desktop/src/reconstellate_desktop")
    concrete_roots = {
        "cv2",
        "open3d",
        "trimesh",
        "reconstellate_backends",
        "reconstellate_storage",
    }
    violations: list[str] = []
    for source_file in desktop_root.rglob("*.py"):
        relative = source_file.relative_to(desktop_root)
        roots = imported_roots(source_file)
        if relative.parts[0] != "composition":
            forbidden_found = roots & concrete_roots
            if forbidden_found:
                violations.append(f"{relative}: {sorted(forbidden_found)}")
        if "sqlite3" in roots and relative not in {
            Path("composition/application.py"),
            Path("shell/project_session.py"),
        }:
            violations.append(f"{relative}: ['sqlite3']")
    assert not violations, "Desktop concrete dependency violations:\n" + "\n".join(violations)


def test_shell_does_not_import_concrete_feature_workspaces() -> None:
    shell_root = Path("apps/desktop/src/reconstellate_desktop/shell")
    violations: list[str] = []
    for source_file in shell_root.rglob("*.py"):
        tree = ast.parse(source_file.read_text(encoding="utf-8"), filename=str(source_file))
        for node in ast.walk(tree):
            modules: tuple[str, ...]
            if isinstance(node, ast.Import):
                modules = tuple(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = (node.module,)
            else:
                continue
            for module in modules:
                if module in {
                    "reconstellate_desktop.profile_library_workspace",
                    "reconstellate_desktop.source_profile_workspace",
                }:
                    violations.append(f"{source_file.name}: {module}")
    assert not violations, "Shell imported concrete feature workspaces:\n" + "\n".join(violations)


def test_desktop_import_tree_has_no_application_or_project_side_effects(tmp_path: Path) -> None:
    script = """
from pathlib import Path
from PySide6.QtWidgets import QApplication

assert QApplication.instance() is None
import reconstellate_desktop.background
import reconstellate_desktop.composition.application
import reconstellate_desktop.main
import reconstellate_desktop.shell.actions
import reconstellate_desktop.shell.main_window
import reconstellate_desktop.shell.panels
import reconstellate_desktop.shell.preferences
import reconstellate_desktop.shell.project_session
import reconstellate_desktop.shell.selection
import reconstellate_desktop.shell.workspaces
assert QApplication.instance() is None
assert tuple(Path.cwd().iterdir()) == ()
"""
    environment = dict(os.environ)
    environment["QT_QPA_PLATFORM"] = "offscreen"
    environment["PYTHONPATH"] = os.pathsep.join(str(item) for item in sys.path)
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
