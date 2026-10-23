"""Canonical JSON mappings for local profile-library entities."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.identifiers import EntityId
from reconstellate_core.library import (
    LibraryProfileKind,
    LibraryProfileMetadata,
    LibraryReviewStatus,
    ProfileCollectionMembershipRevision,
    ProfileCollectionRevision,
)
from reconstellate_core.units import LengthUnit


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


def _optional_id(payload: Mapping[str, Any], name: str) -> EntityId | None:
    value = _optional_string(payload, name)
    return None if value is None else EntityId(value)


def library_profile_metadata_to_dict(value: LibraryProfileMetadata) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "profile_id": str(value.profile_id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "kind": value.kind.value,
        "display_name": value.display_name,
        "evidence_id": str(value.evidence_id),
        "source_id": str(value.source_id),
        "review_decision_id": str(value.review_decision_id),
        "review_status": value.review_status.value,
        "unit": value.unit.value,
        "coordinate_frame_id": str(value.coordinate_frame_id),
        "tags": list(value.tags),
        "notes": value.notes,
        "created_at": value.created_at.isoformat(),
    }


def library_profile_metadata_from_dict(payload: Mapping[str, Any]) -> LibraryProfileMetadata:
    tags = _required(payload, "tags", list)
    if any(not isinstance(tag, str) for tag in tags):
        raise ValueError("tags must contain strings")
    return LibraryProfileMetadata(
        schema_version=int(_required(payload, "schema_version", int)),
        profile_id=EntityId(_required(payload, "profile_id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=_optional_id(payload, "supersedes_revision_id"),
        kind=LibraryProfileKind(_required(payload, "kind", str)),
        display_name=_required(payload, "display_name", str),
        evidence_id=EntityId(_required(payload, "evidence_id", str)),
        source_id=EntityId(_required(payload, "source_id", str)),
        review_decision_id=EntityId(_required(payload, "review_decision_id", str)),
        review_status=LibraryReviewStatus(_required(payload, "review_status", str)),
        unit=LengthUnit(_required(payload, "unit", str)),
        coordinate_frame_id=EntityId(_required(payload, "coordinate_frame_id", str)),
        tags=tuple(tags),
        notes=_optional_string(payload, "notes"),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def profile_collection_revision_to_dict(value: ProfileCollectionRevision) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "collection_id": str(value.collection_id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "name": value.name,
        "description": value.description,
        "created_at": value.created_at.isoformat(),
    }


def profile_collection_revision_from_dict(
    payload: Mapping[str, Any],
) -> ProfileCollectionRevision:
    return ProfileCollectionRevision(
        schema_version=int(_required(payload, "schema_version", int)),
        collection_id=EntityId(_required(payload, "collection_id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=_optional_id(payload, "supersedes_revision_id"),
        name=_required(payload, "name", str),
        description=_optional_string(payload, "description"),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def profile_collection_membership_to_dict(
    value: ProfileCollectionMembershipRevision,
) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "membership_id": str(value.membership_id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "collection_id": str(value.collection_id),
        "profile_id": str(value.profile_id),
        "active": value.active,
        "created_at": value.created_at.isoformat(),
    }


def profile_collection_membership_from_dict(
    payload: Mapping[str, Any],
) -> ProfileCollectionMembershipRevision:
    return ProfileCollectionMembershipRevision(
        schema_version=int(_required(payload, "schema_version", int)),
        membership_id=EntityId(_required(payload, "membership_id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=_optional_id(payload, "supersedes_revision_id"),
        collection_id=EntityId(_required(payload, "collection_id", str)),
        profile_id=EntityId(_required(payload, "profile_id", str)),
        active=bool(_required(payload, "active", bool)),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )
