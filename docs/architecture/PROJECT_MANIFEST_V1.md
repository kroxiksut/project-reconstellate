# Project Manifest v1

## Purpose

Every Reconstellate project package starts with one small JSON file named
`project.reconstellate.json`. It gives the project a stable identity before the
SQLite metadata database is opened and lets the package move as a directory
without embedding machine-specific paths.

## Contract

The v1 manifest contains:

- `schema_version`: always `1` for this contract;
- `project_id`: an opaque stable project identifier;
- `display_name`: a human-readable local name;
- `created_at`: a timezone-aware ISO 8601 timestamp;
- `database_path`: a POSIX-relative path, defaulting to
  `metadata/project.sqlite3`;
- `derived_assets_path`: a POSIX-relative path for generated assets, defaulting
  to `assets`;
- `source_asset_policy`: `external-references-only` or `explicit-include`.

All paths must stay below the project root. Absolute paths, `..` traversal, and
Windows-style separators are rejected. The manifest is deliberately separate
from the SQLite database: it is the package entry point, while the database
holds project metadata and derived data.

## Source asset policy

`external-references-only` is the safe default. Original PDF, raster, mesh, and
other source files remain outside the package; their paths, fingerprints, and
availability state belong in project metadata.

`explicit-include` authorizes a future export workflow to copy specifically
selected source assets. It does not itself copy any file and does not turn all
external references into package contents. The future package exporter must
record each included asset, its hash, size, licence/provenance, and the owner's
explicit inclusion choice.

## Lifecycle

`ProjectManifestFile.create()` uses exclusive file creation and refuses to
replace an existing manifest. Reading validates the schema before a database or
asset path is used. A future manifest update operation must be versioned and
atomic; silent rewrite is not allowed.
