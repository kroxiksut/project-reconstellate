# Baseline A v1 — Source to Editable Profile

## Implemented vertical slice

1. A desktop user creates a local project package. It receives a manifest with
   a stable project id and a migrated SQLite metadata database.
2. The user registers an external file by path. The file remains outside the
   project; the project stores its absolute path, SHA-256, byte size, modified
   timestamp, MIME type, and availability state.
3. A source check reports `available`, `missing`, or `changed`. Relinking accepts
   only a file whose SHA-256 and byte size match the registered content, and it
   retains the prior path.
4. A caller defines a profile ROI and a scale calibration, then supplies manual
   trace pixels. The manual digitiser converts them into a millimetre (or another
   physical-unit) `ObservedProfile`; pixel Y-down becomes profile Y-up.
5. The profile editor creates a new `Profile2D` instead of modifying the observed
   profile. Point replacement, insertion, removal, undo, redo, and manual edit
   provenance are supported. New profile geometry is stored in the local profile
   library.

## Persistence scope

SQLite schema v3 persists `ExternalSource` records alongside legacy profiles and
transforms plus immutable Profile Core graph records. The graph repository stores
page, region/calibration/axis revisions, frames/transforms, evidence, runs,
candidates, review decisions, manual history and accepted profiles with their
canonical payloads and indexed identities. Aggregate writes and optimistic
revision appends are transactional; external raster/PDF bytes and previews remain
outside SQLite.

## Transition to Profile Core v2

The approved v2 contract preserves the v1 manual path while adding immutable page,
ROI, calibration, axis, evidence, candidate, review, and accepted-profile lineage.
It introduces typed primary evidence for `ObservedProfile`, append-only review
decisions, explicit topology/completeness, and a non-destructive pixel-only
policy. The contract baseline and v1 compatibility guard are documented in
`docs/architecture/PROFILE_CORE_V2_CONTRACT.md`; implementation and migration
remain separate work packages. The implemented v2 DTO inventory, authoritative
lineage DAG, serialization policy and storage/service requirements are frozen in
`docs/architecture/PROFILE_CORE_V2_HANDOFF.md`. Project Storage migration v3 and
full reopen testing remain the integration gate; legacy rows are not silently
rewritten.

## Deliberately deferred work

- PDF page rendering and selection;
- multiple persisted ROIs per page;
- image viewer and interactive point tracing in the desktop UI;
- OpenCV/Potrace preprocessing and contour extraction;
- bibliographic reference-profile corpus metadata;
- persistent profile edit history and complete provenance graph.

These features build on the same source, calibration, profile, and repository
contracts; they must not replace the manual path or overwrite its result.
