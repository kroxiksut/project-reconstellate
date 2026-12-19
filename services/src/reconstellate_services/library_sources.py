"""Application workflows for external records and reference-profile imports."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime

from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import (
    AttributedField,
    ChangeDecisionOutcome,
    ExternalAttributedAssertion,
    ExternalRecordChangeDecision,
    ExternalRecordChangeProposal,
    ExternalRecordLink,
    ExternalRecordLinkRole,
    ExternalRecordSnapshot,
    LibraryOwnerKind,
    ReferenceProfileRecord,
    ReferenceProfileSourceKind,
)
from reconstellate_core.profile_lifecycle import ObservedProfileV2, ReferenceProfileV2
from reconstellate_core.provenance import Provenance
from reconstellate_core.serialization import observed_profile_v2_to_dict
from reconstellate_core.units import LengthUnit

from reconstellate_services.repositories import (
    ExternalRecordRepository,
    ReferenceProfileRepository,
)

REFERENCE_LINK_METHOD_ID = "accepted-profile.reference-link"
REFERENCE_LINK_IMPORTER_ID = "reconstellate.reference-link"
REFERENCE_LINK_VERSION = "1.0"


def accepted_profile_fingerprint(observed: ObservedProfileV2) -> str:
    """SHA-256 of a profile in the form storage keeps it: the origin identity of a link."""
    payload = json.dumps(
        observed_profile_v2_to_dict(observed), sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class ReferenceProfileImportService:
    """Validate and persist reference profiles as a corpus separate from accepted work."""

    def __init__(
        self,
        repository: ReferenceProfileRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def import_profile(
        self,
        reference: ReferenceProfileV2,
        *,
        display_name: str,
        source_kind: ReferenceProfileSourceKind,
        source_namespace: str,
        source_record_id: str,
        source_citation: str,
        origin_fingerprint: str,
        licence_statement: str,
        importer_id: str,
        importer_version: str,
        tags: tuple[str, ...] = (),
        source_uri: str | None = None,
    ) -> ReferenceProfileRecord:
        origin_id = reference.observed_profile_id
        if origin_id is None:
            assert reference.profile is not None
            origin_id = reference.profile.id
        if origin_id not in reference.provenance.parent_ids:
            raise ValueError("Reference profile provenance must identify its exact origin")
        record = ReferenceProfileRecord(
            id=reference.id,
            reference=reference,
            display_name=display_name.strip(),
            source_kind=source_kind,
            source_namespace=source_namespace.strip(),
            source_record_id=source_record_id.strip(),
            source_citation=source_citation.strip(),
            source_uri=None if source_uri is None else source_uri.strip(),
            origin_fingerprint=origin_fingerprint,
            licence_statement=licence_statement.strip(),
            importer_id=importer_id.strip(),
            importer_version=importer_version.strip(),
            tags=tuple(sorted({tag.strip().casefold() for tag in tags if tag.strip()})),
            created_at=self._clock(),
        )
        self._repository.save_reference_profile(record)
        return record

    def link_accepted(
        self,
        observed_profile_id: EntityId,
        *,
        display_name: str,
        source_kind: ReferenceProfileSourceKind,
        source_namespace: str,
        source_record_id: str,
        source_citation: str,
        licence_statement: str,
        tags: tuple[str, ...] = (),
        source_uri: str | None = None,
    ) -> ReferenceProfileRecord:
        """Link one catalogued accepted profile into the corpus; its geometry is not copied.

        The record points at the exact stored profile, which is read here by id so that
        nothing the caller holds can stand in for it. The record's origin fingerprint is the
        hash of that profile, so the same profile cannot enter the corpus twice whichever way
        a second record is built. A profile without a physical unit is refused: reference
        geometry must be comparable in physical units, as it is for an imported profile.
        """
        if self._repository.get_profile_metadata(observed_profile_id) is None:
            raise ValueError("Only a catalogued accepted profile can join the reference corpus")
        observed = self._repository.get_observed_profile(observed_profile_id)
        if observed is None:
            raise ValueError("Accepted profile geometry is unavailable")
        if observed.profile.unit in (LengthUnit.PIXEL, LengthUnit.UNITLESS):
            raise ValueError(
                "A profile in pixels cannot join the reference corpus; "
                "calibrate it in a physical unit first"
            )
        if any(
            record.reference.observed_profile_id == observed_profile_id
            for record in self._repository.list_reference_profiles()
        ):
            raise ValueError("Accepted profile is already in the reference corpus")
        reference = ReferenceProfileV2(
            id=self._id_factory(),
            observed_profile_id=observed_profile_id,
            profile=None,
            provenance=Provenance(
                method_id=REFERENCE_LINK_METHOD_ID,
                implementation_id=REFERENCE_LINK_IMPORTER_ID,
                implementation_version=REFERENCE_LINK_VERSION,
                parent_ids=(observed_profile_id,),
                created_at=self._clock(),
            ),
        )
        return self.import_profile(
            reference,
            display_name=display_name,
            source_kind=source_kind,
            source_namespace=source_namespace,
            source_record_id=source_record_id,
            source_citation=source_citation,
            origin_fingerprint=accepted_profile_fingerprint(observed),
            licence_statement=licence_statement,
            importer_id=REFERENCE_LINK_IMPORTER_ID,
            importer_version=REFERENCE_LINK_VERSION,
            tags=tags,
            source_uri=source_uri,
        )

    def get(self, reference_id: EntityId) -> ReferenceProfileRecord | None:
        return self._repository.get_reference_profile(reference_id)

    def list(self) -> tuple[ReferenceProfileRecord, ...]:
        return tuple(
            sorted(
                self._repository.list_reference_profiles(),
                key=lambda item: (item.display_name.casefold(), str(item.id)),
            )
        )


class ExternalRecordService:
    """Link, snapshot and explicitly import selected external record fields."""

    def __init__(
        self,
        repository: ExternalRecordRepository,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def link(
        self,
        owner_id: EntityId,
        owner_kind: LibraryOwnerKind,
        *,
        role: ExternalRecordLinkRole,
        system_id: str,
        system_name: str,
        record_id: str,
        created_method: str,
        persistent_uri: str | None = None,
        record_type: str | None = None,
    ) -> ExternalRecordLink:
        link = ExternalRecordLink(
            id=self._id_factory(),
            owner_id=owner_id,
            owner_kind=owner_kind,
            role=role,
            system_id=system_id.strip(),
            system_name=system_name.strip(),
            record_id=record_id.strip(),
            persistent_uri=None if persistent_uri is None else persistent_uri.strip(),
            record_type=None if record_type is None else record_type.strip(),
            created_method=created_method.strip(),
            created_at=self._clock(),
        )
        self._repository.save_external_record_link(link)
        return link

    def snapshot(
        self,
        link_id: EntityId,
        fields: tuple[AttributedField, ...],
        *,
        display_label: str | None = None,
        external_version: str | None = None,
        external_fingerprint: str | None = None,
        mapping_profile_id: str | None = None,
        mapping_profile_version: str | None = None,
    ) -> tuple[ExternalRecordSnapshot, ExternalRecordChangeProposal | None]:
        if self._repository.get_external_record_link(link_id) is None:
            raise ValueError("External record link does not exist")
        ordered_fields = tuple(sorted(fields, key=lambda field: field.key))
        content = {
            "display_label": display_label,
            "external_version": external_version,
            "external_fingerprint": external_fingerprint,
            "mapping_profile_id": mapping_profile_id,
            "mapping_profile_version": mapping_profile_version,
            "fields": [
                {"key": field.key, "value": field.value, "language": field.language}
                for field in ordered_fields
            ],
        }
        content_hash = hashlib.sha256(
            json.dumps(
                content,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        snapshot = ExternalRecordSnapshot(
            id=self._id_factory(),
            link_id=link_id,
            fields=ordered_fields,
            content_hash=content_hash,
            retrieved_at=self._clock(),
            display_label=None if display_label is None else display_label.strip(),
            external_version=(None if external_version is None else external_version.strip()),
            external_fingerprint=(
                None if external_fingerprint is None else external_fingerprint.strip()
            ),
            mapping_profile_id=(None if mapping_profile_id is None else mapping_profile_id.strip()),
            mapping_profile_version=(
                None if mapping_profile_version is None else mapping_profile_version.strip()
            ),
        )
        previous = self._latest_snapshot(link_id)
        self._repository.save_external_record_snapshot(snapshot)
        if previous is None or previous.content_hash == snapshot.content_hash:
            return snapshot, None
        proposal = ExternalRecordChangeProposal(
            id=self._id_factory(),
            link_id=link_id,
            previous_snapshot_id=previous.id,
            proposed_snapshot_id=snapshot.id,
            changed_field_keys=self._changed_keys(previous, snapshot),
            created_at=self._clock(),
        )
        self._repository.save_external_change_proposal(proposal)
        return snapshot, proposal

    def import_selected_fields(
        self,
        snapshot_id: EntityId,
        field_keys: tuple[str, ...],
    ) -> ExternalAttributedAssertion:
        snapshot = self._repository.get_external_record_snapshot(snapshot_id)
        if snapshot is None:
            raise ValueError("External record snapshot does not exist")
        link = self._repository.get_external_record_link(snapshot.link_id)
        if link is None:
            raise ValueError("External record link does not exist")
        selected_keys = tuple(sorted(set(field_keys)))
        available = {field.key: field for field in snapshot.fields}
        if not selected_keys or any(key not in available for key in selected_keys):
            raise ValueError("Selected fields must exist in the attributed snapshot")
        assertion = ExternalAttributedAssertion(
            id=self._id_factory(),
            owner_id=link.owner_id,
            snapshot_id=snapshot.id,
            fields=tuple(available[key] for key in selected_keys),
            created_at=self._clock(),
        )
        self._repository.save_external_attributed_assertion(assertion)
        return assertion

    def decide_change(
        self,
        proposal_id: EntityId,
        outcome: ChangeDecisionOutcome,
        *,
        note: str | None = None,
    ) -> ExternalRecordChangeDecision:
        decision = ExternalRecordChangeDecision(
            id=self._id_factory(),
            proposal_id=proposal_id,
            outcome=outcome,
            decided_at=self._clock(),
            note=None if note is None else note.strip(),
        )
        self._repository.save_external_change_decision(decision)
        return decision

    def _latest_snapshot(self, link_id: EntityId) -> ExternalRecordSnapshot | None:
        snapshots = self._repository.list_external_record_snapshots(link_id)
        return max(snapshots, key=lambda item: (item.retrieved_at, str(item.id)), default=None)

    @staticmethod
    def _changed_keys(
        previous: ExternalRecordSnapshot,
        proposed: ExternalRecordSnapshot,
    ) -> tuple[str, ...]:
        previous_fields = {field.key: field for field in previous.fields}
        proposed_fields = {field.key: field for field in proposed.fields}
        changed = {
            key
            for key in previous_fields.keys() | proposed_fields.keys()
            if previous_fields.get(key) != proposed_fields.get(key)
        }
        for key, before, after in (
            ("$display_label", previous.display_label, proposed.display_label),
            ("$external_version", previous.external_version, proposed.external_version),
            (
                "$external_fingerprint",
                previous.external_fingerprint,
                proposed.external_fingerprint,
            ),
        ):
            if before != after:
                changed.add(key)
        return tuple(sorted(changed))
