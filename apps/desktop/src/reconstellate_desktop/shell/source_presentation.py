"""Pure presentation helpers for external-source desktop workflows."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from reconstellate_core.sources import ExternalSource, SourceAvailability

from reconstellate_desktop.localization import tr

_IMAGE_EXTENSIONS = ("*.tif", "*.tiff", "*.png", "*.jpg", "*.jpeg", "*.bmp", "*.webp")
_IMAGE_MEDIA_TYPES = frozenset({"image/tiff", "image/png", "image/jpeg", "image/bmp", "image/webp"})


def source_dialog_filter(media_types: tuple[str, ...]) -> str:
    """Build a file dialog filter from active decoder capabilities."""

    capabilities = frozenset(media_types)
    groups: list[tuple[str, tuple[str, ...]]] = []
    if capabilities & _IMAGE_MEDIA_TYPES:
        groups.append((tr("shell.source_presentation.images"), _IMAGE_EXTENSIONS))
    if "application/pdf" in capabilities:
        groups.append((tr("shell.source_presentation.pdf"), ("*.pdf",)))
    if "application/vnd.corel-draw" in capabilities:
        groups.append((tr("shell.source_presentation.coreldraw"), ("*.cdr",)))
    extensions = tuple(dict.fromkeys(extension for _label, items in groups for extension in items))
    if not extensions:
        return tr("shell.source_presentation.all_files")
    entries = [(tr("shell.source_presentation.all_supported_sheets"), extensions), *groups]
    return ";;".join(f"{label} ({' '.join(items)})" for label, items in entries)


@dataclass(frozen=True, slots=True)
class SourcePresentation:
    label: str
    status: str
    recovery: str | None
    details: str


def present_source(source: ExternalSource) -> SourcePresentation:
    path = Path(source.path)
    if source.availability is SourceAvailability.AVAILABLE:
        status = tr("shell.source_presentation.available")
        recovery = None
    elif source.availability is SourceAvailability.MISSING:
        status = tr("shell.source_presentation.missing")
        recovery = tr(
            "shell.source_presentation.locate_the_original_content_identical_file_and_use"
        )
    else:
        status = tr("shell.source_presentation.changed")
        recovery = tr(
            "shell.source_presentation.keep_the_registered_evidence_unchanged_or_relink_its"
        )
    history = "\n".join(f"  {item}" for item in source.prior_paths) or tr(
        "shell.source_presentation.no_prior_paths"
    )
    details = tr(
        "shell.source_presentation.path_value0_media_type_value1_sha_256_value2",
        value0=source.path,
        value1=source.media_type,
        value2=source.fingerprint.sha256,
        value3=source.fingerprint.byte_size,
        value4=history,
    )
    return SourcePresentation(path.name or source.path, status, recovery, details)
