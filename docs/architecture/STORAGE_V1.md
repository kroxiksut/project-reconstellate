# Storage v1 Policy

## Ownership

Domain and geometry contracts belong to `reconstellate_core`. Repository ports belong to `reconstellate_services`. `reconstellate_storage` implements those ports and owns SQLite migrations; it must not redefine persisted entities.

## Database lifecycle

- `project.reconstellate.json` is the project-package entry point and supplies a
  stable project id plus the relative SQLite location; it is validated before the
  database is opened.
- The project database is local SQLite metadata, not a container for source PDF, raster or mesh bytes.
- Schema versions are positive, contiguous integers recorded in `schema_migrations`.
- Every migration runs in its own explicit transaction. Failure rolls back that migration and does not record its version.
- A database with a schema version newer than the application supports is rejected and never replaced automatically.
- Version 1 persists the stable JSON representation of foundational `Profile2D` and `Transform3D` contracts. Their payload includes its own contract schema version independently of the database schema.
- Version 2 adds stable JSON persistence for `ExternalSource` records. Source
  bytes remain outside SQLite; path, fingerprint, media type, availability, and
  verified relink history are metadata only.
- Version 3 adds the immutable profile-core graph: pages, ROI/calibration/axis revisions,
  coordinate frames/transforms, raster evidence, digitisation runs/candidates, review decisions,
  manual histories and accepted observed profiles.
- Version 4 adds non-destructive retirement state for Source Workspace raster regions.
- Version 5 adds revisioned accepted-profile catalogue metadata, local profile collections and
  many-to-many membership history. It stores links to accepted geometry rather than copying it.
- Versioned vocabulary snapshots and archaeological-context hypotheses reuse the generic
  `profile_library_entities` table introduced by version 5. They add independently versioned JSON
  entity kinds and compatibility readers, so no database schema migration beyond version 5 is
  required.
- Reference-profile records, external-record links, immutable snapshots, selected attributed
  assertions and change proposals/decisions also use independently versioned entity kinds in the
  same generic table. They do not alter or duplicate accepted profile geometry and likewise require
  no database schema migration beyond version 5.
- Subject revisions/assignments and immutable profile feature descriptors add further independently
  versioned entity kinds to that table. Reference contexts reuse the existing context entity kind;
  owner validation accepts only an existing accepted or reference profile.
- Version 6 adds `profile_matching_entities` for frozen retrieval and precise-fit requests,
  revisioned operation attempts, immutable ranked candidates and immutable fit alternatives.
  Atomic completion stores candidate/alternative rows and the corresponding terminal attempt
  revision in one transaction; profile-library entities and geometry remain unchanged. Each
  entity payload carries its independent contract schema version, so adding fit entity kinds does
  not require a database schema migration beyond version 6.
- Fit payload schema v2 adds height direction/reference offset and inspectable score components;
  the compatibility reader accepts schema-v1 fit payloads with explicit safe defaults.
  Append-only pair-review revisions and immutable profile-match hypotheses are additional
  independently versioned entity kinds in `profile_matching_entities`. Hypothesis creation does
  not share a transaction with review recording, preserving the manual decision for retry.
- Explicit combined-profile groups, immutable placement alternatives and combined per-part fit
  results are further schema-v1 entity kinds in `profile_matching_entities`. Their payloads retain
  input identities/evidence/provenance and gaps but never copy source geometry or synthesize wall
  segments, so no database migration beyond schema v6 is required.
- Revisioned combined reviews, immutable final hypotheses, placement constraint snapshots, frozen
  refit requests and revisioned operation attempts are additional versioned entity kinds in
  `profile_matching_entities`. Review and hypothesis writes are separate so a failed create does
  not lose the decision. Cancelled/failed attempts store operation metadata but no result identity;
  historical placements, fits and hypotheses remain append-only.
- Eligibility mode is frozen as a typed retrieval request parameter, preserving schema-v6 payload
  compatibility. Freshness, reference availability and operation summary/detail are computed
  read-only projections and add no authoritative persisted entity or silent migration.

## Compatibility

Any persisted-contract change requires all of the following:

1. a new contract or database schema version as appropriate;
2. an explicit migration or compatibility reader;
3. a previous-version fixture;
4. round-trip and failure tests;
5. updates to `DATA_MODEL.md` and this policy.

AUTOMATA-derived acquisition candidates documented in `docs/research/AUTOMATA_REVIEW.md` are not part of storage v1 until accepted through this process.
