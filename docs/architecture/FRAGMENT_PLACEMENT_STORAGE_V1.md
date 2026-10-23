# Fragment Placement and Storage v1

## Scope

Fragment placement represents a hypothesis that locates a fragment or a derived assembly in a shared reconstruction frame. It is deliberately separate from `FragmentJoin`: placement does not assert physical contact, neighbour identity or a fracture-surface correspondence.

The v1 slice contains domain contracts, application services, canonical JSON mappings and SQLite migration 7. It does not define pottery-specific rules, a reconstruction solver or desktop rendering.

## Common reference frame

`CommonReferenceFrame` freezes a coordinate-frame revision, physical unit, origin, vertical axis and radial axis. Its provenance includes the coordinate frame and any evidence used to select the axes. All placement transforms target the frozen common coordinate frame.

The application layer accepts the shared alignment projection only when its context is `fragment_placement`. The source mesh transform remains unchanged. An explicit origin policy records whether the placement keeps the oriented origin, aligns a selected anchor or derives translation from a profile match.

## Placement hypotheses

`FragmentPlacement` is an immutable revisioned entity. It records:

- exact subject and orientation revisions;
- exact common-frame and policy snapshot identities;
- a non-destructive transform;
- method and origin policy;
- optional physical height and radius intervals;
- optional accepted profile-match hypothesis and profile revision;
- residuals, confidence, uncertainty, provenance and review status.

Manual alignment, an external constraint backend and an accepted profile-match hypothesis all create candidates through the same service contract. Acceptance or rejection appends a revision and records manual-history provenance. Backend implementations remain behind `PlacementBackend` and do not define the public model.

`PlacementPolicySnapshot` stores generic versioned soft or hard constraints. Domain packs may provide defaults, including role vocabularies, but the core only knows generic constraint kinds such as common axis, interval order, non-overlap, thickness continuity and correspondence.

Joint evaluation ranks non-contacting placement candidates in one common-frame revision. Vertical overlap and failed thickness residuals reduce the score; evaluation never creates a `FragmentJoin`.

## Profile and section interoperability

An accepted `ProfileMatchHypothesis` may be converted to a placement candidate only with its exact target profile revision and exact orientation transform. Section Extraction uses the shared point/axis/plane alignment primitives, can produce an ordered `ProfileSeries`, and converts an explicitly selected non-invalid section candidate to the existing `ObservedProfileV2` plus a separate `SectionProfileEvidence`. No parallel profile library or matching API is introduced.

## Persistence and migration 7

Migration 7 adds the append-only `three_d_entities` table. The initial repository stores:

- `common_frame` revisions;
- immutable `placement_policy` snapshots;
- revisioned `fragment_placement` entities.

Payloads use canonical sorted JSON and carry their domain schema version. `SQLiteFragmentPlacementRepository` validates common-frame and policy references, checks the expected predecessor before an append, and can reopen both the current placement and a historical revision.

Migration is forward-only and does not alter v1-v6 tables. Compatibility tests apply migration 7 over an existing v6 profile-matching row, verify that the row is preserved, and reopen the complete placement revision chain. Assemblies, section-extraction results and complete reconstruction hypotheses remain future explicitly versioned storage increments.
