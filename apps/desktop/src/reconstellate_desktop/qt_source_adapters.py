"""Qt-backed source decoders kept behind Source Workspace adapter contracts."""

from __future__ import annotations

import shutil
import subprocess
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

from PySide6.QtCore import QBuffer, QIODevice, QSize, qVersion
from PySide6.QtGui import QImage, QImageReader
from PySide6.QtPdf import QPdfDocument
from reconstellate_core.pages import AffineTransform2D, RasterisationSnapshot
from reconstellate_core.provenance import Parameter
from reconstellate_services.source_workspace import (
    DocumentInspection,
    PageContentKind,
    PageInspection,
    RenderedPage,
    SourceDocumentAdapter,
)

THUMBNAIL_MAXIMUM = QSize(256, 256)
DEFAULT_IMAGE_DPI = 96.0
DEFAULT_PDF_DPI = 144.0


class SourceDecodeError(ValueError):
    """Raised when an installed Qt decoder cannot inspect or render a source."""


class QtRasterImageAdapter:
    """Decode a single-page raster with Qt's installed image plugins."""

    def inspect(self, path: Path) -> DocumentInspection:
        image = self._read(path)
        snapshot = _image_snapshot(image)
        thumbnail = image.scaled(
            THUMBNAIL_MAXIMUM,
            aspectMode=_keep_aspect_ratio(),
            mode=_smooth_transformation(),
        )
        return DocumentInspection(
            (
                PageInspection(
                    page_index=0,
                    pixel_width=image.width(),
                    pixel_height=image.height(),
                    content_kind=PageContentKind.GRAPHICAL,
                    rasterisation=snapshot,
                    thumbnail_bytes=_png_bytes(thumbnail),
                    thumbnail_media_type="image/png",
                ),
            )
        )

    def render(
        self,
        path: Path,
        page_index: int,
        rasterisation: RasterisationSnapshot | None,
    ) -> RenderedPage:
        if page_index != 0:
            raise SourceDecodeError("Raster images contain only page 0")
        if rasterisation is None or rasterisation.renderer_id != "qt.image-reader":
            raise SourceDecodeError("Raster image renderer identity is missing or incompatible")
        image = self._read(path)
        return RenderedPage(0, image.width(), image.height(), "image/png", _png_bytes(image))

    @staticmethod
    def _read(path: Path) -> QImage:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            detail = reader.errorString() or "unknown decoder error"
            raise SourceDecodeError(f"Cannot decode raster image {path}: {detail}")
        return image


class QtPdfDocumentAdapter:
    """Rasterise selected PDF pages with QtPdf at a recorded resolution."""

    def __init__(self, resolution_dpi: float = DEFAULT_PDF_DPI) -> None:
        if resolution_dpi <= 0.0:
            raise ValueError("PDF rasterisation resolution must be positive")
        self._resolution_dpi = resolution_dpi

    def inspect(self, path: Path) -> DocumentInspection:
        document = self._load(path)
        try:
            pages = tuple(
                self._inspect_page(document, index) for index in range(document.pageCount())
            )
            return DocumentInspection(pages)
        finally:
            document.close()

    def render(
        self,
        path: Path,
        page_index: int,
        rasterisation: RasterisationSnapshot | None,
    ) -> RenderedPage:
        if rasterisation is None or rasterisation.renderer_id != "qt.pdf":
            raise SourceDecodeError("PDF renderer identity is missing or incompatible")
        document = self._load(path)
        try:
            size = self._pixel_size(document, page_index, rasterisation.resolution_x_dpi)
            image = document.render(page_index, size)
            if image.isNull():
                raise SourceDecodeError(f"QtPdf failed to render PDF page {page_index}")
            return RenderedPage(
                page_index, image.width(), image.height(), "image/png", _png_bytes(image)
            )
        finally:
            document.close()

    def _inspect_page(self, document: QPdfDocument, page_index: int) -> PageInspection:
        size = self._pixel_size(document, page_index, self._resolution_dpi)
        thumbnail_size = size.scaled(THUMBNAIL_MAXIMUM, _keep_aspect_ratio())
        thumbnail = document.render(page_index, thumbnail_size)
        if thumbnail.isNull():
            raise SourceDecodeError(f"QtPdf failed to render thumbnail for page {page_index}")
        text = document.getAllText(page_index).text().strip()
        content_kind = PageContentKind.TEXT if text else PageContentKind.GRAPHICAL
        return PageInspection(
            page_index=page_index,
            pixel_width=size.width(),
            pixel_height=size.height(),
            content_kind=content_kind,
            rasterisation=_pdf_snapshot(self._resolution_dpi),
            thumbnail_bytes=_png_bytes(thumbnail),
            thumbnail_media_type="image/png",
        )

    @staticmethod
    def _load(path: Path) -> QPdfDocument:
        document = QPdfDocument()
        error = document.load(str(path))
        if error is not QPdfDocument.Error.None_ or document.pageCount() <= 0:
            document.close()
            raise SourceDecodeError(f"Cannot open PDF {path}: {error.name}")
        return document

    @staticmethod
    def _pixel_size(document: QPdfDocument, page_index: int, dpi: float) -> QSize:
        if not 0 <= page_index < document.pageCount():
            raise SourceDecodeError(f"PDF page index is outside the document: {page_index}")
        points = document.pagePointSize(page_index)
        return QSize(ceil(points.width() * dpi / 72.0), ceil(points.height() * dpi / 72.0))


