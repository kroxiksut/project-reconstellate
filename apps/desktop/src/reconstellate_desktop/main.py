"""Thin executable entry point for the composed desktop application."""

from __future__ import annotations

import sys

from reconstellate_desktop.composition.application import (
    ApplicationComposition,
    create_application,
)
from reconstellate_desktop.shell.config import WINDOW_SIZE, WINDOW_TITLE
from reconstellate_desktop.shell.main_window import ReconstellateMainWindow


def create_main_window(
    composition: ApplicationComposition | None = None,
) -> ReconstellateMainWindow:
    return (composition or ApplicationComposition.create_default()).create_main_window()


def main() -> int:
    application = create_application(sys.argv)
    window = create_main_window()
    window.show()
    return application.exec()


__all__ = [
    "ReconstellateMainWindow",
    "WINDOW_SIZE",
    "WINDOW_TITLE",
    "create_application",
    "create_main_window",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())
