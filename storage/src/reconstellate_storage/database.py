"""SQLite project database lifecycle."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from reconstellate_storage.migrations import apply_migrations


class SQLiteProjectDatabase:
    """Own a local project database without exposing SQL to domain entities."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialise(self) -> int:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self.connect()
        try:
            return apply_migrations(connection)
        finally:
            connection.close()