class LibreOfficeCdrConverter:
    """Convert one CDR to a temporary PDF through an owner-installed LibreOffice."""

    def __init__(self, executable: Path, timeout_seconds: float = 60.0) -> None:
        self._executable = executable
        self._timeout_seconds = timeout_seconds

    def __call__(self, source: Path, output_directory: Path) -> Path:
        result = subprocess.run(
            (
                str(self._executable),
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(output_directory),
                str(source),
            ),
            capture_output=True,
            text=True,
            timeout=self._timeout_seconds,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        converted = output_directory / f"{source.stem}.pdf"
        if result.returncode != 0 or not converted.is_file():
            detail = result.stderr.strip() or result.stdout.strip() or "conversion produced no PDF"
            raise SourceDecodeError(f"LibreOffice could not convert CDR: {detail}")
        return converted


class LibreOfficeCdrAdapter:
    """Optional CDR capability using temporary LibreOffice conversion plus QtPdf."""

    def __init__(self, converter, pdf_adapter: QtPdfDocumentAdapter | None = None) -> None:
        self._converter = converter
        self._pdf_adapter = pdf_adapter or QtPdfDocumentAdapter()

    def inspect(self, path: Path) -> DocumentInspection:
        with TemporaryDirectory(prefix="reconstellate-cdr-") as temporary:
            pdf = self._converter(path, Path(temporary))
            return self._pdf_adapter.inspect(pdf)

    def render(
        self,
        path: Path,
        page_index: int,
        rasterisation: RasterisationSnapshot | None,
    ) -> RenderedPage:
        with TemporaryDirectory(prefix="reconstellate-cdr-") as temporary:
            pdf = self._converter(path, Path(temporary))
            return self._pdf_adapter.render(pdf, page_index, rasterisation)


def qt_source_adapters() -> dict[str, SourceDocumentAdapter]:
    """Return MIME capabilities backed by the installed Qt plugins."""
    raster = QtRasterImageAdapter()
    adapters: dict[str, SourceDocumentAdapter] = {
        "application/pdf": QtPdfDocumentAdapter(),
    }
    for media_type in (
        "image/bmp",
        "image/jpeg",
        "image/png",
        "image/tiff",
        "image/webp",
    ):
        adapters[media_type] = raster
    libreoffice = shutil.which("soffice") or shutil.which("libreoffice")
    if libreoffice is not None:
        adapters["application/vnd.corel-draw"] = LibreOfficeCdrAdapter(
            LibreOfficeCdrConverter(Path(libreoffice))
        )
    return adapters


def _image_snapshot(image: QImage) -> RasterisationSnapshot:
    dots_per_meter_x = image.dotsPerMeterX()
    dots_per_meter_y = image.dotsPerMeterY()
    dpi_x = dots_per_meter_x * 0.0254 if dots_per_meter_x > 0 else DEFAULT_IMAGE_DPI
    dpi_y = dots_per_meter_y * 0.0254 if dots_per_meter_y > 0 else DEFAULT_IMAGE_DPI
    return RasterisationSnapshot(
        "qt.image-reader",
        qVersion(),
        dpi_x,
        dpi_y,
        AffineTransform2D.identity(),
        (Parameter("auto_transform", True), Parameter("output_format", "png")),
    )


def _pdf_snapshot(dpi: float) -> RasterisationSnapshot:
    return RasterisationSnapshot(
        "qt.pdf",
        qVersion(),
        dpi,
        dpi,
        AffineTransform2D.identity(),
        (Parameter("output_format", "png"),),
    )


def _png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    png_format = cast(bytes, "PNG")
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, png_format):
        raise SourceDecodeError("Qt failed to encode rendered page as PNG")
    return bytes(buffer.data().data())


def _keep_aspect_ratio():
    from PySide6.QtCore import Qt

    return Qt.AspectRatioMode.KeepAspectRatio


def _smooth_transformation():
    from PySide6.QtCore import Qt

    return Qt.TransformationMode.SmoothTransformation
