"""Forward-only transactional SQLite migrations for project metadata."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

CURRENT_SCHEMA_VERSION = 10


class FutureSchemaVersionError(RuntimeError):
    """Raised when a database was created by a newer application version."""


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]


MIGRATIONS = (
    Migration(
        version=1,
        name="foundational_profiles_and_transforms",
        statements=(
            """
            CREATE TABLE profiles (
                id TEXT PRIMARY KEY,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE transforms (
                id TEXT PRIMARY KEY,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL
            )
            """,
        ),
    ),
    Migration(
        version=2,
        name="external_source_references",
        statements=(
            """
            CREATE TABLE external_sources (
                id TEXT PRIMARY KEY,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL
            )
            """,
        ),
    ),
    Migration(
        version=3,
        name="immutable_profile_core_graph",
        statements=(
            """
            CREATE TABLE profile_core_entities (
                entity_kind TEXT NOT NULL,
                id TEXT NOT NULL,
                stable_id TEXT,
                parent_id TEXT,
                ordinal INTEGER,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (entity_kind, id),
                UNIQUE (entity_kind, stable_id, ordinal),
                CHECK (length(entity_kind) > 0),
                CHECK (length(id) > 0),
                CHECK (schema_version > 0),
                CHECK (ordinal IS NULL OR ordinal > 0)
            )
            """,
            """
            CREATE INDEX profile_core_entities_parent_idx
            ON profile_core_entities(entity_kind, parent_id, ordinal)
            """,
            """
            CREATE INDEX profile_core_entities_stable_idx
            ON profile_core_entities(entity_kind, stable_id, ordinal)
            """,
        ),
    ),
    Migration(
        version=4,
        name="source_workspace_lifecycle",
        statements=(
            """
            CREATE TABLE retired_raster_regions (
                region_id TEXT PRIMARY KEY,
                revision_id TEXT NOT NULL UNIQUE,
                retired_at TEXT NOT NULL
            )
            """,
        ),
    ),
    Migration(
        version=5,
        name="local_profile_library",
        statements=(
            """
            CREATE TABLE profile_library_entities (
                entity_kind TEXT NOT NULL,
                revision_id TEXT NOT NULL,
                stable_id TEXT NOT NULL,
                parent_id TEXT,
                ordinal INTEGER NOT NULL,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (entity_kind, revision_id),
                UNIQUE (entity_kind, stable_id, ordinal),
                CHECK (length(entity_kind) > 0),
                CHECK (length(revision_id) > 0),
                CHECK (length(stable_id) > 0),
                CHECK (ordinal > 0),
                CHECK (schema_version > 0)
            )
            """,
            """
            CREATE INDEX profile_library_entities_stable_idx
            ON profile_library_entities(entity_kind, stable_id, ordinal)
            """,
            """
            CREATE INDEX profile_library_entities_parent_idx
            ON profile_library_entities(entity_kind, parent_id, ordinal)
            """,
        ),
    ),
    Migration(
        version=6,
        name="profile_matching_retrieval",
        statements=(
            """
            CREATE TABLE profile_matching_entities (
                entity_kind TEXT NOT NULL,
                revision_id TEXT NOT NULL,
                stable_id TEXT NOT NULL,
                parent_id TEXT,
                ordinal INTEGER NOT NULL,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (entity_kind, revision_id),
                UNIQUE (entity_kind, stable_id, ordinal),
                CHECK (length(entity_kind) > 0),
                CHECK (length(revision_id) > 0),
                CHECK (length(stable_id) > 0),
                CHECK (ordinal > 0),
                CHECK (schema_version > 0)
            )
            """,
            """
            CREATE INDEX profile_matching_entities_stable_idx
            ON profile_matching_entities(entity_kind, stable_id, ordinal)
            """,
            """
            CREATE INDEX profile_matching_entities_parent_idx
            ON profile_matching_entities(entity_kind, parent_id, ordinal)
            """,
        ),
    ),
    Migration(
        version=7,
        name="three_d_workflow_entities",
        statements=(
            """
            CREATE TABLE three_d_entities (
                entity_kind TEXT NOT NULL,
                revision_id TEXT NOT NULL,
                stable_id TEXT NOT NULL,
                parent_id TEXT,
                ordinal INTEGER NOT NULL,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (entity_kind, revision_id),
                UNIQUE (entity_kind, stable_id, ordinal),
                CHECK (length(entity_kind) > 0),
                CHECK (length(revision_id) > 0),
                CHECK (length(stable_id) > 0),
                CHECK (ordinal > 0),
                CHECK (schema_version > 0)
            )
            """,
            """
            CREATE INDEX three_d_entities_stable_idx
            ON three_d_entities(entity_kind, stable_id, ordinal)
            """,
            """
            CREATE INDEX three_d_entities_parent_idx
            ON three_d_entities(entity_kind, parent_id, ordinal)
            """,
        ),
    ),
    Migration(
        version=8,
        name="derived_workflow_metadata",
        statements=(
            """
            CREATE TABLE derived_workflow_entities (
                entity_kind TEXT NOT NULL,
                id TEXT NOT NULL,
                parent_id TEXT,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (entity_kind, id),
                CHECK (length(entity_kind) > 0),
                CHECK (length(id) > 0),
                CHECK (schema_version > 0)
            )
            """,
            """
            CREATE INDEX derived_workflow_entities_parent_idx
            ON derived_workflow_entities(entity_kind, parent_id)
            """,
        ),
    ),
    Migration(
        version=9,
        name="analysis_workflow_metadata",
        statements=(
            """
            CREATE TABLE analysis_workflow_entities (
                entity_kind TEXT NOT NULL,
                revision_id TEXT NOT NULL,
                stable_id TEXT NOT NULL,
                parent_id TEXT,
                ordinal INTEGER NOT NULL,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (entity_kind, revision_id),
                UNIQUE (entity_kind, stable_id, ordinal),
                CHECK (length(entity_kind) > 0),
                CHECK (length(revision_id) > 0),
                CHECK (length(stable_id) > 0),
                CHECK (ordinal > 0),
                CHECK (schema_version > 0)
            )
            """,
            """
            CREATE INDEX analysis_workflow_entities_stable_idx
            ON analysis_workflow_entities(entity_kind, stable_id, ordinal)
            """,
            """
            CREATE INDEX analysis_workflow_entities_parent_idx
            ON analysis_workflow_entities(entity_kind, parent_id, ordinal)
            """,
        ),
    ),
    Migration(
        version=10,
        name="hypothesis_run_checkpoints",
        statements=(
            """
            CREATE TABLE hypothesis_run_entities (
                entity_kind TEXT NOT NULL,
                revision_id TEXT NOT NULL,
                stable_id TEXT NOT NULL,
                parent_id TEXT,
                ordinal INTEGER NOT NULL,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (entity_kind, revision_id),
                UNIQUE (entity_kind, stable_id, ordinal),
                CHECK (length(entity_kind) > 0),
                CHECK (length(revision_id) > 0),
                CHECK (length(stable_id) > 0),
                CHECK (ordinal > 0),
                CHECK (schema_version > 0)
            )
            """,
            """
            CREATE TABLE hypothesis_run_nodes (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                ordinal INTEGER NOT NULL,
                schema_version INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (run_id, node_id),
                UNIQUE (run_id, ordinal),
                CHECK (length(run_id) > 0),
                CHECK (length(node_id) > 0),
                CHECK (ordinal > 0),
                CHECK (schema_version > 0)
            )
            """,
        ),
    ),
)


def _ensure_migration_table(connection: sqlite3.Connection) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()


def applied_schema_version(connection: sqlite3.Connection) -> int:
    row = connection.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
    if row is None:
        return 0
    return int(row[0])


def apply_migrations(
    connection: sqlite3.Connection,
    migrations: Sequence[Migration] = MIGRATIONS,
) -> int:
    """Apply each pending migration in its own transaction."""
    _ensure_migration_table(connection)
    current_version = applied_schema_version(connection)
    target_version = max((migration.version for migration in migrations), default=0)
    if current_version > target_version:
        raise FutureSchemaVersionError(
            f"Database schema {current_version} is newer than supported schema {target_version}"
        )

    expected_version = current_version + 1
    pending = [migration for migration in migrations if migration.version > current_version]
    for migration in pending:
        if migration.version != expected_version:
            raise ValueError(
                f"Migration sequence is not contiguous: expected {expected_version}, "
                f"got {migration.version}"
            )
        connection.execute("BEGIN IMMEDIATE")
        try:
            for statement in migration.statements:
                connection.execute(statement)
            connection.execute(
                "INSERT INTO schema_migrations(version, name) VALUES (?, ?)",
                (migration.version, migration.name),
            )
        except Exception:
            connection.rollback()
            raise
        else:
            connection.commit()
        expected_version += 1

    return applied_schema_version(connection)
