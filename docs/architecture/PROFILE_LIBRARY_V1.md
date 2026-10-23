# Local Profile Library V1

## Scope

The implemented library increment catalogues accepted observed profiles, groups them into local
working collections, and attaches versioned archaeological-context hypotheses backed by immutable
offline vocabulary snapshots. It does not import reference corpora, perform matching, or manage
museum or excavation records.

## Identities and revisions

`LibraryProfileMetadata` uses the accepted `ObservedProfileV2.id` as its stable profile identity
and a separate revision id for mutable catalogue fields. Every revision retains the exact accepted
review decision, raster evidence, external source, unit and coordinate frame. Display name, generic
tags and notes may change through an optimistic append-only revision. Geometry is never copied into
the library table.

`ProfileCollectionRevision` is a versioned local name and optional description.
`ProfileCollectionMembershipRevision` is a versioned active/inactive relationship between one
collection and one accepted profile. Removal therefore preserves history and never deletes the
profile or its geometry.

## Storage and validation

SQLite migration v5 introduces `profile_library_entities`. `SQLiteProfileLibraryRepository`
validates a new catalogue record against the complete persisted graph:

- the observed profile exists;
- the referenced decision accepted that exact profile;
- evidence identity agrees with the observed profile;
- page/source, unit and coordinate frame agree with the persisted evidence graph.

The migration is forward-only and leaves v1-v4 tables and payloads unchanged. Compatibility tests
upgrade a populated v4 database and reopen v5 catalogue data.

Vocabulary snapshots and context revisions use additional entity kinds in the generic
`profile_library_entities` table. Their payload contracts are independently versioned, so adding
them requires no SQLite schema migration. Readers reject unknown payload versions. Context writes
validate the accepted library profile, every referenced concept, the optimistic predecessor and
the single default-context invariant.

## Query semantics

`AcceptedProfileLibraryService` provides deterministic offline retrieval by collection, source,
unit, required tags, free text, culture concepts, chronological overlap and geographic radius.
Filter categories combine with AND; collection ids match any requested collection and required
tags must all be present. All requested context constraints must match one active hypothesis, so
values from incompatible alternatives are not accidentally combined. Rejected or unknown context
never matches. Geographic filtering requires the same explicit CRS and expands the radius only by
the stored spatial uncertainty.

Results include the accepted observed entity, active collection ids and the complete current
context hypotheses with character, source, author/method, status, confidence and uncertainty. A
consumer can therefore distinguish a research hypothesis from a confirmed or imported assertion
without querying raw SQLite or duplicating geometry.

## Acceptance composition

`AcceptedProfileWorkflowService` composes the append-only review workflow with library
registration. This is a documented recoverable two-step operation, not a false cross-repository
transaction: if metadata persistence fails after acceptance, retry reuses the existing accepted
profile and decision and completes the missing library entry. Repeating a completed operation
returns the existing metadata and does not create another accepted profile or catalogue revision.

## Desktop workspace

`ProfileLibraryWorkspace` is composed as a dedicated desktop tab and depends only on
`AcceptedProfileLibraryService`. It presents deterministic profile rows, combined text/tag/source/
unit/collection filters, an explicit empty result, and an inspector with exact stable identities
and provenance links. Candidate, rejected and draft entities cannot enter this query and therefore
cannot appear as ordinary library profiles.

Metadata edits create a new catalogue revision. Collection name/description edits create a new
collection revision. Adding or removing a profile appends an active/inactive membership revision;
neither operation copies or deletes geometry. Every successful mutation reloads authoritative
service results instead of inserting widget-only state.

The evidence action emits exact source and evidence ids. The current shell routes to the registered
source and exposes the evidence id; exact ROI selection remains a later global-selection-store
integration. If the source is absent from the navigator, the library remains usable and reports a
recoverable navigation failure rather than hiding the accepted profile.

## Reference corpus imports

Imported `ReferenceProfileRecord` entities use a repository port and service separate from the
accepted-profile catalogue. A record wraps exactly one `ReferenceProfileV2` origin: either a linked
catalogued accepted profile or embedded geometry in physical units. Import requires an exact
provenance parent, source namespace and record id, citation, SHA-256 origin fingerprint, licence
statement and importer identity/version. Stable id, origin fingerprint and source-record identity
are independent duplicate barriers. A reference entry does not acquire a synthetic review decision
and does not appear in accepted-profile queries merely because it shares geometry with one.

## External record boundary

`ExternalRecordLink` identifies an owner, role, named system and exact external record id; labels
never imply identity. A link may exist without cached data. Each connector observation is stored as
an immutable, content-hashed `ExternalRecordSnapshot` containing only attributed supported fields
and its mapping-profile version.

The user explicitly selects snapshot fields to create an immutable
`ExternalAttributedAssertion`. Rechecking stores another snapshot. Changed fields create an
append-only `ExternalRecordChangeProposal`, followed by at most one accepted/rejected decision.
Neither operation overwrites an earlier assertion or an `ArchaeologicalContextHypothesis`.
Connector availability therefore cannot make local profile geometry or prior assertions unusable.

## Subject identity shells

`SubjectRefRevision` is an optional, revisioned local identity shell for a physical object, object
group or published reference. It contains only a display name, optional domain-pack kind and short
note. `ProfileSubjectAssignmentRevision` links at most one current subject to an accepted or
reference profile and preserves inactive history. External records may link to the subject itself,
but accession, custody, conservation and full catalogue description remain external.

## Feature descriptors

`ProfileFeatureDescriptor` is an immutable derived index. It identifies the exact immutable profile
revision, profile corpus kind, descriptor name/version, deterministic finite values and full
backend provenance including implementation version and parent id. It can be regenerated and never
replaces or modifies `Profile2D`. Storage validates its owner and exact revision identity.

No descriptor algorithm is implemented in the library service. A backend computes values and the
`ProfileDescriptorService` validates/persists the resulting contract, keeping numerical algorithms
outside repository and UI code.

## Reference candidate projection

`ReferenceCorpusService` resolves embedded or linked reference geometry and returns
`ReferenceCandidateProjection` with the exact record, selected descriptor, current context
hypotheses, optional subject and separate culture/chronology/geography compatibility components.
Queries combine source kind/namespace, tags, text, subject and descriptor version deterministically.

Context constraints have explicit modes. Soft mode retains a geometric candidate and exposes
incompatibility for downstream ranking. Strict mode excludes it only when no single active context
hypothesis satisfies all requested constraints together; values from different alternative
hypotheses are never combined into a false match. Retrieval projection does not compute a geometric
score, create an operation attempt or create a match hypothesis; those remain profile-matching
responsibilities.
