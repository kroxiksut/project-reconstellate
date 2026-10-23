"""Shared deterministic Qt test environment."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session", autouse=True)
def qapplication() -> QApplication:
    instance = QApplication.instance()
    if not isinstance(instance, QApplication):
        instance = QApplication([])
    return instance
