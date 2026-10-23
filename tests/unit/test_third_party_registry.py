from __future__ import annotations

from pathlib import Path

import pytest
from reconstellate_services.third_party_registry import load_third_party_registry

REGISTRY_PATH = "third_party/registry.toml"


def test_third_party_registry_is_valid_and_contains_current_adapters() -> None:
    registry = load_third_party_registry(Path(REGISTRY_PATH))

    component_by_id = {component.id: component for component in registry.components}
    teaser_adapter = component_by_id["teaser-plusplus"].local_adapter
    assert teaser_adapter is not None
    assert teaser_adapter.endswith("teaser.py")
    assert component_by_id["repair-ground-truth"].license_expression == "NOASSERTION"
    qt = component_by_id["qt-for-python-pdf"]
    assert qt.reviewed_version == "6.11.2"
    assert qt.local_adapter is not None and qt.local_adapter.endswith("qt_source_adapters.py")


def test_third_party_registry_rejects_reusable_unlicensed_component(tmp_path) -> None:
    registry_path = tmp_path / "registry.toml"
    registry_path.write_text(
        """
schema_version = 1

[[component]]
id = "unlicensed-dependency"
name = "Unlicensed dependency"
upstream_url = "https://example.test/component"
license_expression = "NOASSERTION"
reuse_mode = "DEPENDENCY"
reviewed_commit = "1234567"
notes = "Must be rejected."
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="explicit licence"):
        load_third_party_registry(registry_path)
