from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from matching_fixtures import BACKEND, Matching
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import LibraryProfileMetadata
from reconstellate_core.library_sources import (
    LibraryOwnerKind,
    ReferenceProfileRecord,
    ReferenceProfileSourceKind,
)
from reconstellate_core.profile_lifecycle import ObservedProfileV2, ReferenceProfileV2
from reconstellate_core.provenance import Provenance
from reconstellate_core.serialization import observed_profile_v2_to_dict
from reconstellate_core.units import LengthUnit
from reconstellate_services.library_sources import (
    REFERENCE_LINK_IMPORTER_ID,
    REFERENCE_LINK_METHOD_ID,
    REFERENCE_LINK_VERSION,
    ReferenceProfileImportService,
)
from reconstellate_services.reference_corpus import ProfileIndexService

LINKED_AT = datetime(2026, 12, 19, 9, 30, tzinfo=UTC)


def origin(**overrides: Any) -> dict[str, Any]:
    """The source description a researcher types for one linked profile."""

    fields: dict[str, Any] = {
        "display_name": "Vessel type A",
        "source_kind": ReferenceProfileSourceKind.PUBLICATION,
        "source_namespace": "doi:10.0000/example",
        "source_record_id": "plate-4-profile-12",
        "source_citation": "Example 2026, plate 4:12",
        "licence_statement": "CC BY 4.0",
        "tags": ("Bowl", "Publication"),
        "source_uri": "https://doi.org/10.0000/example",
    }
    fields.update(overrides)
    return fields


def link_service(matching: Matching) -> ReferenceProfileImportService:
    return ReferenceProfileImportService(
        matching.library, clock=lambda: LINKED_AT, id_factory=lambda: EntityId("reference-1")
    )


def test_an_accepted_profile_joins_the_corpus_by_a_link_and_not_by_a_copy() -> None:
    matching = Matching()
    try:
        before = matching.library.get_observed_profile(matching.target.id)
        assert before is not None

        record = link_service(matching).link_accepted(matching.target.id, **origin())

        assert record.id == EntityId("reference-1")
        assert matching.library.get_reference_profile(record.id) == record
        assert record.reference.observed_profile_id == matching.target.id
        assert record.reference.profile is None
        assert record.reference.provenance == Provenance(
            method_id=REFERENCE_LINK_METHOD_ID,
            implementation_id=REFERENCE_LINK_IMPORTER_ID,
            implementation_version=REFERENCE_LINK_VERSION,
            parent_ids=(matching.target.id,),
            created_at=LINKED_AT,
        )
        assert (record.importer_id, record.importer_version, record.created_at) == (
            REFERENCE_LINK_IMPORTER_ID,
            REFERENCE_LINK_VERSION,
            LINKED_AT,
        )
        assert record.display_name == "Vessel type A"
        assert record.tags == ("bowl", "publication")
        # The origin fingerprint is the hash of the exact stored profile in its stored form.
        canonical = json.dumps(
            observed_profile_v2_to_dict(before), sort_keys=True, separators=(",", ":")
        )
        assert record.origin_fingerprint == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        # The accepted side is neither copied nor changed.
        assert matching.library.get_observed_profile(matching.target.id) == before
        assert matching.library.get_profile_metadata(record.id) is None
    finally:
        matching.close()


def test_a_linked_profile_is_searched_like_any_other_reference() -> None:
    matching = Matching()
    try:
        record = link_service(matching).link_accepted(matching.target.id, **origin())
        stored = matching.library.get_observed_profile(matching.target.id)

        (linked,) = [item for item in matching.corpus.query() if item.record.id == record.id]

        assert linked.geometry == stored.profile  # type: ignore[union-attr]
        assert linked.descriptor is None
        indexed = ProfileIndexService(matching.library, matching.descriptors, BACKEND)
        entry = next(item for item in indexed.ensure_references() if item.record.id == record.id)
        assert entry.failure is None
        assert entry.descriptor is not None
        assert entry.descriptor.profile_kind is LibraryOwnerKind.REFERENCE_PROFILE
        assert entry.descriptor.provenance.parent_ids == (record.id, stored.profile.id)  # type: ignore[union-attr]
    finally:
        matching.close()


