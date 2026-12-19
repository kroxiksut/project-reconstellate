# Profile Workflow Contracts v1

## 1. Scope and status

This document freezes the first version of the application and presentation contracts for the local profile workflow. It covers accepted profile storage, local collections, archaeological context, controlled vocabularies, external-record links, candidate retrieval, precise fitting, combined-profile placement, review decisions and operation tracking.

The contract version is `profile-workflow/v1`. It defines ownership and observable behaviour, not a SQLite schema or a particular Python class layout. Persisted representations require their own forward migration and compatibility tests before implementation.

Direct surface-of-revolution reconstruction and 3D fragment placement are outside this baseline.

## 2. Ownership

| Responsibility | Owner | Must not own |
| --- | --- | --- |
| Profile geometry, axis, coordinate frame, units, topology and provenance value objects | `profile-core` | Qt state, SQL, archaeology vocabulary |
| Accepted-profile catalogue, `ReferenceProfile` catalogue, local `ProfileCollection`, bibliographic metadata, descriptors and query ports | `profile-library` | Geometric fitting, hypothesis decisions |
| Retrieval, precise fitting, residuals, uncertainty, placement alternatives and match-result projections | `profile-matching` | UI decisions, SQLite, forced identity |
| Alternative hypothesis identity, explainable ranking and reversible review aggregation | `hypothesis-engine` | Numerical fit implementation, domain truth |
| Archaeological concept types, context assertion schemas and vocabulary sources | archaeology domain pack | Generic curve and transform types |
| Commands, query services, idempotency and repository ports | application services | Qt widgets, storage implementation |
| Forward migrations and repository implementations | `project-storage` | Domain-contract definition |
| Screen composition and transient view state | desktop adapter | Geometry algorithms, authoritative entities |

Dependencies follow `docs/architecture/CONTRACT_OWNERSHIP.md`. Desktop code receives DTOs and stable identifiers from services and never calls a database or computational backend directly.

## 3. Shared identity and revision rules

Every persisted entity has a stable opaque id. Every mutable description has an explicit revision or immutable replacement identity. Commands that can be retried carry an idempotency key. Queries return the revision used to produce the projection.

Derived records freeze all material parents:

- profile id and geometry revision;
- axis-evidence revision and selected section side;
- calibration revision, units and coordinate frame;
- reference-profile revision;
- collection or corpus scope revision;
- archaeological-context snapshot id;
- method/backend id and version;
- effective parameters;
- actor and timestamp.

A newer parent revision makes a result stale only relative to the current selection. It does not invalidate or rewrite the historical result for its frozen parents.

## 4. Geometry presentation invariant

The canonical axial-profile representation is one radial meridional half relative to an explicit `Axis2D`. Bilateral mirroring is a presentation-only option and never duplicates stored geometry or contributes twice to a metric.

A complete hollow-object half-profile is a closed material-section loop containing outer surface, base section, inner surface and rim thickness. The mouth stays open: the application never adds an axis-to-rim cap. Partial observations are explicitly typed chains or closed fragment loops according to their evidence. Outer and inner boundaries remain separately addressable for fitting and residual display.

Calibrated baseline matching fixes scale at `1.000`. Dimensionless or scale-tolerant matching requires a different versioned mode and an explicit UI indication.

## 5. Library and collection query contract

### 5.1 Accepted and reference profiles

`ProfileLibraryQuery` accepts optional filters for:

- entity kind: accepted observed profile or reference profile;
- local collection ids;
- source ids and availability;
- units and review status;
- concept refs and explicitly local terms;
- chronological overlap;
- spatial anchor, radius and CRS;
- free-text name, tags and notes.

The result item contains stable id/revision, display label, kind, geometry summary, units/frame, source/evidence summary, availability, collection membership and context assertions with their status, source, confidence and uncertainty. Unknown context is returned as unknown and is never treated as a match.

`ProfileCollection` is a local many-to-many grouping with stable id, name, description, membership revisions and timestamps. Membership never copies profile geometry. Museum accession, excavation, custody, conservation and movement management are explicitly outside this module.

