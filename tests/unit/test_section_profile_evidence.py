from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_lifecycle import EvidenceKind, ReferenceProfileV2
from reconstellate_core.provenance import Provenance
from reconstellate_core.serialization import (
    UnsupportedSchemaVersionError,
    observed_profile_v2_from_dict,
    reference_profile_v2_from_dict,
    reference_profile_v2_to_dict,
    section_profile_evidence_from_dict,
    section_profile_evidence_to_dict,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_section_profile_evidence_fixture_is_canonical() -> None:
    payload = load("section_profile_evidence_v1.json")
    evidence = section_profile_evidence_from_dict(payload)

    assert section_profile_evidence_to_dict(evidence) == payload
    assert evidence.source_entity_id != evidence.source_revision_id
    assert evidence.section_definition_id != evidence.section_definition_revision_id


def test_section_profile_evidence_rejects_unknown_version_and_local_id_aliases() -> None:
    payload = load("section_profile_evidence_v1.json")
    payload["schema_version"] = 99

    with pytest.raises(UnsupportedSchemaVersionError):
        section_profile_evidence_from_dict(payload)
    evidence = section_profile_evidence_from_dict(load("section_profile_evidence_v1.json"))
    with pytest.raises(ValueError, match="source entity and revision"):
        replace(evidence, source_revision_id=evidence.source_entity_id)


def test_raster_and_section_observed_profiles_share_profile2d_api() -> None:
    raster = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
    section = observed_profile_v2_from_dict(load("observed_section_profile_v2.json"))

    assert raster.profile.geometry == section.profile.geometry
    assert raster.profile.unit == section.profile.unit
    assert raster.evidence.kind is EvidenceKind.RASTER_PROFILE
    assert section.evidence.kind is EvidenceKind.SECTION_PROFILE
    assert raster.evidence.evidence_id != section.evidence.evidence_id


def test_reference_profile_can_link_section_derived_observation() -> None:
    section = observed_profile_v2_from_dict(load("observed_section_profile_v2.json"))
    reference = ReferenceProfileV2(
        id=EntityId("reference-section-v2-01"),
        observed_profile_id=section.id,
        profile=None,
        provenance=Provenance(
            "catalog.assign",
            "desktop",
            parent_ids=(section.id,),
        ),
    )

    assert reference_profile_v2_from_dict(reference_profile_v2_to_dict(reference)) == reference


def test_section_evidence_contains_references_not_mesh_or_plane_payloads() -> None:
    payload = section_profile_evidence_to_dict(
        section_profile_evidence_from_dict(load("section_profile_evidence_v1.json"))
    )

    assert "mesh" not in payload
    assert "plane" not in payload
    assert "source_entity_id" in payload
    assert "section_definition_id" in payload