def test_the_same_accepted_profile_cannot_enter_the_corpus_twice() -> None:
    matching = Matching()
    try:
        imports = link_service(matching)
        first = imports.link_accepted(matching.target.id, **origin())

        # A second form for the same profile is refused before anything is written.
        with pytest.raises(ValueError, match="already in the reference corpus"):
            imports.link_accepted(
                matching.target.id,
                **origin(
                    display_name="The same vessel again",
                    source_namespace="another-corpus",
                    source_record_id="another-record",
                ),
            )
        # A record built around the service is refused by the origin fingerprint it carries.
        smuggled = ReferenceProfileV2(
            id=EntityId("reference-smuggled"),
            observed_profile_id=matching.target.id,
            profile=None,
            provenance=Provenance(
                method_id="smuggled", implementation_id="test", parent_ids=(matching.target.id,)
            ),
        )
        with pytest.raises(ValueError, match="fingerprint already exists"):
            imports.import_profile(
                smuggled,
                display_name="Smuggled",
                source_kind=ReferenceProfileSourceKind.PUBLICATION,
                source_namespace="smuggled-corpus",
                source_record_id="smuggled-record",
                source_citation="Smuggled source",
                origin_fingerprint=first.origin_fingerprint,
                licence_statement="none",
                importer_id="test",
                importer_version="1",
            )
        assert [item.id for item in imports.list()] == [
            matching.bowl.id,
            matching.vessel.id,
            first.id,
        ]
    finally:
        matching.close()


class ReferenceRepository:
    """In-memory stand-in for the reference-corpus port."""

    def __init__(self, observed: ObservedProfileV2, *, catalogued: bool = True) -> None:
        self.observed = observed
        self.catalogued = {observed.id} if catalogued else set()
        self.records: dict[EntityId, ReferenceProfileRecord] = {}

    def save_reference_profile(self, record: ReferenceProfileRecord) -> None:
        if record.id in self.records:
            raise ValueError("Reference profile already exists")
        if any(
            item.origin_fingerprint == record.origin_fingerprint for item in self.records.values()
        ):
            raise ValueError("Reference profile origin fingerprint already exists")
        self.records[record.id] = record

    def get_reference_profile(self, reference_id: EntityId) -> ReferenceProfileRecord | None:
        return self.records.get(reference_id)

    def list_reference_profiles(self) -> tuple[ReferenceProfileRecord, ...]:
        return tuple(self.records.values())

    def get_profile_metadata(self, profile_id: EntityId) -> LibraryProfileMetadata | None:
        return None if profile_id not in self.catalogued else cast(LibraryProfileMetadata, object())

    def get_observed_profile(self, profile_id: EntityId) -> ObservedProfileV2 | None:
        return self.observed if profile_id == self.observed.id else None


@pytest.mark.parametrize("unit", [LengthUnit.PIXEL, LengthUnit.UNITLESS])
def test_a_profile_without_a_physical_unit_cannot_join_the_corpus(unit: LengthUnit) -> None:
    matching = Matching()
    try:
        uncalibrated = replace(matching.target, profile=replace(matching.target.profile, unit=unit))
        repository = ReferenceRepository(uncalibrated)

        with pytest.raises(ValueError, match="physical unit"):
            ReferenceProfileImportService(repository).link_accepted(
                uncalibrated.id, **origin(display_name="Bowl", source_record_id="bowl-1")
            )

        assert repository.records == {}
        # The same profile is linked once it carries a physical unit.
        calibrated = replace(
            uncalibrated, profile=replace(uncalibrated.profile, unit=LengthUnit.MILLIMETRE)
        )
        assert (
            ReferenceProfileImportService(ReferenceRepository(calibrated))
            .link_accepted(calibrated.id, **origin(display_name="Bowl", source_record_id="bowl-1"))
            .reference.observed_profile_id
            == calibrated.id
        )
    finally:
        matching.close()


def test_only_a_catalogued_accepted_profile_can_join_the_corpus() -> None:
    matching = Matching()
    try:
        uncatalogued = ReferenceRepository(matching.target, catalogued=False)
        with pytest.raises(ValueError, match="catalogued accepted profile"):
            ReferenceProfileImportService(uncatalogued).link_accepted(
                matching.target.id, **origin()
            )
        assert uncatalogued.records == {}

        with pytest.raises(ValueError, match="catalogued accepted profile"):
            ReferenceProfileImportService(ReferenceRepository(matching.target)).link_accepted(
                EntityId("never-catalogued"), **origin()
            )
        # Catalogued, but its geometry is gone: that is named, not left to a crash.
        ghost = ReferenceRepository(matching.target, catalogued=False)
        ghost.catalogued.add(EntityId("ghost-profile"))
        with pytest.raises(ValueError, match="geometry is unavailable"):
            ReferenceProfileImportService(ghost).link_accepted(
                EntityId("ghost-profile"), **origin()
            )
    finally:
        matching.close()