Duplicate prevention uses stable profile identity and source/evidence identity. Similar curves are not silently merged.

A reference record may link a catalogued accepted profile instead of carrying embedded geometry
(`ReferenceProfileV2.observed_profile_id`). The application creates such a record only from the
stored profile, by id, through `ReferenceProfileImportService.link_accepted`. The profile must be
catalogued and carry a physical unit, as an imported profile must, and it may be linked once. The
record's `origin_fingerprint` is the SHA-256 of the profile's canonical stored form, which makes
the single-link rule hold at the persistence boundary as well: a second record for the same profile
is refused whichever way it is built. The accepted profile is neither copied nor changed, and the
reference record never appears among accepted profiles.

### 5.2 Feature descriptors

`ProfileFeatureDescriptor` is a derived index record with profile revision, descriptor method/version, parameters and provenance. It can be rebuilt and never replaces authoritative geometry.

The profile-library implementation persists this contract as an immutable entity and provides a
deterministic reference-candidate projection. It deliberately stops before target/reference scoring,
retrieval operation attempts and terminal states, which remain owned by `profile-matching`.

A descriptor method sits behind the `ProfileDescriptorBackend` port (`descriptor_name`,
`descriptor_version`, `implementation_id`, `describe(profile) -> values`). It depends on no Qt,
SQLite or domain-pack code and defines no domain entity. The first baseline is
`bbox-outline-summary` version `1.0`: an axis-free bounding-box outline summary (aspect ratio,
base reach and eight reach samples, all in `[0, 1]`) that is invariant to unit, scale,
translation and vertex density. The axis of revolution is not part of `Profile2D` geometry, so the
values carry no absolute radius; a profile of zero width or zero height has no outline and is
refused. A backend change is a new `descriptor_version`, and the index of one version is never
reused for a request that names another.

`ProfileIndexService` keeps one backend's index for one project. `ensure_references()` builds the
missing descriptors of the reference corpus and reports every record the backend cannot describe
instead of dropping it; `ensure_accepted(profile_id)` indexes one catalogued accepted profile and
refuses anything else. A profile id is immutable, so the newest descriptor of the same name and
version is reused and never rebuilt.

## 6. Controlled vocabulary contract

`VocabularyQueryV1` contains query text, allowed concept types, locale, vocabulary-snapshot id and result limit.

`ConceptRefV1` contains:

- stable local id;
- preferred label and synonyms;
- concept type;
- vocabulary source and version;
- optional verified external URI;
- `is_local_only` flag;
- deprecation/replacement metadata when supplied by the vocabulary.

The archaeology domain pack owns allowed types such as culture, period, object type and material. The profile library owns the offline snapshot and query port. A local-only value is valid and must not receive an invented external URI. Network failure does not block querying the last deterministic local snapshot.

## 7. External-record contract

`ExternalRecordLinkV1` stores subject id, external system id, record id, optional URI, role, verification state, verified fingerprint/version, actor and timestamps.

The workflow is deliberately split:

1. `PreviewExternalRecord` returns a read-only attributed snapshot and supported candidate fields.
2. `SaveExternalRecordLink` persists only the link and verification record.
3. `ImportSelectedAssertions` creates new sourced assertions chosen by the user.
4. `RecheckExternalRecord` creates a new snapshot or change proposal; it never overwrites local hypotheses or earlier imported assertions.

Preview cancellation writes nothing. Link persistence and assertion import use separate idempotency keys and may succeed or fail independently.

## 8. Archaeological context contract

`ArchaeologicalContextHypothesis` contains one or more sourced culture, chronology and place assertions. Alternative hypotheses coexist. One may be selected as the default search context without becoming an authoritative fact.

`ReferenceSearchContextV1` is an immutable snapshot containing selected assertion revisions, culture concept refs, chronological interval, spatial anchor/radius/CRS, soft-or-strict mode and optional component weights. Matching never modifies its source hypothesis.

Geometry, cultural compatibility, temporal overlap and geographic distance are separate inspectable score components. Soft mode ranks but does not hide candidates; strict mode must be explicitly selected.

