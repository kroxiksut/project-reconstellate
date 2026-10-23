"""Vector-import orchestration and a narrow LIDO 1.1 external-record adapter."""

from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Protocol

from reconstellate_core.geometry2d import Point2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.import_export import (
    AdapterVerificationStatus,
    ExternalAdapterVerification,
    ExternalRecheckResult,
    ExternalRecordLocator,
    ExternalRecordPreview,
    ImportCapabilityStatus,
    ImportedVectorPrimitive,
    LinkedExternalRecord,
    MappedExternalField,
    VectorImportCapability,
    VectorImportPreview,
    VectorImportRequest,
    VectorImportResult,
    VectorPrimitiveKind,
    VectorSourceFormat,
)
from reconstellate_core.library_sources import (
    AttributedField,
    ExternalAttributedAssertion,
    ExternalRecordChangeProposal,
    ExternalRecordLink,
    ExternalRecordLinkRole,
    ExternalRecordSnapshot,
    LibraryOwnerKind,
)
from reconstellate_core.provenance import Parameter, Provenance


class VectorImportBackend(Protocol):
    capability: VectorImportCapability

    def preview(self, request: VectorImportRequest, content: bytes) -> VectorImportPreview: ...


class VectorImportService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_request(
        self,
        source_id: EntityId,
        source_revision_id: EntityId,
        backend: VectorImportBackend,
        parameters: tuple[Parameter, ...] = (),
    ) -> VectorImportRequest:
        capability = backend.capability
        if capability.status is not ImportCapabilityStatus.AVAILABLE:
            raise ValueError(f"Vector importer unavailable: {capability.reason}")
        return VectorImportRequest(
            self._id_factory(),
            source_id,
            source_revision_id,
            capability.source_format,
            capability.backend_id,
            capability.backend_version,
            tuple(sorted(parameters, key=lambda item: item.name)),
            self._clock(),
        )

    def preview(
        self, request: VectorImportRequest, backend: VectorImportBackend, content: bytes
    ) -> VectorImportPreview:
        capability = backend.capability
        identity = (
            capability.source_format,
            capability.backend_id,
            capability.backend_version,
        )
        if identity != (request.source_format, request.backend_id, request.backend_version):
            raise ValueError("Vector preview backend differs from the request snapshot")
        return backend.preview(request, content)

    def commit(
        self,
        request: VectorImportRequest,
        preview: VectorImportPreview,
        selected_primitive_ids: tuple[EntityId, ...],
    ) -> VectorImportResult:
        if preview.request_id != request.id:
            raise ValueError("Vector preview does not belong to the request")
        available = {item.id for item in preview.primitives}
        selected = tuple(sorted(set(selected_primitive_ids), key=str))
        if not selected or not set(selected).issubset(available):
            raise ValueError("Vector import selection contains unknown primitives")
        now = self._clock()
        return VectorImportResult(
            self._id_factory(),
            request.id,
            preview.content_hash,
            selected,
            Provenance(
                "import-export.vector-selection",
                request.backend_id,
                parent_ids=(request.id, *selected),
                implementation_version=request.backend_version,
                parameters=request.parameters,
                created_at=now,
            ),
            now,
        )


