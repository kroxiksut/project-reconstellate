from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.units import LengthUnit
from reconstellate_storage.database import SQLiteProjectDatabase
from reconstellate_storage.migrations import (
    CURRENT_SCHEMA_VERSION,
    MIGRATIONS,
    FutureSchemaVersionError,
    Migration,
    applied_schema_version,
    apply_migrations,
)
from reconstellate_storage.repositories import (
    SQLiteProfileRepository,
    SQLiteTransformRepository,
)


def make_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    return connection


def test_database_initialise_closes_its_temporary_connection(tmp_path: Path) -> None:
    database = SQLiteProjectDatabase(tmp_path / "metadata" / "project.sqlite3")

    assert database.initialise() == CURRENT_SCHEMA_VERSION
    database.path.unlink()

    assert not database.path.exists()


def test_initial_migration_and_repositories_round_trip() -> None:
    connection = make_connection()
    try:
        profile = Profile2D(
            id=EntityId.new(),
            geometry=Curve2D((Point2D(0.0, 0.0), Point2D(3.0, 4.0))),
            unit=LengthUnit.MILLIMETRE,
            coordinate_frame_id=EntityId.new(),
        )
        transform = Transform3D(
            id=EntityId.new(),
            source_frame_id=EntityId.new(),
            target_frame_id=EntityId.new(),
            translation=Point3D(1.0, 2.0, 3.0),
            rotation=Quaternion.identity(),
        )
        profile_repository = SQLiteProfileRepository(connection)
        transform_repository = SQLiteTransformRepository(connection)

        profile_repository.save(profile)
        transform_repository.save(transform)

        assert profile_repository.get(profile.id) == profile
        assert transform_repository.get(transform.id) == transform
        assert profile_repository.list_ids() == (profile.id,)
        assert transform_repository.list_ids() == (transform.id,)
        assert applied_schema_version(connection) == CURRENT_SCHEMA_VERSION
    finally:
        connection.close()


def test_failed_migration_is_rolled_back() -> None:
    connection = sqlite3.connect(":memory:")
    broken_migrations = (
        Migration(1, "broken", ("CREATE TABLE example(id INTEGER)", "INVALID SQL")),
    )
    try:
        with pytest.raises(sqlite3.OperationalError):
            apply_migrations(connection, broken_migrations)
        assert applied_schema_version(connection) == 0
        table = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'example'"
        ).fetchone()
        assert table is None
    finally:
        connection.close()


def test_current_migrations_upgrade_v4_without_changing_existing_profiles() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        apply_migrations(connection, MIGRATIONS[:4])
        profile = Profile2D(
            id=EntityId("pre-library-profile"),
            geometry=Curve2D((Point2D(0.0, 0.0), Point2D(1.0, 1.0))),
            unit=LengthUnit.MILLIMETRE,
            coordinate_frame_id=EntityId("pre-library-frame"),
        )
        SQLiteProfileRepository(connection).save(profile)

        assert apply_migrations(connection) == CURRENT_SCHEMA_VERSION
        assert SQLiteProfileRepository(connection).get(profile.id) == profile
        assert (
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name = 'profile_library_entities'"
            ).fetchone()
            is not None
        )
    finally:
        connection.close()


def test_v6_matching_migration_upgrades_v5_without_changing_library_schema() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        assert apply_migrations(connection, MIGRATIONS[:5]) == 5
        connection.execute(
            """
            INSERT INTO profile_library_entities(
                entity_kind, revision_id, stable_id, parent_id,
                ordinal, schema_version, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("compatibility_probe", "revision-1", "stable-1", None, 1, 1, "{}"),
        )
        connection.commit()

        assert apply_migrations(connection) == CURRENT_SCHEMA_VERSION
        assert (
            connection.execute(
                "SELECT payload_json FROM profile_library_entities WHERE stable_id = ?",
                ("stable-1",),
            ).fetchone()[0]
            == "{}"
        )
        assert (
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name = 'profile_matching_entities'"
            ).fetchone()
            is not None
        )
    finally:
        connection.close()


def test_future_database_schema_is_rejected() -> None:
    connection = sqlite3.connect(":memory:")
    try:
        apply_migrations(connection)
        connection.execute(
            "INSERT INTO schema_migrations(version, name) VALUES (?, ?)",
            (CURRENT_SCHEMA_VERSION + 1, "future"),
        )
        connection.commit()
        with pytest.raises(FutureSchemaVersionError):
            apply_migrations(connection)
    finally:
        connection.close()
