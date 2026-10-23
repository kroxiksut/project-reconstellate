"""Validation for the versioned third-party component registry."""

from __future__ import annotations

import argparse
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

REGISTRY_SCHEMA_VERSION = 1
REUSE_MODES = frozenset({"DEPENDENCY", "VENDOR_ADAPT", "REFERENCE", "REJECT", "EVALUATE"})
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{7,64}$")
VERSION_PATTERN = re.compile(r"^[0-9]+(?:\.[0-9]+){1,3}(?:[-+][0-9A-Za-z.-]+)?$")


@dataclass(frozen=True, slots=True)
class ThirdPartyComponent:
    id: str
    name: str
    upstream_url: str
    license_expression: str
    reuse_mode: str
    reviewed_commit: str | None
    reviewed_version: str | None
    local_adapter: str | None
    notes: str


@dataclass(frozen=True, slots=True)
class ThirdPartyRegistry:
    components: tuple[ThirdPartyComponent, ...]
    schema_version: int = REGISTRY_SCHEMA_VERSION


def load_third_party_registry(path: Path) -> ThirdPartyRegistry:
    with path.open("rb") as file:
        payload = tomllib.load(file)
    version = payload.get("schema_version")
    if version != REGISTRY_SCHEMA_VERSION:
        raise ValueError(f"Unsupported third-party registry schema version: {version!r}")
    raw_components = payload.get("component")
    if not isinstance(raw_components, list):
        raise ValueError("Third-party registry must contain a component list")
    components = tuple(_component_from_mapping(item) for item in raw_components)
    registry = ThirdPartyRegistry(components=components, schema_version=version)
    _validate_registry(registry)
    return registry


def _component_from_mapping(value: object) -> ThirdPartyComponent:
    if not isinstance(value, Mapping):
        raise ValueError("Each third-party component must be a TOML table")
    required = ("id", "name", "upstream_url", "license_expression", "reuse_mode", "notes")
    missing = [field for field in required if field not in value]
    if missing:
        raise ValueError(f"Third-party component is missing fields: {', '.join(missing)}")
    reviewed_commit = value.get("reviewed_commit")
    reviewed_version = value.get("reviewed_version")
    local_adapter = value.get("local_adapter")
    if reviewed_commit is not None and not isinstance(reviewed_commit, str):
        raise ValueError("reviewed_commit must be a string when present")
    if local_adapter is not None and not isinstance(local_adapter, str):
        raise ValueError("local_adapter must be a string when present")
    if reviewed_version is not None and not isinstance(reviewed_version, str):
        raise ValueError("reviewed_version must be a string when present")
    return ThirdPartyComponent(
        id=_required_string(value, "id"),
        name=_required_string(value, "name"),
        upstream_url=_required_string(value, "upstream_url"),
        license_expression=_required_string(value, "license_expression"),
        reuse_mode=_required_string(value, "reuse_mode"),
        reviewed_commit=reviewed_commit,
        reviewed_version=reviewed_version,
        local_adapter=local_adapter,
        notes=_required_string(value, "notes"),
    )


def _required_string(value: Mapping[str, object], field: str) -> str:
    candidate = value[field]
    if not isinstance(candidate, str) or not candidate.strip():
        raise ValueError(f"Third-party field {field} must be a non-empty string")
    return candidate


def _validate_registry(registry: ThirdPartyRegistry) -> None:
    component_ids = [component.id for component in registry.components]
    if len(component_ids) != len(set(component_ids)):
        raise ValueError("Third-party component identifiers must be unique")
    for component in registry.components:
        if not component.upstream_url.startswith("https://"):
            raise ValueError(f"Third-party component {component.id} must use an HTTPS upstream URL")
        if component.reuse_mode not in REUSE_MODES:
            raise ValueError(f"Unknown reuse mode for {component.id}: {component.reuse_mode}")
        if component.reuse_mode in {"DEPENDENCY", "VENDOR_ADAPT"}:
            if component.license_expression == "NOASSERTION":
                raise ValueError(
                    f"Reusable component {component.id} must have an explicit licence expression"
                )
            if component.reviewed_commit is None and component.reviewed_version is None:
                raise ValueError(
                    f"Reusable component {component.id} must record its reviewed commit or version"
                )
        if component.reviewed_commit is not None and not COMMIT_PATTERN.fullmatch(
            component.reviewed_commit
        ):
            raise ValueError(f"Reviewed commit for {component.id} must be a lowercase Git hash")
        if component.reviewed_version is not None and not VERSION_PATTERN.fullmatch(
            component.reviewed_version
        ):
            raise ValueError(f"Reviewed version for {component.id} is invalid")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the Reconstellate third-party registry")
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path("third_party") / "registry.toml",
        help="path to registry.toml",
    )
    args = parser.parse_args()
    registry = load_third_party_registry(args.path)
    print(
        f"Third-party registry v{registry.schema_version} is valid "
        f"({len(registry.components)} components)."
    )


if __name__ == "__main__":
    main()
