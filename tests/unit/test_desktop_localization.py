from __future__ import annotations

import ast
import json
from pathlib import Path
from string import Formatter
from typing import Any, cast

import pytest
from reconstellate_desktop.composition.application import _workspace_registry
from reconstellate_desktop.localization import (
    LocalizationError,
    current_locale,
    set_locale,
    tr,
)

ROOT = Path(__file__).parents[2]
DESKTOP = ROOT / "apps" / "desktop" / "src" / "reconstellate_desktop"
CATALOG_PATH = DESKTOP / "resources" / "translations" / "en.json"

UI_CONSTRUCTORS = {
    "QAction",
    "QCheckBox",
    "QDockWidget",
    "QGraphicsSimpleTextItem",
    "QGroupBox",
    "QLabel",
    "QListWidgetItem",
    "QPushButton",
    "QToolBar",
}
UI_METHODS = {
    "addAction",
    "addItem",
    "addMenu",
    "addRow",
    "addSimpleText",
    "showMessage",
    "setPlaceholderText",
    "setSpecialValueText",
    "setStatusTip",
    "setText",
    "setToolTip",
    "setWindowTitle",
}
PRESENTATION_CONSTRUCTORS = {
    "ActiveOperationGuardRow",
    "CandidateRow",
    "CandidateSearchPresentation",
    "ProjectCloseGuardPresentation",
    "RecoveryQueuePresentation",
    "ReferenceOrigin",
    "DesktopErrorPresentation",
    "FitAlternativeRow",
    "FitPair",
    "FitPresentation",
    "InspectorPresentation",
    "OperationPresentation",
    "ResultPresentation",
    "ScoreCell",
    "SourcePresentation",
    "WorkspaceCloseRequest",
}


def _call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _contains_translatable_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) and bool(node.value)
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.IfExp):
        return _contains_translatable_literal(node.body) or _contains_translatable_literal(
            node.orelse
        )
    return False


def test_english_catalog_is_well_formed_and_complete_for_tr_calls() -> None:
    pairs: list[tuple[str, str]] = json.loads(
        CATALOG_PATH.read_text(encoding="utf-8"), object_pairs_hook=list
    )
    keys = [key for key, _value in pairs]
    assert len(keys) == len(set(keys))
    catalog = dict(pairs)
    assert catalog
    assert all(isinstance(key, str) and isinstance(value, str) for key, value in catalog.items())

    missing: list[str] = []
    bad_arguments: list[str] = []
    invalid_descriptor_keys: list[str] = []
    for path in DESKTOP.rglob("*.py"):
        if path.name == "localization.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or _call_name(node) != "tr" or not node.args:
                if not isinstance(node, ast.Call) or _call_name(node) not in {
                    "ActionDescriptor",
                    "WorkspaceDescriptor",
                }:
                    continue
                descriptor_name = _call_name(node)
                key_nodes = [node.args[1]] if len(node.args) > 1 else []
                if descriptor_name == "WorkspaceDescriptor":
                    key_nodes.extend(
                        keyword.value
                        for keyword in node.keywords
                        if keyword.arg == "unavailable_message_key"
                    )
                for key_node in key_nodes:
                    if not (
                        isinstance(key_node, ast.Constant)
                        and isinstance(key_node.value, str)
                        and key_node.value in catalog
                    ):
                        invalid_descriptor_keys.append(
                            f"{path.relative_to(ROOT)}:{node.lineno}:{descriptor_name}"
                        )
                continue
            key_node = node.args[0]
            assert isinstance(key_node, ast.Constant) and isinstance(key_node.value, str)
            key = key_node.value
            if key not in catalog:
                missing.append(f"{path.relative_to(ROOT)}:{node.lineno}:{key}")
                continue
            expected = {
                field.split(".", 1)[0].split("[", 1)[0]
                for _, field, _, _ in Formatter().parse(catalog[key])
                if field
            }
            supplied = {keyword.arg for keyword in node.keywords if keyword.arg is not None}
            if expected != supplied:
                bad_arguments.append(
                    f"{path.relative_to(ROOT)}:{node.lineno}:{key}: "
                    f"expected={sorted(expected)}, supplied={sorted(supplied)}"
                )
    assert missing == []
    assert bad_arguments == []
    assert invalid_descriptor_keys == []


