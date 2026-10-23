from __future__ import annotations

import os
from typing import cast

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QAction, QColor, QImage
from PySide6.QtWidgets import QApplication
from reconstellate_core.sources import SourceAvailability
from reconstellate_desktop.main import WINDOW_SIZE, WINDOW_TITLE, ReconstellateMainWindow


@pytest.fixture(scope="module", autouse=True)
def application() -> QApplication:
    instance = QApplication.instance()
    if not isinstance(instance, QApplication):
        instance = QApplication([])
    return instance


def test_desktop_shell_identity() -> None:
    assert WINDOW_TITLE == "Reconstellate"
    assert WINDOW_SIZE == (1200, 800)


def test_desktop_composes_source_workspace_and_registers_raster(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "source.png"
    image = QImage(32, 24, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(source_path), cast(bytes, "PNG"))
    window = ReconstellateMainWindow()
    try:
        window.create_project_at(tmp_path / "project", "Source test")
        window.register_source_path(source_path, (0,))

        assert window._source_widget is not None  # noqa: SLF001
        assert window._source_widget.source is not None  # noqa: SLF001
        assert window.registered_source_count == 1
        assert window.project_summary is not None
        assert window.active_workspace_id == "source-profile"
        assert window.available_workspace_ids[:3] == (
            "source-profile",
            "profile-review",
            "profile-library",
        )
        source = window._source_widget.source  # noqa: SLF001
        assert source is not None
        check_action = window.findChild(QAction, "source.check")
        relink_action = window.findChild(QAction, "source.relink")
        assert check_action is not None and check_action.isEnabled()
        assert relink_action is not None and relink_action.isEnabled()
        from reconstellate_desktop.shell import main_window as main_window_module

        monkeypatch.setattr(
            main_window_module.QFileDialog,
            "getOpenFileName",
            lambda *_args, **_kwargs: ("", ""),
        )
        window._relink_selected_source()  # noqa: SLF001
        assert window._source_widget.source == source  # noqa: SLF001
        assert (
            window._source_widget.check_source(source.id).availability
            is SourceAvailability.AVAILABLE
        )  # noqa: SLF001,E501

        image.fill(QColor("black"))
        assert image.save(str(source_path), cast(bytes, "PNG"))
        assert (
            window._source_widget.check_source(source.id).availability is SourceAvailability.CHANGED
        )  # noqa: SLF001,E501

        image.fill(QColor("white"))
        assert image.save(str(source_path), cast(bytes, "PNG"))
        relocated = tmp_path / "relocated.png"
        source_path.rename(relocated)
        assert (
            window._source_widget.check_source(source.id).availability is SourceAvailability.MISSING
        )  # noqa: SLF001,E501
        relinked = window._source_widget.relink_source(source.id, relocated)  # noqa: SLF001
        assert relinked.availability is SourceAvailability.AVAILABLE
        assert str(source_path.resolve()) in relinked.prior_paths
        window.activate_workspace("profile-library")
        assert window._library_widget is not None  # noqa: SLF001
    finally:
        window.close()
