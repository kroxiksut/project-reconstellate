# Profile Core v2 Persistence and Service Handoff

## Purpose and boundary

This handoff freezes the implemented Profile Core contract surface for storage,
application services, Source Workspace, Raster Digitizer, Profile Editor,
Profile Library, Desktop, and 3D section extraction. Core owns immutable value
and entity contracts plus local invariants. Services resolve references and
coordinate workflows; repositories enforce existence, optimistic revision
checks, aggregate consistency, and atomic persistence. No consumer may infer a
mutable status by rewriting historical core entities.

## Contract version inventory

Every public or persisted DTO has an independent version. Lifecycle metadata
does not force a geometry-version increase.

| Contract | Constant | Supported |
| --- | --- | --- |
| `Profile2D` | `PROFILE2D_SCHEMA_VERSION` | 1 |
| `Axis2D` | `AXIS2D_SCHEMA_VERSION` | 1 |
| `ProfileContour2D` | `PROFILE_CONTOUR2D_SCHEMA_VERSION` | 1 |
| `ExternalSource` | `EXTERNAL_SOURCE_SCHEMA_VERSION` | 1 |
| `RasterPageReference` | `RASTER_PAGE_REFERENCE_SCHEMA_VERSION` | 1 |
| `RasterRegionRevision` | `RASTER_REGION_REVISION_SCHEMA_VERSION` | 1 |
| `CalibrationRevision` | `CALIBRATION_REVISION_SCHEMA_VERSION` | 1 |
| `RasterProfileAxisEvidence` | `RASTER_PROFILE_AXIS_EVIDENCE_SCHEMA_VERSION` | 1 |
| `CoordinateFrame2D` | `COORDINATE_FRAME2D_SCHEMA_VERSION` | 1 |
| `CoordinateTransform2D` | `COORDINATE_TRANSFORM2D_SCHEMA_VERSION` | 1 |
| `RasterProfileEvidence` | `RASTER_PROFILE_EVIDENCE_SCHEMA_VERSION` | 1 |
| `SectionProfileEvidence` | `SECTION_PROFILE_EVIDENCE_SCHEMA_VERSION` | 1 |
| `RasterDigitisationRun` | `RASTER_DIGITISATION_RUN_SCHEMA_VERSION` | 1 |
| `RasterProfileCandidate` | `RASTER_PROFILE_CANDIDATE_SCHEMA_VERSION` | 1 |
| `CandidateScore` | `CANDIDATE_SCORE_SCHEMA_VERSION` | 1 |
| `ProfileReviewDecision` | `PROFILE_REVIEW_DECISION_SCHEMA_VERSION` | 1 |
| `ManualEditHistory`, `ObservedProfileV2`, `ReferenceProfileV2` | `PROFILE_LIFECYCLE_SCHEMA_VERSION` | 1 |
| `MaterialBoundaryRevision` | `MATERIAL_BOUNDARY_REVISION_SCHEMA_VERSION` | 1 |
| `ThicknessMeasurement` | `THICKNESS_MEASUREMENT_SCHEMA_VERSION` | 1 |
| `ThicknessSeries` | `THICKNESS_SERIES_SCHEMA_VERSION` | 1 |
| `ProfileContourEvidence` | `PROFILE_CONTOUR_EVIDENCE_SCHEMA_VERSION` | 1 |
| `UncertaintyV2` | `UNCERTAINTY_V2_SCHEMA_VERSION` | 2 |

`PROFILE_ENTITY_SCHEMA_VERSION=1` remains the legacy wrapper version in
`profiles.py`; it is not silently reinterpreted as the v2 lifecycle schema.
Unknown versions are rejected with `UnsupportedSchemaVersionError` before a
domain object is returned. Enum values and required fields are strict. Readers
of a known version ignore additional top-level fields; canonical writers emit
only the known shape, so extensions must not carry authoritative information.
Dates use offset-aware ISO 8601, enums use their string values, ids use strings,
parameters are ordered scalar name/value pairs, and candidate/edit ordering is
explicit. Domain validators reject non-finite or invalid numeric values.

## Authoritative lineage DAG

```text
ExternalSource/content fingerprint
        |
RasterPageReference ---- RasterRegionRevision(profile/scale)
        |                         |
        +---- CalibrationRevision +---- RasterProfileAxisEvidence
                         \              /
                 frames + transform
                          |
                 RasterProfileEvidence       SectionProfileEvidence
                          |                            |
                 RasterDigitisationRun                |
                          |                            |
              RasterProfileCandidate                  |
                     /          \                      |
        ManualEditHistory   ProfileReviewDecision      |
                     \          /                      |
                      ObservedProfileV2 <--------------+
                              |
                      ReferenceProfileV2
                              |
       MaterialBoundaryRevision (exterior/interior)
                              |
                     ThicknessMeasurement
```

The diagram shows permitted direction, not mandatory cardinality. Provenance
parents may include external nodes. `LineageNode`/`validate_lineage_graph`
check local duplicate/self/cycle invariants only; repository-wide reachability
and existence remain service/storage responsibilities.

Shared backend identity, version, effective parameters and execution timestamp
belong to run provenance. Candidate provenance describes candidate-specific
post-processing and parents; rank/raw score/normalized confidence belong to the
candidate score contract. Committed point edits belong to `ManualEditHistory`;
review authorship/method belongs to decision provenance. Accepted profile
provenance links the selected candidate or committed edit result without copying
run scores. `external_reference` identifies an upstream algorithm, model, paper,
or dataset; it is not a replacement for source evidence. Implementation version
is required by service policy for reproducible backend/import results and should
be supplied for versioned manual tooling; core keeps it optional for legacy and
human-only records.