def test_desktop_ui_sinks_do_not_embed_translatable_literals() -> None:
    violations: list[str] = []
    for path in DESKTOP.rglob("*.py"):
        if path.name == "localization.py" or "resources" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _call_name(node)
            indexes: tuple[int, ...] = ()
            if name in UI_CONSTRUCTORS or name in UI_METHODS:
                indexes = (0,)
            elif name in {"OperationPresentation", "ResultPresentation"}:
                indexes = (1, 2)
            elif name == "InspectorPresentation":
                indexes = (0, 1, 2, 3)
            elif name in PRESENTATION_CONSTRUCTORS:
                indexes = tuple(range(len(node.args)))
            elif name == "unavailable_workspace":
                indexes = (0,)
            elif name == "_show_error":
                indexes = (0,)
            elif name == "_replace_combo":
                # The empty-entry label of a library filter is shown to the researcher.
                indexes = (1,)
            elif name == "getText":
                indexes = (1, 2)
            elif name in {"getExistingDirectory", "getOpenFileName"}:
                indexes = (1,)
            elif name in {"critical", "information", "question", "warning"}:
                if isinstance(node.func, ast.Attribute):
                    owner = node.func.value
                    if isinstance(owner, ast.Name) and owner.id == "QMessageBox":
                        indexes = (1, 2)
            for index in indexes:
                if index < len(node.args) and _contains_translatable_literal(node.args[index]):
                    violations.append(f"{path.relative_to(ROOT)}:{node.lineno}:{name}")
    assert violations == []


def test_presentation_key_maps_only_reference_catalog_entries() -> None:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    mapped_keys: list[str] = []
    for path in DESKTOP.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if not isinstance(node, ast.Assign) or len(node.targets) != 1:
                continue
            target = node.targets[0]
            if not isinstance(target, ast.Name) or not target.id.endswith("_KEYS"):
                continue
            assert isinstance(node.value, ast.Dict)
            mapped_keys.extend(
                value.value
                for value in node.value.values
                if isinstance(value, ast.Constant) and isinstance(value.value, str)
            )
    assert mapped_keys
    assert set(mapped_keys) <= set(catalog)


def test_source_workspace_does_not_assemble_sentence_copy_with_fstrings() -> None:
    path = DESKTOP / "source_profile_workspace.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents: dict[ast.AST, ast.AST] = {
        child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)
    }
    violations: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        literal = "".join(
            value.value
            for value in node.values
            if isinstance(value, ast.Constant) and isinstance(value.value, str)
        )
        if not any(character.isalpha() for character in literal) or not any(
            character.isspace() for character in literal
        ):
            continue
        ancestor = parents.get(node)
        while ancestor is not None and not isinstance(ancestor, (ast.Raise, ast.stmt)):
            ancestor = parents.get(ancestor)
        if isinstance(ancestor, ast.Raise):
            continue
        violations.append(node.lineno)
    assert violations == []


def test_operation_and_result_routing_ids_do_not_cross_localization_boundary() -> None:
    path = DESKTOP / "shell" / "main_window.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    violations: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_name(node) not in {
            "OperationPresentation",
            "ResultPresentation",
        }:
            continue
        if not node.args:
            violations.append(node.lineno)
            continue
        if any(
            isinstance(child, ast.Call) and _call_name(child) == "tr"
            for child in ast.walk(node.args[0])
        ):
            violations.append(node.lineno)
    assert violations == []


def test_localization_requires_catalog_keys_and_exact_template_arguments() -> None:
    set_locale("en")
    assert current_locale() == "en"
    assert tr("shell.errors.permission_denied") == "Permission denied"
    with pytest.raises(LocalizationError, match="Missing English translation key"):
        tr("test.missing")
    with pytest.raises(LocalizationError, match="Translation arguments"):
        tr("shell.errors.value0_value1", value0="ValueError")


def test_workspace_descriptors_resolve_titles_and_unavailable_messages_from_catalog() -> None:
    registry = _workspace_registry(cast(Any, object()))
    descriptors = {item.id: item for item in registry.list()}

    assert descriptors["source-profile"].title == "Source Profile"
    assert descriptors["profile-review"].title == "Profile Review"
    assert descriptors["profile-library"].title == "Profile Library"
    assert descriptors["mesh"].title == "Mesh"
    assert descriptors["matching"].title == "Matching"
    assert descriptors["reconstruction"].title == "Reconstruction"
    assert descriptors["benchmark"].title == "Benchmark"
    assert descriptors["mesh"].unavailable_message == (
        "Mesh workspace is not available in this increment."
    )