class DeterministicVectorImportBackend:
    """Test/reference backend for the SVG/DXF framework using canonical JSON input."""

    def __init__(self, source_format: VectorSourceFormat) -> None:
        if source_format is VectorSourceFormat.CDR:
            raise ValueError("CDR remains a separately researched capability")
        self.capability = VectorImportCapability(
            source_format,
            f"deterministic-{source_format.value}-vector-import",
            "1.0",
            ImportCapabilityStatus.AVAILABLE,
            tuple(sorted(kind.value for kind in VectorPrimitiveKind)),
        )

    def preview(self, request: VectorImportRequest, content: bytes) -> VectorImportPreview:
        payload = json.loads(content.decode("utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("primitives"), list):
            raise ValueError("Deterministic vector fixture requires a primitives array")
        primitives = []
        for raw in payload["primitives"]:
            if not isinstance(raw, dict):
                raise ValueError("Vector primitive must be an object")
            raw_points = raw.get("points")
            if not isinstance(raw_points, list):
                raise ValueError("Vector primitive points must be an array")
            points = tuple(Point2D(float(item[0]), float(item[1])) for item in raw_points)
            primitives.append(
                ImportedVectorPrimitive(
                    EntityId(str(raw["id"])),
                    VectorPrimitiveKind(str(raw["kind"])),
                    points,
                    bool(raw.get("closed", False)),
                    str(raw["id"]),
                )
            )
        digest = hashlib.sha256(content).hexdigest()
        return VectorImportPreview(
            request.id,
            tuple(primitives),
            digest,
            (),
            request.created_at,
        )


def cdr_import_capability() -> VectorImportCapability:
    return VectorImportCapability(
        VectorSourceFormat.CDR,
        "cdr-vector-import",
        "0",
        ImportCapabilityStatus.RESEARCH_ONLY,
        (),
        "CDR parsing is researched separately and has no active baseline importer",
    )


class ExternalRecordSource(Protocol):
    @property
    def available(self) -> bool: ...

    def fetch(self, record_id: str) -> str: ...


class InMemoryExternalRecordSource:
    def __init__(self, records: Mapping[str, str], *, available: bool = True) -> None:
        self.records = dict(records)
        self.available = available

    def fetch(self, record_id: str) -> str:
        if not self.available:
            raise ConnectionError("External record source is unavailable")
        try:
            return self.records[record_id]
        except KeyError as error:
            raise LookupError(f"External record does not exist: {record_id}") from error


class Lido11ExternalRecordAdapter:
    adapter_id = "lido-1.1-readonly"
    adapter_version = "1.0"
    mapping_profile_id = "reconstellate-lido-profile-metadata"
    mapping_profile_version = "1.0"
    supported_field_keys = (
        "culture",
        "earliest_date",
        "latest_date",
        "object_type",
        "repository",
        "title",
    )

    def __init__(
        self,
        source: ExternalRecordSource,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._source = source
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def verify(self) -> ExternalAdapterVerification:
        status = (
            AdapterVerificationStatus.AVAILABLE
            if self._source.available
            else AdapterVerificationStatus.UNAVAILABLE
        )
        diagnostics = () if self._source.available else ("source_unavailable",)
        return ExternalAdapterVerification(
            self.adapter_id,
            self.adapter_version,
            self.mapping_profile_id,
            self.mapping_profile_version,
            status,
            diagnostics,
            self._clock(),
        )

    def preview(self, locator: ExternalRecordLocator) -> ExternalRecordPreview:
        raw = self._source.fetch(locator.record_id)
        root = ET.fromstring(raw)
        if _local_name(root.tag) not in {"lido", "lidoWrap"}:
            raise ValueError("External record is not a LIDO document")
        mapping = {
            "title": ("titleWrap", "titleSet", "appellationValue"),
            "object_type": ("objectWorkTypeWrap", "objectWorkType", "term"),
            "culture": ("eventWrap", "eventSet", "event", "culture", "term"),
            "earliest_date": ("eventDate", "date", "earliestDate"),
            "latest_date": ("eventDate", "date", "latestDate"),
            "repository": (
                "repositoryWrap",
                "repositorySet",
                "repositoryName",
                "legalBodyName",
                "appellationValue",
            ),
        }
        fields = []
        for key, path in mapping.items():
            value = _find_path(root, path)
            if value is not None:
                fields.append(MappedExternalField(key, value, "/".join(path)))
        fields.sort(key=lambda item: item.key)
        if not fields:
            raise ValueError("LIDO record contains no supported profile metadata fields")
        field_map = {item.key: item.value for item in fields}
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        return ExternalRecordPreview(
            locator,
            field_map.get("title", locator.record_id),
            tuple(fields),
            digest,
            self.mapping_profile_id,
            self.mapping_profile_version,
            self._clock(),
        )

    def link(
        self,
        owner_id: EntityId,
        owner_kind: LibraryOwnerKind,
        role: ExternalRecordLinkRole,
        preview: ExternalRecordPreview,
    ) -> LinkedExternalRecord:
        now = self._clock()
        link = ExternalRecordLink(
            self._id_factory(),
            owner_id,
            owner_kind,
            role,
            preview.locator.system_id,
            preview.locator.system_name,
            preview.locator.record_id,
            preview.locator.persistent_uri,
            "lido:object",
            "verified_preview",
            now,
        )
        return LinkedExternalRecord(link, self._snapshot(link.id, preview))

    def import_selected_fields(
        self,
        owner_id: EntityId,
        snapshot: ExternalRecordSnapshot,
        selected_keys: tuple[str, ...],
    ) -> ExternalAttributedAssertion:
        keys = tuple(sorted(set(selected_keys)))
        supported = set(self.supported_field_keys)
        if not keys or not set(keys).issubset(supported):
            raise ValueError("Selected external fields include unsupported mappings")
        fields_by_key = {item.key: item for item in snapshot.fields}
        if not set(keys).issubset(fields_by_key):
            raise ValueError("Selected external fields are absent from the snapshot")
        return ExternalAttributedAssertion(
            self._id_factory(),
            owner_id,
            snapshot.id,
            tuple(fields_by_key[key] for key in keys),
            self._clock(),
        )

    def recheck(
        self,
        link: ExternalRecordLink,
        previous: ExternalRecordSnapshot,
    ) -> ExternalRecheckResult:
        locator = ExternalRecordLocator(
            link.system_id,
            link.system_name,
            link.record_id,
            link.persistent_uri,
        )
        preview = self.preview(locator)
        current = self._snapshot(link.id, preview)
        if current.content_hash == previous.content_hash:
            return ExternalRecheckResult(current, None)
        before = {item.key: item.value for item in previous.fields}
        after = {item.key: item.value for item in current.fields}
        changed = tuple(
            sorted(key for key in set(before) | set(after) if before.get(key) != after.get(key))
        )
        proposal = ExternalRecordChangeProposal(
            self._id_factory(),
            link.id,
            previous.id,
            current.id,
            changed,
            self._clock(),
        )
        return ExternalRecheckResult(current, proposal)

    def _snapshot(
        self, link_id: EntityId, preview: ExternalRecordPreview
    ) -> ExternalRecordSnapshot:
        return ExternalRecordSnapshot(
            self._id_factory(),
            link_id,
            tuple(AttributedField(item.key, item.value, item.language) for item in preview.fields),
            preview.content_hash,
            preview.retrieved_at,
            preview.display_label,
            external_fingerprint=preview.content_hash,
            mapping_profile_id=preview.mapping_profile_id,
            mapping_profile_version=preview.mapping_profile_version,
        )


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find_path(root: ET.Element, path: tuple[str, ...]) -> str | None:
    candidates = [root]
    for name in path:
        descendants = []
        for candidate in candidates:
            descendants.extend(item for item in candidate.iter() if _local_name(item.tag) == name)
        if not descendants:
            return None
        candidates = descendants
    value = candidates[0].text
    return None if value is None or not value.strip() else value.strip()