## 9. Candidate retrieval contract

`StartProfileRetrievalV1` freezes target profile revision, corpus scope, descriptor mode/version, `ReferenceSearchContextV1`, parameters and idempotency key. It creates an operation attempt, not a hypothesis.

Terminal retrieval states are:

- `completed_with_candidates`;
- `completed_no_candidates`;
- `failed`;
- `cancelled`;
- `interrupted`.

`completed_no_candidates` is reproducible and distinct from failure. Candidate rows expose reference identity/revision, descriptor score and each context score separately. Retrieval never changes accepted profiles or creates a match hypothesis.

The baseline implementation persists an immutable request and revisioned attempt state machine in
SQLite schema v6. Atomic completion stores the terminal attempt and its ranked candidates together.
The initial scoring backend uses inverse mean absolute distance for same-name, same-version
descriptor vectors; its backend/version and exact descriptor parents are frozen in provenance.
Culture, chronology and geography remain separate nullable components. A retrieval candidate is
never a match hypothesis.

`ProfileRetrievalService` splits one attempt into phases so that ranking can leave the thread that
owns the project connection:

- `prepare(request_id)` runs on the owner thread, persists `queued → running` and loads the
  frozen target descriptor and corpus projection into a `PreparedProfileRetrieval`; an attempt
  that already ended, or whose inputs cannot be loaded, comes back as its terminal result.
- `execute(prepared)` ranks that value alone and touches no storage, so it may run on a worker.
- `complete` and `fail` return to the owner thread and persist the terminal attempt with its
  candidates.

When the attempt was cancelled or interrupted while the worker was busy, the repository's
predecessor check refuses the late write and the stored terminal state wins: the late ranking is
discarded, never appended. `run()` keeps the single-thread form (prepare → execute → complete) for
tests and non-interactive adapters.

Starting a search is one application use case, `CandidateSearchService.start(target, scope)`: it
indexes the reference records and the target that are still missing, freezes the request with the
index's descriptor identity and prepares the attempt. Indexing belongs to the service, not to an
adapter: a plain retrieval over a corpus that was never indexed ends with `completed_no_candidates`
although nothing had been compared. The records the backend could not describe are returned with
the prepared attempt so that every adapter can name them.

## 10. Precise fitting contract

`StartProfileFitV1` freezes target/reference revisions, initial transform, scale mode, surface policy, reference intervals, parameters, backend/version and idempotency key.

`ProfileFitResultV1` contains:

- stable fit id;
- immutable attempt id and frozen-input snapshot id;
- matched intervals;
- rigid `Transform2D` with calibrated scale fixed at `1.000`;
- outer and inner coverage and residual samples/summaries;
- per-input and combined scores;
- uncertainty;
- warnings and provenance.

Partial numerical output from a running, cancelled or failed attempt is never promoted to a fit result. Retry creates a new attempt id. Ambiguous fits remain separate results; no winner is selected inside overlapping uncertainty.

The baseline implementation freezes `ProfileFitRequest` schema v1 and routes numerical work
through a `ProfileFittingBackend` port. Core owns intervals, calibrated rigid transforms, residual
samples/summaries and immutable alternatives; it contains no optimizer. Curve mode requires the
`profile_curve` channel. Material-section mode requires separate `outer` and `inner` channels and
may additionally expose `thickness`. SQLite schema v6 stores requests, revisioned attempts and
alternatives in `profile_matching_entities`; terminal attempt and alternatives are committed
atomically. The operation distinguishes completed no-fit, backend failure and cancellation, and
an explicit retry creates a new attempt identity. The first production profile-curve backend is a
dependency-free calibrated rigid interval fitter: arc-length resampling, fixed-scale 2D
least-squares alignment, reference-window and height-direction search, deterministic ranking and
ambiguity marking. It explicitly rejects material-section requests until a boundary-aware backend
is available; the reuse/licence audit is recorded in `THIRD_PARTY.md` and `RESEARCH_PROJECTS.md`.

