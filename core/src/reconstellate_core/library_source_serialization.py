"""Canonical mappings for external records and imported reference profiles."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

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
    ProfileSubjectAssignmentRevision,
    ReferenceProfileRecord,
    ReferenceProfileSourceKind,
    SubjectRefRevision,
)
from reconstellate_core.serialization import (
    reference_profile_v2_from_dict,
    reference_profile_v2_to_dict,
)


def _required(payload: Mapping[str, Any], name: str, expected: type) -> Any:
    value = payload.get(name)
    if not isinstance(value, expected):
        raise ValueError(f"{name} must be {expected.__name__}")
    return value


def _optional_string(payload: Mapping[str, Any], name: str) -> str | None:
    value = payload.get(name)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{name} must be a string or null")
    return value


def attributed_field_to_dict(field: AttributedField) -> dict[str, Any]:
    return {"key": field.key, "value": field.value, "language": field.language}


def attributed_field_from_dict(payload: Mapping[str, Any]) -> AttributedField:
    return AttributedField(
        key=_required(payload, "key", str),
        value=_required(payload, "value", str),
        language=_optional_string(payload, "language"),
    )


def _fields_from_payload(payload: Mapping[str, Any]) -> tuple[AttributedField, ...]:
    values = _required(payload, "fields", list)
    if any(not isinstance(value, Mapping) for value in values):
        raise ValueError("fields must contain objects")
    return tuple(attributed_field_from_dict(value) for value in values)


def external_record_link_to_dict(value: ExternalRecordLink) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "owner_id": str(value.owner_id),
        "owner_kind": value.owner_kind.value,
        "role": value.role.value,
        "system_id": value.system_id,
        "system_name": value.system_name,
        "record_id": value.record_id,
        "persistent_uri": value.persistent_uri,
        "record_type": value.record_type,
        "created_method": value.created_method,
        "created_at": value.created_at.isoformat(),
    }


def external_record_link_from_dict(payload: Mapping[str, Any]) -> ExternalRecordLink:
    return ExternalRecordLink(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        owner_id=EntityId(_required(payload, "owner_id", str)),
        owner_kind=LibraryOwnerKind(_required(payload, "owner_kind", str)),
        role=ExternalRecordLinkRole(_required(payload, "role", str)),
        system_id=_required(payload, "system_id", str),
        system_name=_required(payload, "system_name", str),
        record_id=_required(payload, "record_id", str),
        persistent_uri=_optional_string(payload, "persistent_uri"),
        record_type=_optional_string(payload, "record_type"),
        created_method=_required(payload, "created_method", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def external_record_snapshot_to_dict(value: ExternalRecordSnapshot) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "link_id": str(value.link_id),
        "fields": [attributed_field_to_dict(field) for field in value.fields],
        "content_hash": value.content_hash,
        "retrieved_at": value.retrieved_at.isoformat(),
        "display_label": value.display_label,
        "external_version": value.external_version,
        "external_fingerprint": value.external_fingerprint,
        "mapping_profile_id": value.mapping_profile_id,
        "mapping_profile_version": value.mapping_profile_version,
    }


def external_record_snapshot_from_dict(
    payload: Mapping[str, Any],
) -> ExternalRecordSnapshot:
    return ExternalRecordSnapshot(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        link_id=EntityId(_required(payload, "link_id", str)),
        fields=_fields_from_payload(payload),
        content_hash=_required(payload, "content_hash", str),
        retrieved_at=datetime.fromisoformat(_required(payload, "retrieved_at", str)),
        display_label=_optional_string(payload, "display_label"),
        external_version=_optional_string(payload, "external_version"),
        external_fingerprint=_optional_string(payload, "external_fingerprint"),
        mapping_profile_id=_optional_string(payload, "mapping_profile_id"),
        mapping_profile_version=_optional_string(payload, "mapping_profile_version"),
    )


def external_record_change_proposal_to_dict(
    value: ExternalRecordChangeProposal,
) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "link_id": str(value.link_id),
        "previous_snapshot_id": str(value.previous_snapshot_id),
        "proposed_snapshot_id": str(value.proposed_snapshot_id),
        "changed_field_keys": list(value.changed_field_keys),
        "created_at": value.created_at.isoformat(),
    }


def external_record_change_proposal_from_dict(
    payload: Mapping[str, Any],
) -> ExternalRecordChangeProposal:
    keys = _required(payload, "changed_field_keys", list)
    if any(not isinstance(value, str) for value in keys):
        raise ValueError("changed_field_keys must contain strings")
    return ExternalRecordChangeProposal(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        link_id=EntityId(_required(payload, "link_id", str)),
        previous_snapshot_id=EntityId(_required(payload, "previous_snapshot_id", str)),
        proposed_snapshot_id=EntityId(_required(payload, "proposed_snapshot_id", str)),
        changed_field_keys=tuple(keys),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def external_record_change_decision_to_dict(
    value: ExternalRecordChangeDecision,
) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "proposal_id": str(value.proposal_id),
        "outcome": value.outcome.value,
        "decided_at": value.decided_at.isoformat(),
        "note": value.note,
    }


def external_record_change_decision_from_dict(
    payload: Mapping[str, Any],
) -> ExternalRecordChangeDecision:
    return ExternalRecordChangeDecision(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        proposal_id=EntityId(_required(payload, "proposal_id", str)),
        outcome=ChangeDecisionOutcome(_required(payload, "outcome", str)),
        decided_at=datetime.fromisoformat(_required(payload, "decided_at", str)),
        note=_optional_string(payload, "note"),
    )


def external_attributed_assertion_to_dict(
    value: ExternalAttributedAssertion,
) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "owner_id": str(value.owner_id),
        "snapshot_id": str(value.snapshot_id),
        "fields": [attributed_field_to_dict(field) for field in value.fields],
        "created_at": value.created_at.isoformat(),
    }


def external_attributed_assertion_from_dict(
    payload: Mapping[str, Any],
) -> ExternalAttributedAssertion:
    return ExternalAttributedAssertion(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        owner_id=EntityId(_required(payload, "owner_id", str)),
        snapshot_id=EntityId(_required(payload, "snapshot_id", str)),
        fields=_fields_from_payload(payload),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def reference_profile_record_to_dict(value: ReferenceProfileRecord) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "reference": reference_profile_v2_to_dict(value.reference),
        "display_name": value.display_name,
        "source_kind": value.source_kind.value,
        "source_namespace": value.source_namespace,
        "source_record_id": value.source_record_id,
        "source_citation": value.source_citation,
        "source_uri": value.source_uri,
        "origin_fingerprint": value.origin_fingerprint,
        "licence_statement": value.licence_statement,
        "importer_id": value.importer_id,
        "importer_version": value.importer_version,
        "tags": list(value.tags),
        "created_at": value.created_at.isoformat(),
    }


def reference_profile_record_from_dict(
    payload: Mapping[str, Any],
) -> ReferenceProfileRecord:
    reference = _required(payload, "reference", dict)
    tags = _required(payload, "tags", list)
    if any(not isinstance(value, str) for value in tags):
        raise ValueError("tags must contain strings")
    return ReferenceProfileRecord(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        reference=reference_profile_v2_from_dict(reference),
        display_name=_required(payload, "display_name", str),
        source_kind=ReferenceProfileSourceKind(_required(payload, "source_kind", str)),
        source_namespace=_required(payload, "source_namespace", str),
        source_record_id=_required(payload, "source_record_id", str),
        source_citation=_required(payload, "source_citation", str),
        source_uri=_optional_string(payload, "source_uri"),
        origin_fingerprint=_required(payload, "origin_fingerprint", str),
        licence_statement=_required(payload, "licence_statement", str),
        importer_id=_required(payload, "importer_id", str),
        importer_version=_required(payload, "importer_version", str),
        tags=tuple(tags),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def subject_ref_revision_to_dict(value: SubjectRefRevision) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "subject_id": str(value.subject_id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "display_name": value.display_name,
        "subject_kind": value.subject_kind,
        "note": value.note,
        "created_at": value.created_at.isoformat(),
    }


def subject_ref_revision_from_dict(payload: Mapping[str, Any]) -> SubjectRefRevision:
    predecessor = _optional_string(payload, "supersedes_revision_id")
    return SubjectRefRevision(
        schema_version=int(_required(payload, "schema_version", int)),
        subject_id=EntityId(_required(payload, "subject_id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=None if predecessor is None else EntityId(predecessor),
        display_name=_required(payload, "display_name", str),
        subject_kind=_optional_string(payload, "subject_kind"),
        note=_optional_string(payload, "note"),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def profile_subject_assignment_to_dict(
    value: ProfileSubjectAssignmentRevision,
) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "assignment_id": str(value.assignment_id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "profile_id": str(value.profile_id),
        "profile_kind": value.profile_kind.value,
        "subject_id": str(value.subject_id),
        "active": value.active,
        "created_at": value.created_at.isoformat(),
    }


def profile_subject_assignment_from_dict(
    payload: Mapping[str, Any],
) -> ProfileSubjectAssignmentRevision:
    predecessor = _optional_string(payload, "supersedes_revision_id")
    return ProfileSubjectAssignmentRevision(
        schema_version=int(_required(payload, "schema_version", int)),
        assignment_id=EntityId(_required(payload, "assignment_id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=None if predecessor is None else EntityId(predecessor),
        profile_id=EntityId(_required(payload, "profile_id", str)),
        profile_kind=LibraryOwnerKind(_required(payload, "profile_kind", str)),
        subject_id=EntityId(_required(payload, "subject_id", str)),
        active=bool(_required(payload, "active", bool)),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )
