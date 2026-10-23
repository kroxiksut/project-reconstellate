from __future__ import annotations

import os
from pathlib import Path
from typing import cast

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSizeF
from PySide6.QtGui import QColor, QImage, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication
from reconstellate_desktop.qt_source_adapters import (
    LibreOfficeCdrAdapter,
    QtPdfDocumentAdapter,
    QtRasterImageAdapter,
    SourceDecodeError,
    qt_source_adapters,
)
from reconstellate_services.source_workspace import PageContentKind


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    instance = QApplication.instance()
    if not isinstance(instance, QApplication):
        instance = QApplication([])
    return instance


def write_png(path: Path, width: int = 40, height: int = 30) -> None:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(path), cast(bytes, "PNG"))


def write_two_page_pdf(path: Path) -> None:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QSizeF(200.0, 300.0), QPageSize.Unit.Point))
    painter = QPainter(writer)
    painter.drawText(20, 40, "profile catalogue")
    assert writer.newPage()
    painter.drawLine(20, 20, 150, 250)
    painter.end()


def test_qt_raster_adapter_preserves_dimensions_and_renderer_identity(tmp_path) -> None:
    path = tmp_path / "sheet.png"
    write_png(path)
    adapter = QtRasterImageAdapter()

    inspection = adapter.inspect(path)
    page = inspection.pages[0]
    rendered = adapter.render(path, 0, page.rasterisation)

    assert (page.pixel_width, page.pixel_height) == (40, 30)
    assert page.content_kind is PageContentKind.GRAPHICAL
    assert page.rasterisation is not None
    assert page.rasterisation.renderer_id == "qt.image-reader"
    assert page.thumbnail_media_type == "image/png"
    assert rendered.media_type == "image/png"
    assert rendered.image_bytes.startswith(b"\x89PNG")


def test_qt_pdf_adapter_inspects_and_renders_multiple_pages(tmp_path) -> None:
    path = tmp_path / "catalogue.pdf"
    write_two_page_pdf(path)
    adapter = QtPdfDocumentAdapter(72.0)

    inspection = adapter.inspect(path)
    rendered = adapter.render(path, 1, inspection.pages[1].rasterisation)

    assert len(inspection.pages) == 2
    # QPdfWriter outlines the test text, so QtPdf honestly reports no extractable text.
    assert inspection.pages[0].content_kind is PageContentKind.GRAPHICAL
    assert inspection.pages[1].content_kind is PageContentKind.GRAPHICAL
    assert (inspection.pages[0].pixel_width, inspection.pages[0].pixel_height) == (200, 300)
    assert rendered.page_index == 1
    assert rendered.image_bytes.startswith(b"\x89PNG")


def test_qt_adapters_report_decode_and_capability_errors(tmp_path) -> None:
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not an image")

    with pytest.raises(SourceDecodeError, match="Cannot decode"):
        QtRasterImageAdapter().inspect(broken)

    adapters = qt_source_adapters()
    assert adapters["image/png"] is adapters["image/tiff"]
    assert isinstance(adapters["application/pdf"], QtPdfDocumentAdapter)
    assert "application/coreldraw" not in adapters


def test_optional_cdr_adapter_uses_only_temporary_pdf(tmp_path) -> None:
    source = tmp_path / "drawing.cdr"
    source.write_bytes(b"synthetic-cdr-placeholder")
    converted_paths: list[Path] = []

    def convert(_source: Path, output_directory: Path) -> Path:
        converted = output_directory / "drawing.pdf"
        write_two_page_pdf(converted)
        converted_paths.append(converted)
        return converted

    adapter = LibreOfficeCdrAdapter(convert, QtPdfDocumentAdapter(72.0))
    inspection = adapter.inspect(source)
    rendered = adapter.render(source, 1, inspection.pages[1].rasterisation)

    assert len(inspection.pages) == 2
    assert rendered.image_bytes.startswith(b"\x89PNG")
    assert all(not path.exists() for path in converted_paths)
