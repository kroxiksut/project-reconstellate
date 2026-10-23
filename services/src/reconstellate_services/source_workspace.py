"""Application workflow for registering, checking, and relinking source files."""

from __future__ import annotations

import hashlib
import mimetypes
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from reconstellate_contracts.backends import RasterImageInput, RasterRequest
from reconstellate_core.digitisation import RasterDigitisationRun, RasterProfileCandidate
from reconstellate_core.evidence import RasterProfileEvidence
from reconstellate_core.frames import (
    AxisOrientation2D,
    CoordinateFrame2D,
    CoordinateHandedness2D,
    CoordinateTransform2D,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.pages import RasterisationSnapshot, RasterPageReference
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.raster import (
    CalibrationRevision,
    PixelPoint,
    ProfileSectionSide,
    RasterProfileAxisEvidence,
    RasterRegionRevision,
    RasterRegionRole,
)
from reconstellate_core.review import ProfileReviewDecision, ProfileReviewOutcome
from reconstellate_core.sources import (
    ExternalSource,
    SourceAvailability,
    SourceFingerprint,
)
from reconstellate_core.staleness import (
    RasterEvidenceStaleReason,
    RasterEvidenceState,
    evaluate_raster_evidence_staleness,
)
from reconstellate_core.units import LengthUnit

from reconstellate_services.repositories import (
    ExternalSourceRepository,
    SourceDocumentRepository,
)

MIN_RASTER_REGION_SIZE_PX = 2.0
RASTER_RESULT_CONTRACT_VERSION = "raster-result/v2"


class UnknownExternalSourceError(LookupError):
    """Raised when an external source id is absent from the project."""


class SourceIdentityMismatchError(ValueError):
    """Raised when relinking points at a different file than the registered source."""


class DuplicateExternalSourceError(ValueError):
    """Raised when registration would duplicate content already in the project."""

    def __init__(self, existing_source_id: EntityId) -> None:
        self.existing_source_id = existing_source_id
        super().__init__(f"Source content is already registered: {existing_source_id}")


class UnsupportedSourceMediaError(ValueError):
    """Raised when no page inspection/render adapter supports a source media type."""


@dataclass(frozen=True, slots=True)
class RegionDependencySummary:
    """Read-only impact summary used to guard non-destructive ROI retirement."""

    region_id: EntityId
    axes: int = 0
    calibrations: int = 0
    evidence: int = 0
    runs: int = 0
    candidates: int = 0
    reviews: int = 0
    accepted_profiles: int = 0
    manual_histories: int = 0

    @property
    def total(self) -> int:
        return sum(
            (
                self.axes,
                self.calibrations,
                self.evidence,
                self.runs,
                self.candidates,
                self.reviews,
                self.accepted_profiles,
                self.manual_histories,
            )
        )

    @property
    def has_dependencies(self) -> bool:
        return self.total > 0

    def lines(self) -> tuple[str, ...]:
        labels = (
            ("axes", self.axes),
            ("calibrations", self.calibrations),
            ("raster evidence records", self.evidence),
            ("digitisation runs", self.runs),
            ("candidates", self.candidates),
            ("review decisions", self.reviews),
            ("accepted profiles", self.accepted_profiles),
            ("manual edit histories", self.manual_histories),
        )
        return tuple(f"{label}: {count}" for label, count in labels if count)


class RegionHasDependenciesError(ValueError):
    """Raised when ROI retirement needs explicit confirmation of retained dependants."""

    def __init__(self, summary: RegionDependencySummary) -> None:
        self.summary = summary
        super().__init__("Raster region has dependent evidence or results")


@dataclass(frozen=True, slots=True)
class CalibrationDependencySummary:
    """Read-only impact summary for revising one calibration hypothesis."""

    calibration_id: EntityId
    profile_regions: int = 0
    evidence: int = 0
    runs: int = 0
    candidates: int = 0
    reviews: int = 0
    accepted_profiles: int = 0
    manual_histories: int = 0

    @property
    def total(self) -> int:
        return sum(
            (
                self.profile_regions,
                self.evidence,
                self.runs,
                self.candidates,
                self.reviews,
                self.accepted_profiles,
                self.manual_histories,
            )
        )

    @property
    def has_dependencies(self) -> bool:
        return self.total > 0

    def lines(self) -> tuple[str, ...]:
        labels = (
            ("linked profile ROIs", self.profile_regions),
            ("raster evidence records", self.evidence),
            ("digitisation runs", self.runs),
            ("candidates", self.candidates),
            ("review decisions", self.reviews),
            ("accepted profiles", self.accepted_profiles),
            ("manual edit histories", self.manual_histories),
        )
        return tuple(f"{label}: {count}" for label, count in labels if count)


@dataclass(frozen=True, slots=True)
class CalibrationSelection:
    """Validated, explicit calibration choice for one profile-ROI launch context."""

    page_id: EntityId
    profile_region_id: EntityId
    profile_region_revision_id: EntityId
    calibration_id: EntityId
    calibration_revision_id: EntityId
    scale_region_id: EntityId
    scale_region_revision_id: EntityId


@dataclass(frozen=True, slots=True)
class RasterEvidenceFreshness:
    """Current, non-mutating stale projection for one immutable evidence record."""

    evidence_id: EntityId
    reasons: frozenset[RasterEvidenceStaleReason]

    @property
    def is_stale(self) -> bool:
        return bool(self.reasons)


class CandidateReviewStatus(StrEnum):
    AWAITING = "awaiting"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    STALE = "stale"


@dataclass(frozen=True, slots=True)
class CandidateReviewRecord:
    candidate: RasterProfileCandidate
    run: RasterDigitisationRun
    evidence: RasterProfileEvidence
    coordinate_transform: CoordinateTransform2D
    status: CandidateReviewStatus
    current_decision: ProfileReviewDecision | None
    stale_reasons: frozenset[RasterEvidenceStaleReason]


@dataclass(frozen=True, slots=True)
class CandidateReviewSnapshot:
    record: CandidateReviewRecord
    source_id: EntityId
    coordinate_transform: CoordinateTransform2D
    profile_region: RasterRegionRevision
    axis: RasterProfileAxisEvidence
    raster_bytes: bytes | None
    raster_unavailable_reason: str | None = None

    def __post_init__(self) -> None:
        if (self.raster_bytes is None) != (self.raster_unavailable_reason is not None):
            raise ValueError("Raster bytes and unavailable reason must be mutually exclusive")


class PageContentKind(StrEnum):
    GRAPHICAL = "graphical"
    TEXT = "text"
    MIXED = "mixed"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class PageInspection:
    page_index: int
    pixel_width: int
    pixel_height: int
    content_kind: PageContentKind
    rasterisation: RasterisationSnapshot | None
    thumbnail_bytes: bytes | None = None
    thumbnail_media_type: str | None = None

    def __post_init__(self) -> None:
        if self.page_index < 0 or self.pixel_width <= 0 or self.pixel_height <= 0:
            raise ValueError("Inspected page index/dimensions are invalid")
        if (self.thumbnail_bytes is None) != (self.thumbnail_media_type is None):
            raise ValueError("Thumbnail bytes and media type must be present together")


@dataclass(frozen=True, slots=True)
class DocumentInspection:
    pages: tuple[PageInspection, ...]

    def __post_init__(self) -> None:
        if not self.pages:
            raise ValueError("Document inspection requires at least one page")
        indexes = tuple(page.page_index for page in self.pages)
        if indexes != tuple(range(len(self.pages))):
            raise ValueError("Inspected page indexes must be contiguous and zero-based")


@dataclass(frozen=True, slots=True)
class RenderedPage:
    page_index: int
    pixel_width: int
    pixel_height: int
    media_type: str
    image_bytes: bytes

    def __post_init__(self) -> None:
        if self.page_index < 0 or self.pixel_width <= 0 or self.pixel_height <= 0:
            raise ValueError("Rendered page index/dimensions are invalid")
        if not self.media_type.startswith("image/") or not self.image_bytes:
            raise ValueError("Rendered page requires non-empty image bytes")


class SourceDocumentAdapter(Protocol):
    def inspect(self, path: Path) -> DocumentInspection: ...

    def render(
        self,
        path: Path,
        page_index: int,
        rasterisation: RasterisationSnapshot | None,
    ) -> RenderedPage: ...


@dataclass(frozen=True, slots=True)
class PreparedSource:
    source: ExternalSource
    inspection: DocumentInspection


@dataclass(frozen=True, slots=True)
class PreparedPageRender:
    source: ExternalSource
    page: RasterPageReference


class SourceInspector:
    """Read inspection metadata without copying source bytes into a project."""

    def inspect(self, path: Path, *, source_uri: str | None = None) -> ExternalSource:
        resolved_path = path.expanduser().resolve(strict=True)
        if not resolved_path.is_file():
            raise ValueError(f"External source must be a file: {resolved_path}")
        stat = resolved_path.stat()
        fingerprint = SourceFingerprint(
            sha256=_sha256(resolved_path),
            byte_size=stat.st_size,
            modified_at=datetime.fromtimestamp(stat.st_mtime, UTC),
        )
        media_type = (
            "application/vnd.corel-draw"
            if resolved_path.suffix.casefold() == ".cdr"
            else mimetypes.guess_type(resolved_path.name)[0] or "application/octet-stream"
        )
        return ExternalSource(
            id=EntityId.new(),
            path=str(resolved_path),
            fingerprint=fingerprint,
            media_type=media_type,
            availability=SourceAvailability.AVAILABLE,
            source_uri=source_uri,
        )

    def check(self, source: ExternalSource) -> ExternalSource:
        path = Path(source.path)
        if not path.is_file():
            return replace(source, availability=SourceAvailability.MISSING)
        inspected = self.inspect(path, source_uri=source.source_uri)
        availability = (
            SourceAvailability.AVAILABLE
            if inspected.fingerprint.matches_content(source.fingerprint)
            else SourceAvailability.CHANGED
        )
        return replace(source, availability=availability)


class SourceWorkspaceService:
    """Project-facing source lifecycle; all writes go through a repository port."""

    def __init__(
        self, repository: ExternalSourceRepository, inspector: SourceInspector | None = None
    ) -> None:
        self._repository = repository
        self._inspector = inspector or SourceInspector()

    def register(self, path: Path, *, source_uri: str | None = None) -> ExternalSource:
        source = self._inspector.inspect(path, source_uri=source_uri)
        self._repository.save(source)
        return source

    def check(self, source_id: EntityId) -> ExternalSource:
        source = self._get_required(source_id)
        checked_source = self._inspector.check(source)
        self._repository.save(checked_source)
        return checked_source

    def relink(self, source_id: EntityId, candidate_path: Path) -> ExternalSource:
        source = self._get_required(source_id)
        candidate = self._inspector.inspect(candidate_path, source_uri=source.source_uri)
        if not candidate.fingerprint.matches_content(source.fingerprint):
            raise SourceIdentityMismatchError(
                "Relinked file fingerprint does not match the registered external source"
            )
        prior_paths = tuple(
            path for path in (source.path, *source.prior_paths) if path != candidate.path
        )
        relinked_source = replace(
            source,
            path=candidate.path,
            availability=SourceAvailability.AVAILABLE,
            prior_paths=prior_paths,
        )
        self._repository.save(relinked_source)
        return relinked_source

    def list_sources(self) -> tuple[ExternalSource, ...]:
        """Return registered sources without exposing the repository to adapters."""

        return tuple(
            source
            for source_id in self._repository.list_ids()
            if (source := self._repository.get(source_id)) is not None
        )

    def get_source(self, source_id: EntityId) -> ExternalSource:
        """Return persisted source state without checking or hashing the external file."""

        return self._get_required(source_id)

    def _get_required(self, source_id: EntityId) -> ExternalSource:
        source = self._repository.get(source_id)
        if source is None:
            raise UnknownExternalSourceError(f"External source not found: {source_id}")
        return source


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class SourcePageWorkspaceService:
    """Prepare selected pages and immutable raster annotations without decoding in UI."""

    def __init__(
        self,
        repository: SourceDocumentRepository,
        adapters: Mapping[str, SourceDocumentAdapter],
        inspector: SourceInspector | None = None,
    ) -> None:
        self._repository = repository
        self._adapters = dict(adapters)
        self._inspector = inspector or SourceInspector()

    def supported_media_types(self) -> tuple[str, ...]:
        return tuple(sorted(self._adapters))

    def prepare(self, path: Path, *, source_uri: str | None = None) -> PreparedSource:
        source = self._inspector.inspect(path, source_uri=source_uri)
        inspection = self._adapter(source.media_type).inspect(Path(source.path))
        return PreparedSource(source, inspection)

    def register_selected_pages(
        self,
        prepared: PreparedSource,
        selected_page_indexes: tuple[int, ...],
    ) -> tuple[RasterPageReference, ...]:
        duplicate = next(
            (
                source
                for source in self.list_sources()
                if source.fingerprint.matches_content(prepared.source.fingerprint)
            ),
            None,
        )
        if duplicate is not None:
            raise DuplicateExternalSourceError(duplicate.id)
        pages = self._make_pages(prepared.source, prepared.inspection, selected_page_indexes)
        self._repository.save_source_with_pages(prepared.source, pages)
        return pages

    def add_selected_pages(
        self,
        source_id: EntityId,
        selected_page_indexes: tuple[int, ...],
    ) -> tuple[RasterPageReference, ...]:
        source = self._get_source(source_id)
        checked = self._inspector.check(source)
        if checked.availability is not SourceAvailability.AVAILABLE:
            raise ValueError("Source must be available and content-identical before adding pages")
        inspection = self._adapter(source.media_type).inspect(Path(source.path))
        pages = self._make_pages(source, inspection, selected_page_indexes)
        self._repository.add_pages(source_id, pages)
        return pages

    def prepare_additional_pages(self, source_id: EntityId) -> PreparedSource:
        source = self._get_source(source_id)
        checked = self._inspector.check(source)
        if checked.availability is not SourceAvailability.AVAILABLE:
            raise ValueError("Source must be available and content-identical before adding pages")
        inspection = self._adapter(source.media_type).inspect(Path(source.path))
        return PreparedSource(source, inspection)

    def render_page(self, page_id: EntityId) -> RenderedPage:
        return self.render_prepared_page(self.prepare_page_render(page_id))

    def prepare_page_render(self, page_id: EntityId) -> PreparedPageRender:
        page = self._repository.get_page(page_id)
        if page is None:
            raise UnknownExternalSourceError(f"Raster page not found: {page_id}")
        source = self._get_source(page.source_id)
        return PreparedPageRender(source, page)

    def render_prepared_page(self, prepared: PreparedPageRender) -> RenderedPage:
        source = prepared.source
        page = prepared.page
        if self._inspector.check(source).availability is not SourceAvailability.AVAILABLE:
            raise ValueError("Source page cannot be rendered while its source is unavailable")
        return self._adapter(source.media_type).render(
            Path(source.path), page.page_index, page.rasterisation
        )

    def list_pages(self, source_id: EntityId) -> tuple[RasterPageReference, ...]:
        self._get_source(source_id)
        return self._repository.list_pages(source_id)

    def get_source(self, source_id: EntityId) -> ExternalSource:
        """Return persisted source state without performing an implicit health check."""

        return self._get_source(source_id)

    def get_page(self, page_id: EntityId) -> RasterPageReference:
        """Return one persisted page identity through the application-service boundary."""

        page = self._repository.get_page(page_id)
        if page is None:
            raise UnknownExternalSourceError(f"Raster page not found: {page_id}")
        return page

    def list_sources(self) -> tuple[ExternalSource, ...]:
        """Return registered sources for shell presentation."""

        return tuple(
            source
            for source_id in self._repository.list_ids()
            if (source := self._repository.get(source_id)) is not None
        )

    def list_active_regions(self, page_id: EntityId) -> tuple[RasterRegionRevision, ...]:
        if self._repository.get_page(page_id) is None:
            raise UnknownExternalSourceError(f"Raster page not found: {page_id}")
        return self._repository.list_active_regions(page_id)

    def list_current_axes(self, page_id: EntityId) -> tuple[RasterProfileAxisEvidence, ...]:
        if self._repository.get_page(page_id) is None:
            raise UnknownExternalSourceError(f"Raster page not found: {page_id}")
        return self._repository.list_current_axes(page_id)

    def list_current_calibrations(self, page_id: EntityId) -> tuple[CalibrationRevision, ...]:
        if self._repository.get_page(page_id) is None:
            raise UnknownExternalSourceError(f"Raster page not found: {page_id}")
        return self._repository.list_current_calibrations(page_id)

    def list_calibration_revisions(
        self, calibration_id: EntityId
    ) -> tuple[CalibrationRevision, ...]:
        return self._repository.list_calibration_revisions(calibration_id)

    def check_source(self, source_id: EntityId) -> ExternalSource:
        return SourceWorkspaceService(self._repository, self._inspector).check(source_id)

    def relink_source(self, source_id: EntityId, candidate_path: Path) -> ExternalSource:
        return SourceWorkspaceService(self._repository, self._inspector).relink(
            source_id, candidate_path
        )

    def create_region(
        self,
        page_id: EntityId,
        role: RasterRegionRole,
        top_left: PixelPoint,
        bottom_right: PixelPoint,
        label: str | None = None,
    ) -> RasterRegionRevision:
        top_left, bottom_right = self._validated_region_bounds(page_id, top_left, bottom_right)
        region = RasterRegionRevision(
            region_id=EntityId.new(),
            revision_id=EntityId.new(),
            page_id=page_id,
            role=role,
            top_left=top_left,
            bottom_right=bottom_right,
            revision=1,
            label=label,
        )
        self._repository.append_region_revision(region, None)
        return region

    def revise_region(
        self,
        current_revision_id: EntityId,
        top_left: PixelPoint,
        bottom_right: PixelPoint,
        label: str | None = None,
    ) -> RasterRegionRevision:
        current = self._repository.get_region_revision(current_revision_id)
        if current is None:
            raise ValueError("Raster region revision does not exist")
        if self._repository.is_region_retired(current.region_id):
            raise ValueError("Retired raster region cannot be revised")
        top_left, bottom_right = self._validated_region_bounds(
            current.page_id, top_left, bottom_right
        )
        revised = replace(
            current,
            revision_id=EntityId.new(),
            top_left=top_left,
            bottom_right=bottom_right,
            revision=current.revision + 1,
            label=current.label if label is None else label,
            supersedes_revision_id=current.revision_id,
        )
        self._repository.append_region_revision(revised, current.revision_id)
        return revised

    def rename_region(self, current_revision_id: EntityId, label: str) -> RasterRegionRevision:
        current = self._get_current_region(current_revision_id)
        return self.revise_region(
            current.revision_id,
            current.top_left,
            current.bottom_right,
            label,
        )

    def duplicate_region(
        self,
        current_revision_id: EntityId,
        label: str | None = None,
    ) -> RasterRegionRevision:
        current = self._get_current_region(current_revision_id)
        if label is None:
            existing_labels = {
                region.label for region in self.list_active_regions(current.page_id) if region.label
            }
            base = f"{current.label or current.role.value.title()} copy"
            label = base
            sequence = 2
            while label in existing_labels:
                label = f"{base} {sequence}"
                sequence += 1
        return self.create_region(
            current.page_id,
            current.role,
            current.top_left,
            current.bottom_right,
            label,
        )

    def nudge_region(
        self,
        current_revision_id: EntityId,
        delta_x: float,
        delta_y: float,
    ) -> RasterRegionRevision:
        current = self._get_current_region(current_revision_id)
        page = self.get_page(current.page_id)
        width = current.bottom_right.x - current.top_left.x
        height = current.bottom_right.y - current.top_left.y
        left = min(max(current.top_left.x + delta_x, 0.0), page.pixel_width - width)
        top = min(max(current.top_left.y + delta_y, 0.0), page.pixel_height - height)
        return self.revise_region(
            current.revision_id,
            PixelPoint(left, top),
            PixelPoint(left + width, top + height),
        )

    def region_dependency_summary(self, current_revision_id: EntityId) -> RegionDependencySummary:
        current = self._get_current_region(current_revision_id)
        counts = self._repository.region_dependency_counts(current.region_id)
        return RegionDependencySummary(
            region_id=current.region_id,
            axes=counts.get("axes", 0),
            calibrations=counts.get("calibrations", 0),
            evidence=counts.get("evidence", 0),
            runs=counts.get("runs", 0),
            candidates=counts.get("candidates", 0),
            reviews=counts.get("reviews", 0),
            accepted_profiles=counts.get("accepted_profiles", 0),
            manual_histories=counts.get("manual_histories", 0),
        )

    def retire_region(
        self,
        current_revision_id: EntityId,
        *,
        confirm_dependencies: bool = False,
    ) -> RasterRegionRevision:
        current = self._get_current_region(current_revision_id)
        summary = self.region_dependency_summary(current_revision_id)
        if summary.has_dependencies and not confirm_dependencies:
            raise RegionHasDependenciesError(summary)
        self._repository.retire_region(current.region_id, current.revision_id, datetime.now(UTC))
        return current

    def _get_current_region(self, current_revision_id: EntityId) -> RasterRegionRevision:
        current = self._repository.get_region_revision(current_revision_id)
        if current is None:
            raise ValueError("Raster region revision does not exist")
        revisions = self._repository.list_region_revisions(current.region_id)
        if not revisions or revisions[-1].revision_id != current_revision_id:
            raise ValueError("Only the current raster region revision can be changed")
        if self._repository.is_region_retired(current.region_id):
            raise ValueError("Retired raster region cannot be changed")
        return current

    def _validated_region_bounds(
        self,
        page_id: EntityId,
        first: PixelPoint,
        second: PixelPoint,
    ) -> tuple[PixelPoint, PixelPoint]:
        page = self.get_page(page_id)
        left = min(max(min(first.x, second.x), 0.0), float(page.pixel_width))
        top = min(max(min(first.y, second.y), 0.0), float(page.pixel_height))
        right = min(max(max(first.x, second.x), 0.0), float(page.pixel_width))
        bottom = min(max(max(first.y, second.y), 0.0), float(page.pixel_height))
        if right - left < MIN_RASTER_REGION_SIZE_PX or bottom - top < MIN_RASTER_REGION_SIZE_PX:
            raise ValueError(
                f"Raster region must be at least {MIN_RASTER_REGION_SIZE_PX:g}×"
                f"{MIN_RASTER_REGION_SIZE_PX:g} pixels after page clamping"
            )
        return PixelPoint(left, top), PixelPoint(right, bottom)

    def define_axis(
        self,
        profile_region: RasterRegionRevision,
        pixel_start: PixelPoint,
        pixel_end: PixelPoint,
        section_side: ProfileSectionSide,
        provenance: Provenance,
    ) -> RasterProfileAxisEvidence:
        if profile_region.role is not RasterRegionRole.PROFILE:
            raise ValueError("Profile axis requires a profile ROI")
        axis = RasterProfileAxisEvidence(
            axis_id=EntityId.new(),
            revision_id=EntityId.new(),
            page_id=profile_region.page_id,
            profile_region_id=profile_region.region_id,
            profile_region_revision_id=profile_region.revision_id,
            pixel_start=pixel_start,
            pixel_end=pixel_end,
            section_side=section_side,
            revision=1,
            provenance=provenance,
        )
        self._repository.append_axis_revision(axis, None)
        return axis

    def define_calibration(
        self,
        scale_region: RasterRegionRevision,
        pixel_start: PixelPoint,
        pixel_end: PixelPoint,
        real_length: float,
        unit: LengthUnit,
        real_length_uncertainty: float | None = None,
    ) -> CalibrationRevision:
        if scale_region.role is not RasterRegionRole.SCALE:
            raise ValueError("Calibration requires a scale ROI")
        calibration = CalibrationRevision(
            calibration_id=EntityId.new(),
            revision_id=EntityId.new(),
            page_id=scale_region.page_id,
            scale_region_id=scale_region.region_id,
            scale_region_revision_id=scale_region.revision_id,
            pixel_start=pixel_start,
            pixel_end=pixel_end,
            real_length=real_length,
            unit=unit,
            revision=1,
            real_length_uncertainty=real_length_uncertainty,
        )
        self._repository.append_calibration_revision(calibration, None)
        return calibration

    def revise_calibration(
        self,
        current_revision_id: EntityId,
        scale_region: RasterRegionRevision,
        pixel_start: PixelPoint,
        pixel_end: PixelPoint,
        real_length: float,
        unit: LengthUnit,
        real_length_uncertainty: float | None = None,
    ) -> CalibrationRevision:
        current = self._repository.get_calibration_revision(current_revision_id)
        if current is None:
            raise ValueError("Calibration revision does not exist")
        revisions = self._repository.list_calibration_revisions(current.calibration_id)
        if not revisions or revisions[-1].revision_id != current_revision_id:
            raise ValueError("Only the current calibration revision can be revised")
        if scale_region.region_id != current.scale_region_id:
            raise ValueError("Calibration cannot be moved to another scale ROI")
        revised = replace(
            current,
            revision_id=EntityId.new(),
            page_id=scale_region.page_id,
            scale_region_revision_id=scale_region.revision_id,
            pixel_start=pixel_start,
            pixel_end=pixel_end,
            real_length=real_length,
            unit=unit,
            revision=current.revision + 1,
            real_length_uncertainty=real_length_uncertainty,
            supersedes_revision_id=current.revision_id,
        )
        self._repository.append_calibration_revision(revised, current.revision_id)
        return revised

    def revise_calibration_segment(
        self,
        current_revision_id: EntityId,
        scale_region: RasterRegionRevision,
        pixel_start: PixelPoint,
        pixel_end: PixelPoint,
    ) -> CalibrationRevision:
        """Revise only measurement geometry, preserving the interpreted value."""

        current = self._get_current_calibration(current_revision_id)
        return self.revise_calibration(
            current.revision_id,
            scale_region,
            pixel_start,
            pixel_end,
            current.real_length,
            current.unit,
            current.real_length_uncertainty,
        )

    def revise_calibration_value(
        self,
        current_revision_id: EntityId,
        scale_region: RasterRegionRevision,
        real_length: float,
        unit: LengthUnit,
        real_length_uncertainty: float | None = None,
    ) -> CalibrationRevision:
        """Revise only physical interpretation, preserving segment geometry."""

        current = self._get_current_calibration(current_revision_id)
        return self.revise_calibration(
            current.revision_id,
            scale_region,
            current.pixel_start,
            current.pixel_end,
            real_length,
            unit,
            real_length_uncertainty,
        )

    def duplicate_calibration(self, current_revision_id: EntityId) -> CalibrationRevision:
        """Create an independent alternative hypothesis with copied values."""

        current = self._get_current_calibration(current_revision_id)
        scale_region = self._repository.get_region_revision(current.scale_region_revision_id)
        if scale_region is None:
            raise ValueError("Calibration scale ROI revision does not exist")
        return self.define_calibration(
            scale_region,
            current.pixel_start,
            current.pixel_end,
            current.real_length,
            current.unit,
            current.real_length_uncertainty,
        )

    def calibration_dependency_summary(
        self, current_revision_id: EntityId
    ) -> CalibrationDependencySummary:
        current = self._get_current_calibration(current_revision_id)
        counts = self._repository.calibration_dependency_counts(current.calibration_id)
        return CalibrationDependencySummary(
            calibration_id=current.calibration_id,
            profile_regions=counts.get("profile_regions", 0),
            evidence=counts.get("evidence", 0),
            runs=counts.get("runs", 0),
            candidates=counts.get("candidates", 0),
            reviews=counts.get("reviews", 0),
            accepted_profiles=counts.get("accepted_profiles", 0),
            manual_histories=counts.get("manual_histories", 0),
        )

    def prepare_calibration_selection(
        self,
        profile_region_revision_id: EntityId,
        calibration_revision_id: EntityId,
    ) -> CalibrationSelection:
        """Validate an explicit same-page calibration choice without persisting UI state."""

        profile_region = self._repository.get_region_revision(profile_region_revision_id)
        if profile_region is None:
            raise ValueError("Profile ROI revision does not exist")
        if profile_region.role is not RasterRegionRole.PROFILE:
            raise ValueError("Calibration can only be linked to a profile ROI")
        profile_revisions = self._repository.list_region_revisions(profile_region.region_id)
        if (
            not profile_revisions
            or profile_revisions[-1].revision_id != profile_region_revision_id
            or self._repository.is_region_retired(profile_region.region_id)
        ):
            raise ValueError("Calibration can only be linked to a current active profile ROI")
        calibration = self._get_current_calibration(calibration_revision_id)
        if calibration.page_id != profile_region.page_id:
            raise ValueError("Calibration and profile ROI must belong to the same source page")
        scale_region = self._repository.get_region_revision(calibration.scale_region_revision_id)
        if (
            scale_region is None
            or scale_region.role is not RasterRegionRole.SCALE
            or scale_region.page_id != calibration.page_id
            or scale_region.region_id != calibration.scale_region_id
        ):
            raise ValueError("Calibration scale ROI context is incomplete or inconsistent")
        return CalibrationSelection(
            profile_region.page_id,
            profile_region.region_id,
            profile_region.revision_id,
            calibration.calibration_id,
            calibration.revision_id,
            calibration.scale_region_id,
            calibration.scale_region_revision_id,
        )

    def evaluate_raster_evidence_freshness(self, evidence_id: EntityId) -> RasterEvidenceFreshness:
        evidence = self._repository.get_raster_evidence(evidence_id)
        if evidence is None:
            raise ValueError("Raster evidence does not exist")
        source = self._get_source(evidence.source_id)
        region_revisions = self._repository.list_region_revisions(evidence.profile_region_id)
        axis_revisions = self._repository.list_axis_revisions(evidence.axis_id)
        if not region_revisions or not axis_revisions:
            raise ValueError("Raster evidence dependencies are incomplete")
        calibration_revision_id = None
        if evidence.calibration_id is not None:
            calibration_revisions = self._repository.list_calibration_revisions(
                evidence.calibration_id
            )
            if not calibration_revisions:
                raise ValueError("Raster evidence calibration history is incomplete")
            calibration_revision_id = calibration_revisions[-1].revision_id
        recorded = RasterEvidenceState(
            evidence.source_fingerprint,
            evidence.page_id,
            evidence.profile_region_revision_id,
            evidence.calibration_revision_id,
            evidence.axis_revision_id,
            RASTER_RESULT_CONTRACT_VERSION,
        )
        current = RasterEvidenceState(
            source.fingerprint,
            evidence.page_id,
            region_revisions[-1].revision_id,
            calibration_revision_id,
            axis_revisions[-1].revision_id,
            RASTER_RESULT_CONTRACT_VERSION,
        )
        return RasterEvidenceFreshness(
            evidence.id,
            evaluate_raster_evidence_staleness(recorded, current),
        )

    def list_page_evidence_freshness(
        self, page_id: EntityId
    ) -> tuple[RasterEvidenceFreshness, ...]:
        return tuple(
            self.evaluate_raster_evidence_freshness(evidence.id)
            for evidence in self._repository.list_raster_evidence(page_id)
        )

    def list_candidate_reviews(
        self,
        page_id: EntityId,
        *,
        include_rejected: bool = False,
    ) -> tuple[CandidateReviewRecord, ...]:
        """Return deterministic persisted candidates and current review projections."""

        records: list[CandidateReviewRecord] = []
        for evidence in self._repository.list_raster_evidence(page_id):
            freshness = self.evaluate_raster_evidence_freshness(evidence.id)
            transform = self._repository.get_coordinate_transform(evidence.coordinate_transform_id)
            if transform is None:
                raise ValueError("Candidate review coordinate transform is missing")
            for run in self._repository.list_runs(evidence.id):
                for candidate in self._repository.list_candidates(run.id):
                    decisions = self._repository.list_review_decisions(candidate.id)
                    current = None if not decisions else decisions[-1]
                    if freshness.is_stale:
                        status = CandidateReviewStatus.STALE
                    elif current is None:
                        status = CandidateReviewStatus.AWAITING
                    elif current.outcome is ProfileReviewOutcome.ACCEPTED:
                        status = CandidateReviewStatus.ACCEPTED
                    else:
                        status = CandidateReviewStatus.REJECTED
                    if status is CandidateReviewStatus.REJECTED and not include_rejected:
                        continue
                    records.append(
                        CandidateReviewRecord(
                            candidate,
                            run,
                            evidence,
                            transform,
                            status,
                            current,
                            freshness.reasons,
                        )
                    )
        return tuple(
            sorted(
                records,
                key=lambda item: (
                    item.run.completed_at,
                    item.candidate.rank,
                    str(item.candidate.id),
                ),
            )
        )

    def prepare_candidate_review(self, candidate_id: EntityId) -> CandidateReviewSnapshot:
        candidate = self._repository.get_candidate(candidate_id)
        if candidate is None:
            raise ValueError("Raster profile candidate does not exist")
        evidence = self._repository.get_raster_evidence(candidate.evidence_id)
        run = self._repository.get_run(candidate.run_id)
        if evidence is None or run is None:
            raise ValueError("Candidate evidence or digitisation run is incomplete")
        record = next(
            (
                item
                for item in self.list_candidate_reviews(
                    evidence.page_id,
                    include_rejected=True,
                )
                if item.candidate.id == candidate.id
            ),
            None,
        )
        if record is None:
            raise ValueError("Candidate review projection is unavailable")
        region = self._repository.get_region_revision(evidence.profile_region_revision_id)
        axis = self._repository.get_axis_revision(evidence.axis_revision_id)
        if region is None or axis is None:
            raise ValueError("Candidate review coordinate/evidence graph is incomplete")
        source = self._get_source(evidence.source_id)
        raster_bytes: bytes | None = None
        unavailable: str | None = None
        if source.availability is not SourceAvailability.AVAILABLE:
            unavailable = f"Source is {source.availability.value}; raster preview is unavailable"
        else:
            try:
                raster_bytes = self.render_page(evidence.page_id).image_bytes
            except (OSError, ValueError) as error:
                unavailable = f"Raster preview is unavailable: {error}"
        return CandidateReviewSnapshot(
            record,
            evidence.source_id,
            record.coordinate_transform,
            region,
            axis,
            raster_bytes,
            unavailable,
        )

    def _get_current_calibration(self, current_revision_id: EntityId) -> CalibrationRevision:
        current = self._repository.get_calibration_revision(current_revision_id)
        if current is None:
            raise ValueError("Calibration revision does not exist")
        revisions = self._repository.list_calibration_revisions(current.calibration_id)
        if not revisions or revisions[-1].revision_id != current_revision_id:
            raise ValueError("Only the current calibration revision can be revised")
        return current

    def revise_axis(
        self,
        current_revision_id: EntityId,
        profile_region: RasterRegionRevision,
        pixel_start: PixelPoint,
        pixel_end: PixelPoint,
        section_side: ProfileSectionSide,
        provenance: Provenance,
    ) -> RasterProfileAxisEvidence:
        current = self._repository.get_axis_revision(current_revision_id)
        if current is None:
            raise ValueError("Raster profile axis revision does not exist")
        revisions = self._repository.list_axis_revisions(current.axis_id)
        if not revisions or revisions[-1].revision_id != current_revision_id:
            raise ValueError("Only the current raster profile axis revision can be revised")
        if profile_region.region_id != current.profile_region_id:
            raise ValueError("Raster profile axis cannot be moved to another profile ROI")
        revised = replace(
            current,
            revision_id=EntityId.new(),
            page_id=profile_region.page_id,
            profile_region_revision_id=profile_region.revision_id,
            pixel_start=pixel_start,
            pixel_end=pixel_end,
            section_side=section_side,
            revision=current.revision + 1,
            provenance=provenance,
            supersedes_revision_id=current.revision_id,
        )
        self._repository.append_axis_revision(revised, current.revision_id)
        return revised

    def build_raster_request(
        self,
        evidence: RasterProfileEvidence,
        rendered_page: RenderedPage,
        parameters: tuple[Parameter, ...] = (),
        *,
        persist_evidence: bool = True,
    ) -> RasterRequest:
        if persist_evidence:
            self._repository.save_raster_evidence(evidence)
        page = self._repository.get_page(evidence.page_id)
        region = self._repository.get_region_revision(evidence.profile_region_revision_id)
        axis = self._repository.get_axis_revision(evidence.axis_revision_id)
        profile_frame = self._repository.get_frame(evidence.profile_frame_id)
        transform = self._repository.get_coordinate_transform(evidence.coordinate_transform_id)
        if page is None or region is None or axis is None:
            raise ValueError("Raster request evidence graph is incomplete")
        if profile_frame is None or transform is None:
            raise ValueError("Raster request coordinate graph is incomplete")
        if (
            rendered_page.page_index != page.page_index
            or rendered_page.pixel_width != page.pixel_width
            or rendered_page.pixel_height != page.pixel_height
        ):
            raise ValueError("Rendered raster does not match its persisted page identity")
        return RasterRequest(
            evidence_id=evidence.id,
            page_id=evidence.page_id,
            profile_region_revision_id=evidence.profile_region_revision_id,
            axis_revision_id=evidence.axis_revision_id,
            raster_frame_id=evidence.raster_frame_id,
            profile_frame_id=evidence.profile_frame_id,
            coordinate_transform=transform,
            profile_unit=profile_frame.unit,
            raster=RasterImageInput(
                rendered_page.pixel_width,
                rendered_page.pixel_height,
                rendered_page.media_type,
                rendered_page.image_bytes,
            ),
            region_top_left=region.top_left,
            region_bottom_right=region.bottom_right,
            axis_start=axis.pixel_start,
            axis_end=axis.pixel_end,
            section_side=axis.section_side,
            parameters=parameters,
        )

    def freeze_raster_request(
        self,
        *,
        profile_region_revision_id: EntityId,
        axis_revision_id: EntityId,
        calibration_revision_id: EntityId | None,
        pixel_only: bool,
        rendered_page: RenderedPage,
        parameters: tuple[Parameter, ...] = (),
    ) -> RasterRequest:
        """Persist an exact evidence graph and return its immutable execution request."""

        region = self._repository.get_region_revision(profile_region_revision_id)
        axis = self._repository.get_axis_revision(axis_revision_id)
        if region is None or region.role is not RasterRegionRole.PROFILE:
            raise ValueError("Raster request requires an existing profile ROI revision")
        if axis is None or (
            axis.page_id != region.page_id
            or axis.profile_region_id != region.region_id
            or axis.profile_region_revision_id != region.revision_id
        ):
            raise ValueError("Raster request axis does not belong to the exact profile ROI")
        calibration = None
        if calibration_revision_id is not None:
            calibration = self._repository.get_calibration_revision(calibration_revision_id)
            if calibration is None or calibration.page_id != region.page_id:
                raise ValueError("Raster request calibration does not belong to the profile page")
        if (calibration is None) == (not pixel_only):
            raise ValueError("Raster request must choose calibration or pixel-only mode")
        page = self.get_page(region.page_id)
        source = self.get_source(page.source_id)
        scale = 1.0 if calibration is None else calibration.units_per_pixel
        profile_unit = LengthUnit.PIXEL if calibration is None else calibration.unit
        raster_frame = CoordinateFrame2D(
            EntityId.new(),
            LengthUnit.PIXEL,
            AxisOrientation2D.IMAGE_Y_DOWN,
            CoordinateHandedness2D.LEFT_HANDED,
        )
        profile_frame = CoordinateFrame2D(
            EntityId.new(),
            profile_unit,
            AxisOrientation2D.CARTESIAN_Y_UP,
            CoordinateHandedness2D.RIGHT_HANDED,
            raster_frame.id,
        )
        uncertainty = (
            Uncertainty(note="Pixel-only coordinates; no physical calibration uncertainty.")
            if calibration is None
            else Uncertainty(
                standard_deviation=(
                    None
                    if calibration.real_length_uncertainty is None
                    else calibration.real_length_uncertainty / calibration.pixel_length
                ),
                note="Scale uncertainty expressed in physical units per pixel.",
            )
        )
        calibration_parents = () if calibration is None else (calibration.revision_id,)
        transform = CoordinateTransform2D(
            EntityId.new(),
            raster_frame.id,
            profile_frame.id,
            scale,
            0.0,
            0.0,
            -scale,
            0.0,
            rendered_page.pixel_height * scale,
            Provenance(
                "raster.pixel-to-profile",
                "reconstellate-services",
                parent_ids=(page.id, *calibration_parents),
                parameters=(Parameter("units_per_pixel", scale),),
                uncertainty=uncertainty,
            ),
        )
        evidence = RasterProfileEvidence(
            EntityId.new(),
            source.id,
            source.fingerprint,
            page.id,
            region.region_id,
            region.revision_id,
            axis.axis_id,
            axis.revision_id,
            raster_frame.id,
            profile_frame.id,
            transform.id,
            Provenance(
                "raster.execution-context",
                "reconstellate-services",
                parent_ids=(page.id, region.revision_id, axis.revision_id, *calibration_parents),
                parameters=(Parameter("pixel_only", pixel_only),),
                uncertainty=uncertainty,
            ),
            None if calibration is None else calibration.calibration_id,
            None if calibration is None else calibration.revision_id,
            None if calibration is None else calibration.scale_region_id,
            None if calibration is None else calibration.scale_region_revision_id,
        )
        self._repository.save_raster_execution_context(
            raster_frame,
            profile_frame,
            transform,
            evidence,
        )
        return self.build_raster_request(
            evidence,
            rendered_page,
            parameters,
            persist_evidence=False,
        )

    def _adapter(self, media_type: str) -> SourceDocumentAdapter:
        adapter = self._adapters.get(media_type)
        if adapter is None:
            raise UnsupportedSourceMediaError(f"No source adapter for media type: {media_type}")
        return adapter

    def _get_source(self, source_id: EntityId) -> ExternalSource:
        source = self._repository.get(source_id)
        if source is None:
            raise UnknownExternalSourceError(f"External source not found: {source_id}")
        return source

    @staticmethod
    def _make_pages(
        source: ExternalSource,
        inspection: DocumentInspection,
        selected_page_indexes: tuple[int, ...],
    ) -> tuple[RasterPageReference, ...]:
        if not selected_page_indexes:
            raise ValueError("At least one source page must be selected")
        if selected_page_indexes != tuple(sorted(set(selected_page_indexes))):
            raise ValueError("Selected page indexes must be unique and ordered")
        by_index = {page.page_index: page for page in inspection.pages}
        try:
            selected = tuple(by_index[index] for index in selected_page_indexes)
        except KeyError as error:
            raise ValueError(
                f"Selected page index is outside the document: {error.args[0]}"
            ) from error
        return tuple(
            RasterPageReference(
                id=EntityId.new(),
                source_id=source.id,
                source_fingerprint=source.fingerprint,
                page_index=page.page_index,
                pixel_width=page.pixel_width,
                pixel_height=page.pixel_height,
                rasterisation=page.rasterisation,
            )
            for page in selected
        )
