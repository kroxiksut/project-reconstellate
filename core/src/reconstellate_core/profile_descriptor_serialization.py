"""Canonical JSON mappings for derived profile feature descriptors."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import LibraryOwnerKind
from reconstellate_core.profile_descriptors import (
    DescriptorValue,
    ProfileFeatureDescriptor,
)
from reconstellate_core.serialization import provenance_from_dict, provenance_to_dict


def _required(
    payload: Mapping[str, Any],
    name: str,
    expected: type | tuple[type, ...],
) -> Any:
    value = payload.get(name)
    if not isinstance(value, expected):
        raise ValueError(f"{name} has an invalid type")
    return value


def profile_feature_descriptor_to_dict(
    value: ProfileFeatureDescriptor,
) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "profile_id": str(value.profile_id),
        "profile_kind": value.profile_kind.value,
        "profile_revision_id": str(value.profile_revision_id),
        "descriptor_name": value.descriptor_name,
        "descriptor_version": value.descriptor_version,
        "values": [{"name": item.name, "value": item.value} for item in value.values],
        "provenance": provenance_to_dict(value.provenance),
    }


def profile_feature_descriptor_from_dict(
    payload: Mapping[str, Any],
) -> ProfileFeatureDescriptor:
    values = _required(payload, "values", list)
    if any(not isinstance(value, Mapping) for value in values):
        raise ValueError("descriptor values must contain objects")
    return ProfileFeatureDescriptor(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        profile_id=EntityId(_required(payload, "profile_id", str)),
        profile_kind=LibraryOwnerKind(_required(payload, "profile_kind", str)),
        profile_revision_id=EntityId(_required(payload, "profile_revision_id", str)),
        descriptor_name=_required(payload, "descriptor_name", str),
        descriptor_version=_required(payload, "descriptor_version", str),
        values=tuple(
            DescriptorValue(
                name=_required(value, "name", str),
                value=float(_required(value, "value", (int, float))),
            )
            for value in values
        ),
        provenance=provenance_from_dict(_required(payload, "provenance", dict)),
    )