## Material boundaries and measurements

`MaterialBoundaryRevision` uses generic `EXTERIOR` and `INTERIOR` roles. Its
support intervals explicitly distinguish `OBSERVED`, `MISSING`, and `AMBIGUOUS`
ranges. An observed interval requires curve geometry; missing evidence is never
fabricated. `ThicknessMeasurement` is a derived record with sampling coordinate,
typed value/unit, optional value uncertainty, exact exterior/interior boundary
revision ids, method provenance, and its own identity/version. It never replaces
either source curve. Calibration uncertainty and geometry-extraction uncertainty
remain separate typed inputs/provenance facts; core does not combine them through
undocumented error propagation.

`ThicknessSeries` requires ordered unique sampling positions, consistent units
and one exact exterior/interior revision pair. `ProfileContourEvidence` records
segment origins and observed/geometry side; complete contours reject
`SYNTHETIC_AXIS_CLOSURE`, and observed candidates reject implicit mirroring.
`UncertaintyV2` represents calibration, extraction and other uncertainty sources
as separate named, unit-bearing components while legacy v1 uncertainty remains
readable.

## Staleness

`RasterEvidenceState` is the service-facing comparison input and
`evaluate_raster_evidence_staleness` is the single core policy. It can return
multiple reasons: source content identity, page identity, profile ROI revision,
calibration revision, axis revision, or result-contract incompatibility. File
path and modification-time changes with the same SHA-256 and byte size do not
make evidence stale. Staleness is computed presentation/workflow state: it never
mutates a candidate, decision, evidence snapshot, or accepted profile.

## Eligibility and recalibration

`profile_metric_status` is the authoritative local consistency/classification
rule for a raster-derived accepted profile, its evidence and its profile frame.
`require_profile_usage` rejects `UNCALIBRATED` input for metric matching,
reference-corpus use, reconstruction and 3D placement. A recalibration workflow
must satisfy `validate_recalibrated_derivative`: it creates new evidence, entity
and geometry identities, retains the source/page/ROI/axis observations and names
the pixel-only profile as a provenance parent. `require_reconstruction_classification`
also prevents a legacy-unspecified contour from entering reconstruction.

Committed editor output contains the new `Profile2D`, its provenance and a
replayable `ManualEditHistory`. Undo/redo changes the active operation sequence;
commit emits contiguous replace/insert/remove operations and deterministic
command count. Draft snapshots and widget undo stacks remain non-persisted
application state.

## Aggregate and repository requirements

Storage migration v3 persists the Profile Core graph as immutable canonical JSON
records with indexed kind, logical identity, parent, revision/rank/sequence and
schema-version columns. `SQLiteProfileGraphRepository` exposes ports equivalent to:

- get/list page, region revisions, calibrations, axes, frames, transforms, and evidence;
- append a revision only when the expected predecessor/current revision matches;
- write a run and its ordered zero/one/many candidate set atomically;
- append a review decision only at the expected sequence and without branching;
- write accepted decision, new `ObservedProfileV2`, optional committed
  `ManualEditHistory`, and the library link atomically;
- get/list material-boundary revisions and derived thickness measurements;
- load the complete referenced graph without dropping parent/evidence ids.

Optimistic revision appends, run/candidate writes and review/acceptance writes
are implemented transactionally. Idempotent retry policy beyond immutable-id
conflict remains an application-service concern. Core does not import repository
implementations.

## Consumer responsibilities

- **Source Workspace:** create and validate immutable page identities; enforce
  ROI/page bounds and role compatibility; preserve missing/changed/relinked
  source history; provide current state for stale evaluation.
- **Raster Digitizer:** map request/result adapters to evidence, run, ordered
  candidates, scores and no-candidate outcome; keep OpenCV and backend payloads
  outside core; validate candidate unit/frame/evidence consistency in services.
- **Profile Editor and Library:** keep drafts/undo stacks in the application;
  commit immutable edit history and geometry; use explicit decisions and
  accepted/reference entities; keep tags, collections and domain metadata out
  of geometry contracts.
- **Desktop:** obtain graph projections and stale reasons through services and
  repositories; never reconstruct lifecycle state from widget-local flags.
- **3D section extraction:** create `SectionProfileEvidence` with exact source and
  section revisions, frames, transform and provenance, then use the same
  `ObservedProfileV2`/`Profile2D` lifecycle as raster input.

## Compatibility boundary

V1 `Profile2D` remains unchanged. `ProfileContour2D` is additive; legacy
`Curve2D.closed` maps only to topology and `UNSPECIFIED_LEGACY` extent. Legacy
`ObservedProfile.source_id` is ambiguous and must not be silently persisted as a
typed v2 evidence reference; storage migration must resolve or explicitly retain
it as legacy data. The original Python-only `RasterRegion` and `Calibration`
values were not standalone persisted DTOs and are superseded for new persistence
by immutable revision entities, without rewriting historical v1 profile rows.
The immutable fixtures under `tests/fixtures/core_v1/` define the supported
canonical shapes. Migration v1→v2→v3, rollback, multi-page/multi-ROI persistence
and candidate→acceptance reopen are covered by storage integration tests.
Resolution of ambiguous legacy `ObservedProfile.source_id` remains explicit
application migration work if such wrapper rows enter persisted data.