The baseline profile-curve backend is version `1.1`, and its request must state `residual_tolerance`,
a positive length in the unit of the pair. The window sought in the reference is as long, in the
unit of the pair, as the part of the target being compared, and is clamped to the reference region;
a target part longer than the region is compared with the whole region. A fragment is therefore
looked for by its physical length, not by its share of the reference curve. Windows are placed on
a grid that follows the window's own length and never steps further than half the residual
tolerance along the reference, so that a ridge shorter than the fragment is not stepped over; the
grid holds at most 2048 positions per height direction. A place is a local maximum of the score
against the grid positions outside it, refined between its neighbouring grid positions to a
millionth of the reference curve. Grid positions that score alike next to each other are one
place, listed once in the middle of the run: a fragment lying along a straight stretch fits that
stretch at any position and is not listed shifted along itself. The score is
`1 / (1 + RMS / residual_tolerance)`: it says how many tolerances the root-mean-square residual
amounts to and does not change when the same geometry is expressed in another unit. Request
parameters: `sample_count` (32), `window_count` (9, a lower bound for the grid), `window_stride`
(0.125, the largest gap between windows as a share of the window's length, `0 < stride ≤ 1`),
`max_alternatives` (5) and `ambiguity_tolerance` (0.02, in score units). A request frozen for
another backend version is neither reused nor run; a comparison stored before version `1.1` stays
readable exactly as it was computed.

Fit payload schema v2 adds an explicit height direction and reference-axis offset for partial
profile placement plus named score components. A material-section result that exposes a thickness
residual channel also exposes separate `thickness_continuity` and `thickness_gradient` components.
They are weighted soft evidence: neither encodes universal monotonic thinning nor causes an
automatic rejection. Schema-v1 payloads remain readable with undetermined direction and no
component breakdown.

`ProfileFittingService` splits an attempt into the same three phases as retrieval. `prepare(request_id)`
runs on the owner thread, persists `queued → running`, loads the frozen pair into a
`PreparedProfileFit`, and returns an attempt that already ended, or whose pair cannot be loaded, as its
terminal result. `execute(prepared)` fits and ranks from that value alone and touches no storage.
`complete` and `fail` return to the owner thread and persist the terminal attempt with its
alternatives. A worker outcome that arrives after the attempt was cancelled or interrupted is refused
by the repository's predecessor check, and the stored state wins. Alternatives the store refuses, for
example from a backend that ignores the requested surface policy, end the attempt as `failed`, as they
would in a plain run. `retry()` and `prepare_retry(request_id)` start a new attempt of the same request
after `failed`, `cancelled` or `interrupted`; the earlier attempt stays in history.

The pair is fitted in one unit. A rigid fit has no scale with which to reconcile two units, and a
residual measured in one unit would be counted against a tolerance meant in another. The service
therefore refuses to freeze, prepare or run a request whose target and reference geometry are not
in the same unit, and names both units.

Starting an exact comparison is one application use case, `CandidateFitService.start(candidate,
inputs)`. The use case is built with a residual tolerance in millimetres: the accuracy the domain
pack names for its drawings (the archaeology pack states `POTTERY_PROFILE_DRAWING_TOLERANCE_MM`,
two millimetres). The use case states that tolerance in the unit of the pair and records it as the
request parameter `residual_tolerance`; a pair drawn in pixels or without a unit is refused before
a request exists. One candidate with one set of fit inputs is one fit request: the idempotency key
is a digest of the candidate, the intervals, the surface policy, the actor, the backend id and
version and the tolerance. Another tolerance, another researcher or a new backend version therefore
leads to a new request and never to a conflict with the one frozen earlier. Asking again for a
finished comparison returns its stored result without a second attempt; after a failed, cancelled
or interrupted attempt the use case starts a new attempt under the same request.

## 11. Combined-profile placement contract

`ProfilePlacementAlternativeV1` stores a common frame plus, for every input profile revision, role/order, rigid `Transform2D`, uncertainty and manual/backend history. Calibrated scale is fixed at `1.000`.

The unobserved space between parts is a gap, not synthetic wall geometry. Placement constraints are versioned in an immutable snapshot:

- common-axis policy and tolerance;
- vertical role order and minimum gap;
- material-loop overlap policy and tolerance.

The placement editor uses a transient `PlacementEditSessionV1`. Pointer, keyboard and numeric input create equivalent history commands; one drag creates one undo command and `Esc` cancels the active gesture. View pan/zoom never changes a part transform.

A nearest-valid transform returned by a backend is only a preview with exact deltas and constraint revision. Applying it adds one undoable draft command. Saving creates a new immutable placement alternative and never rewrites a referenced placement or fit.

The first implemented combined slice uses an explicit idempotent `CombinedProfileGroupRequest` as
the researcher-proposed association of exact inputs. Each frozen input retains profile/revision,
typed evidence, provenance, calibration, axis, unit, frame and material-section topology policy.
No geometry is copied into the group. Each `ProfilePlacementAlternative` stores every input's
calibrated transform, role/order, uncertainty and manual/backend provenance in a common frame.
Several alternatives may share a group and remain independently readable. Unit and missing-axis
conflicts are explicit invalid states; scale other than `1.000` and an axis-to-rim cap are rejected
by the value contract.

## 12. Combined fitting and surface rules

For every partial input, combined fitting returns outer and inner coverage, residuals and uncertainty separately. A combined score is a summary and cannot hide a poor part or surface. The gap is excluded from samples and combined metrics. Reference geometry crossing the gap remains analogue evidence only.

`UnobservedProfileGap` stores only adjacent input identities and an unobserved height interval; it
cannot carry synthetic geometry and is always excluded from metrics. `CombinedProfileFitResult`
preserves each exact placement transform, reference interval, outer/inner residual samples and
summaries, optional thickness channel, geometry score, uncertainty and warnings per input. The
combined score is an additional summary, never a replacement for weak-part evidence. An invalid
placement cannot produce a fit result.

Terminal review states include:

- successful fit ready for review;
- surface conflict;
- ambiguous placement fits;
- completed no candidate;
- failed attempt;
- cancelled attempt;
- stale relative to current revisions;
- unavailable external reference evidence.

Cached reference geometry and historical fits remain readable when the external source is missing. New fitting is blocked until verified relink confirms content fingerprint and page identity.

The implemented freshness projection compares a frozen combined result only with the caller's
current placement, reference and input revisions and emits deterministic reasons. It never rewrites
the result. Reference availability reports cached geometry and external evidence independently;
historical-read permission is unconditional, while new-fit permission requires both.

## 13. Review and hypothesis commands

Algorithmic score/uncertainty and researcher confidence/note are independent fields. Researcher confidence is optional and is never copied from a score.

`RecordPairReviewV1` stores a reversible status for one exact target/reference or placement/reference pair. `CreateProfileMatchHypothesisV1` and `CreateCombinedProfileHypothesisV1` are separate idempotent commands. Creation freezes the reviewed fit, search context, input revisions, placement, actor, timestamp and optional confidence/note.

Closing a review writes nothing. Storage failure returns the same populated decision draft for retry. Creating one alternative does not reject, delete or select another automatically.

The baseline implementation stores `ProfilePairReview` as an append-only revision chain and
requires its current `accepted_for_hypothesis` revision before creation. The resulting immutable
`ProfileMatchHypothesis` freezes the fit alternative, target/reference revisions, matched interval,
transform and height direction, residuals, score components, algorithmic uncertainty, search
context, researcher confidence/note and complete parent provenance. Comparison is a read-only
projection over exact target/reference geometry, fit, current review and existing hypotheses.
Review persistence and hypothesis creation are separate transactions, so a failed create leaves
the decision available for idempotent retry. Alternative hypotheses never change or reject each
other.

Combined review follows the same boundary. `CombinedProfilePairReview` is an append-only chain;
`surface_conflict` records disagreeing outer/inner evidence without turning a completed fit into a
backend failure. Only the current accepted review creates an idempotent
`CombinedProfileMatchHypothesis`. It freezes inputs, placement, per-part fits, reference/search
context, selected archaeological-context revisions, fit backend/version, actor/time and optional
researcher confidence/note. Geometry, context and manual confidence remain separate. A failed
hypothesis write leaves the accepted review available for retry, and alternative hypotheses never
select or reject each other.

The implemented placement editor uses an immutable transient `PlacementEditSession` over one base
alternative and one versioned `PlacementConstraintSnapshot`. Pointer, keyboard, numeric and
accepted nearest-valid previews create equivalent rigid-transform commands at fixed scale `1.000`;
undo/redo is deterministic and cancelling an active gesture creates no command. A nearest-valid
proposal carries exact deltas and constraint identity and cannot itself commit or launch fitting.
Commit creates a new placement alternative linked to the constraint snapshot; the base placement
and every historical fit remain valid.

`CombinedFitRequestSnapshot` freezes the committed placement, constraint snapshot, reference,
per-part transforms, gap exclusion, separate outer/inner policy, parameters and backend/version.
Revisioned attempts expose stage/fraction/message progress only, with queued, running, completed,
failed, cancelled and interrupted states. Failed attempts retain error/correlation diagnostics;
cancelled, interrupted and failed attempts never expose partial residuals as results. A completed refit links one immutable
result without invalidating prior fits. Comparison projects several placement/result pairs against
one radial half-section; bilateral mirroring is view-only and no automatic winner is persisted.

`CombinedFitOperationSummary` and `CombinedFitOperationDetail` are application projections rather
than persisted fit entities. They expose state/timestamps, backend/version, correlation, error,
optional output, frozen request, stage progress and diagnostics without embedding or altering the
domain result.

## 14. Operation attempt contract

Application services expose operation summaries separately from domain results. `OperationAttemptV1` contains stable attempt id, operation kind, owner ids, frozen request snapshot, state, stage progress, backend/version, actor, timestamps, correlation id, warnings, error code and optional output id.

States are `queued`, `running`, `succeeded`, `failed`, `cancelled` and `interrupted`. Success means the operation produced its declared output; it does not mean the researcher accepted that output. The operations queue may navigate away while work continues. Cancellation is requested explicitly and reaches a terminal state recorded in provenance.

`interrupted` is terminal and is never produced by a running application: opening a project closes every attempt that is still queued or running, because attempts live only inside the process that started them. The closing revision is stamped with the reopen time, keeps the frozen attempt identity and supersedes the last revision, so the earlier revisions remain readable. An interrupted attempt exposes no result and no error code, is never resumed, and accepts a retry or, for operations with a persisted checkpoint, a continuation that references the interrupted attempt. A record that cannot be closed this way is reported and left untouched rather than blocking the project.

## 15. Persistence and compatibility

Repository ports are owned by application services. `project-storage` implements them with forward-versioned transactional migrations. The first implementation must persist entities separately rather than embedding authoritative copies inside UI state:

- profiles and revisions;
- profile collections and memberships;
- vocabulary snapshots and concept refs;
- external links and attributed snapshots;
- context hypotheses and search-context snapshots;
- retrieval and fit attempts;
- fit results and residual summaries;
- placement alternatives, constraint snapshots and manual history;
- reversible reviews and match hypotheses.

Schema, JSON and DTO changes require a new contract version, migration path, round-trip tests and compatibility fixtures. Source files remain external references with hashes and prior paths.

## 16. Desktop presentation boundary

The desktop adapter may retain selection, expanded panels, layers, filters, viewport and unsaved form fields. It must not fabricate ids, scores, validation, stale state, availability, operation state or successful persistence. Every primary action maps to an application command in this document; every displayed result maps to a service query projection.

Single-profile comparison additionally exposes independently normalised target/reference curves
for rendering. Normalisation removes display translation and uses one uniform span per curve; it
does not modify calibrated source geometry or fit metrics.

The accepted screen set and exceptional-state behaviour are specified in `docs/ui/DESKTOP_UI_V1.md` and the Russian SVG wireframes in `docs/ui/wireframes/`.
