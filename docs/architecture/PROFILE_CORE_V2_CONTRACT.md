# Profile Core v2 Contract Baseline

## Status

This document records the approved Profile Core v2 decisions and the first
implemented, versioned core entities. It is the contract baseline for PCORE-01
and PCORE-02. Existing v1 contracts remain supported until the documented
compatibility boundary is implemented and tested.

The implemented schema inventory, material-boundary/thickness additions,
authoritative lineage DAG, stale evaluator and persistence/service handoff are
maintained in `PROFILE_CORE_V2_HANDOFF.md`.

The final Profile Core completion adds explicit `ProfileContourEvidence` for
segment origin/side validation, ordered `ThicknessSeries`, and unit-bearing
`UncertaintyV2`. These are additive contracts; existing v1 geometry and
uncertainty payloads remain readable.

## Ownership

Profile Core owns UI-independent geometry, evidence value objects, profile
lifecycle contracts, their stable identifiers, and local validation. Source
Workspace owns source discovery, decoder/renderer capability use, and validation
requiring an available file or page. Project Storage owns persistence and
cross-entity transactional checks. Desktop owns presentation and session state.

## Identity and reference rules

- Each profile wrapper owns exactly one `Profile2D` payload. Its entity id and
  `Profile2D.id` are different identities. A geometry id is never shared by
  candidate, edited, accepted, or reference wrappers.
- Parent links identify entities, not bare geometry, unless a contract expressly
  names a geometry snapshot. This prevents a geometry id from being mistaken for
  an accepted profile or candidate id.
- `ObservedProfile` has one typed primary `EvidenceRef`. Its initial kinds are
  `RASTER_PROFILE`, `SECTION_PROFILE`, and `IMPORTED_PROFILE`; `MANUAL_PROFILE`
  is reserved for a future workflow.
- `ProfileReviewDecision` points to its candidate and, for an accepted outcome,
  to the newly created `ObservedProfile`. The accepted profile does not point
  back to the decision, avoiding a cycle; the service resolves the review
  relation as a projection.
- Evidence, run, candidate, manual-history, and profile links form a directed
  acyclic lineage graph. Repository-wide existence and transaction validation do
  not belong in core dataclasses.

## Baseline A entity and reference table

| Entity | Contract owner | Stable identity and revision rule | Direct references | Notes |
| --- | --- | --- | --- | --- |
| `ExternalSource` | Profile Core | Existing v1 id; content identity is its fingerprint | none | Source bytes and file operations stay outside core. |
| `RasterPageReference` | Profile Core | Immutable id for source fingerprint + page/rasterisation identity | `source_id` | Source Workspace creates and validates it; Storage persists it. |
| `RasterRegionRevision` | Profile Core | Stable `region_id`, separate immutable `revision_id`, positive revision number | `page_id`, optional predecessor revision | Role is `PROFILE` or `SCALE`; no embedded calibration. |
| `CalibrationRevision` | Profile Core | Stable `calibration_id`, separate immutable `revision_id`, positive revision number | `page_id`, exact scale region identity/revision, optional predecessor revision | `units_per_pixel` is derived, not independently authoritative. |
| `RasterProfileAxisEvidence` | Profile Core | Stable axis id, separate immutable `revision_id`, positive revision number | `page_id`, exact profile region identity/revision, optional predecessor revision | Stores authoritative raster-pixel endpoints; derives directed `Axis2D`; includes selected side, pixel uncertainty, and provenance. |
| `ProfileContour2D` | Profile Core | Immutable value object with its own schema | none | Separates `CurveChain2D`/`CurveLoop2D` topology from semantic `ProfileExtent`; it is additive beside v1 `Profile2D`. |
| `CoordinateFrame2D` | Profile Core | Immutable frame id | optional parent frame | Declares length unit, axis orientation, and handedness; calibration does not imply orientation or origin. |
| `CoordinateTransform2D` | Profile Core | Immutable transform id | source and target frame, provenance | Explicit affine origin/basis mapping; transform inversion, existence, and parent-chain checks are service concerns. |
| `RasterProfileEvidence` | Profile Core | Immutable evidence id | source fingerprint, page, profile ROI, optional calibration/scale ROI, axis, frame | Never contains bytes, paths, candidate ids, review state, or library metadata. |
| `SectionProfileEvidence` | Profile Core | Immutable evidence id | exact source and section-definition revisions, source/profile frames, transform | Contains references and provenance only; mesh/plane algorithms remain outside Profile Core. |
| `RasterDigitisationRun` | Profile Core | Immutable run id | `evidence_id` | Groups a successful or no-candidate backend result; failed/cancelled jobs are workflow records. |
| `RasterProfileCandidate` | Profile Core | Immutable candidate id and owned `Profile2D.id` | `run_id`, `evidence_id`, provenance parents | Candidate ordering is explicit within a run. |
| `ManualEditHistory` | Profile Core | Immutable history id | parent candidate or profile entity | The final committed geometry remains authoritative. |
| `ProfileReviewDecision` | Profile Core | Immutable decision id and monotonic sequence per candidate | `candidate_id`, optional prior decision, optional resulting observed profile | Append-only linear chain; no mutable candidate status. |
| `ObservedProfile` | Profile Core | Immutable profile entity id and owned `Profile2D.id` | primary `EvidenceRef`, provenance parents | Acceptance creates a new profile and geometry id even without edits. |
| `ReferenceProfile` | Profile Core contract; Profile Library catalogue | Immutable reference entity id | accepted/observed profile or explicit independent origin | A corpus/catalog role, never an alias for an automatic candidate. |
| `MaterialBoundaryRevision` | Profile Core | Stable boundary id and immutable revision id | profile, optional predecessor revision | Generic exterior/interior role with observed, missing and ambiguous support intervals. |
| `ThicknessMeasurement` | Profile Core | Immutable measurement id | profile and exact exterior/interior boundary revisions | Derived sampling result with typed value, uncertainty and provenance; source curves remain authoritative. |

## Page and raster identity

`RasterPageReference` contains an id, source id, immutable source fingerprint,
zero-based page index, pixel width, pixel height, optional
`RasterisationSnapshot`, and schema version. A still image is represented by
page index zero and may omit the rasterisation snapshot.

`RasterisationSnapshot` contains renderer id and version, resolution,
raster-to-page transform, and canonical effective parameters. Changing the
source fingerprint or authoritative rasterisation parameters creates a new page
identity; historical page references are not updated.

## Raster pixel convention

All `PixelPoint` values use the global `continuous_image_plane_v1` convention.
The origin `(0, 0)` is the top-left outer page boundary; X increases right and
Y increases down. Pixel `(i, j)` occupies the half-open cell
`[i, i + 1) × [j, j + 1)` and its centre is `(i + 0.5, j + 0.5)`. Coordinates
are finite continuous values: fractional points are authoritative and must not
be rounded to display pixels. A region is the half-open rectangle from its
inclusive top-left boundary to its exclusive bottom-right boundary, so a page
with dimensions `(width, height)` permits a full-page region `(0, 0)` to
`(width, height)` without an off-by-one convention.

`RasterPageReference.page_index` is zero-based: a still image always uses zero,
and each selected page of a multipage source has its own zero-based index. Core
checks finite points and positive region area. Source Workspace validates actual
page bounds against the immutable page dimensions; display zoom, display DPI,
Qt device pixels, and preview scale never enter authoritative geometry.

`RasterRegionRevision` references the immutable `RasterPageReference` by
`page_id`; it therefore does not duplicate `source_id` or `page_index`. Its
logical `region_id` remains stable while each edit creates a new `revision_id`,
increments `revision`, and links to the predecessor revision. Labels are optional,
trimmed, non-empty when present, and limited to 160 characters. Page-bound checks
remain Source Workspace validation because Profile Core intentionally has no page
repository lookup.

`CalibrationRevision` references the immutable page and both the logical and
exact revision identity of its scale region. It records a finite positive physical
length and a physical `LengthUnit`; `PIXEL` and `UNITLESS` are invalid. Its optional
`real_length_uncertainty` uses that same physical unit, so it is never confused
with a scale ratio or an untyped generic standard deviation. `units_per_pixel` is
derived from the exact pixel segment and real length. Choosing an active
calibration for a profile region belongs to evidence/run selection, not to either
region or calibration revision.

`RasterProfileAxisEvidence` references the immutable page and both logical and
exact profile-region revision identities. It keeps a stable `axis_id` while each
edit produces a new `revision_id`, increments `revision`, and links to the
predecessor. Its non-zero raster-pixel endpoints are authoritative; `Axis2D` is
the directed generic view derived from those endpoints. `section_side` is exactly
`left` or `right` relative to that direction. Canvas rotation or mirroring must
not change it. Its optional position uncertainty is measured in pixels, and its
provenance records the manual or algorithmic observation method. Page/ROI
existence and in-region bounds remain service validation.

`RasterProfileEvidence` is the immutable aggregate of source fingerprint, page,
exact profile ROI revision, exact axis revision, raster/profile frame identities,
coordinate transform, and provenance. Calibrated evidence additionally records
the complete calibration and scale-region revision context; pixel-only evidence
records all four of those links as `null`, never a synthetic 1.0 calibration.
It stores neither bytes, source paths, UI state, candidates nor review state.
Repository checks confirm that the referenced entities agree on source/page/frame.

## Coordinate frames and mappings

`CoordinateFrame2D` declares a named coordinate space with a non-unitless
length unit, vertical convention (`image_y_down` or `cartesian_y_up`), declared
handedness, and an optional parent frame. `CoordinateTransform2D` is a separate
immutable affine map from source to target frame. Its matrix records the target
origin and source X/Y basis explicitly, is invertible, and carries provenance.
It is therefore possible to reconstruct every normalization, mirroring, origin
change, or raster-to-profile scale without storing a hidden UI transform.

The baseline raster mapping has a pixel image frame (`px`, `image_y_down`) and
a profile frame (`px` for uncalibrated work or a physical unit when calibrated,
`cartesian_y_up`). A raster-to-profile transform must make the Y reversal
explicit—normally through a negative Y basis coefficient—and records the chosen
origin. Calibration supplies scale evidence, but does not choose an axis,
orientation, origin, or frame. Cross-entity frame links and compatibility with
future 3D section frames are service/storage checks.

## Topology and pixel-only policy

Geometry representation has two independent discriminators:

- `CurveTopology`: `OPEN_CHAIN` or `CLOSED_LOOP`;
- `ProfileExtent`: `COMPLETE_MATERIAL_SECTION`, `PARTIAL`, or
  `UNSPECIFIED_LEGACY`.

`COMPLETE_MATERIAL_SECTION` requires a closed material loop. `PARTIAL` permits
an open chain or a closed fragment loop. `UNSPECIFIED_LEGACY` is used when
loading v1 and blocks reconstruction until explicit classification. A v1
`Curve2D.closed=true` maps to `CLOSED_LOOP + UNSPECIFIED_LEGACY`; `false` maps
to `OPEN_CHAIN + UNSPECIFIED_LEGACY`. No migration infers completeness or adds
an axis-to-rim mouth cap.

The initial implementation represents this as a versioned `ProfileContour2D`
value object containing either `CurveChain2D` or `CurveLoop2D` plus a
`ProfileExtent`. Chains cannot close themselves; loops require three or more
distinct vertices, do not duplicate the terminal closing vertex, and reject
zero-length segments. A complete material section requires a loop locally. More
semantic checks—such as whether a segment is an invented axis-to-rim mouth
cap—remain a later evidence-aware validation rule. Existing `Profile2D` v1
continues to use `Curve2D` unchanged.

Pixel-only evidence has `calibration_id=None`, a pixel coordinate frame, and
`Profile2D.unit=PIXEL`. It may be explicitly accepted to preserve research work,
but is labelled `Uncalibrated` and is excluded by default from metric matching,
reference-corpus use, reconstruction, and 3D placement. Later calibration creates
a new derived/accepted result; it never mutates the historical pixel-only profile.

## Review history

Each `ProfileReviewDecision` contains a monotonic sequence and an optional
`supersedes_decision_id`. Decisions form one append-only chain per candidate;
branching is invalid. The current review state is the terminal decision with the
highest consistent sequence. A service writes a decision only when its expected
sequence matches the current chain, and handles idempotent retries.

The lifecycle layer provides canonical contracts for typed `EvidenceRef`,
append-only `ProfileReviewDecision`, committed `ManualEditHistory`,
`ObservedProfileV2`, and `ReferenceProfileV2`. Observed wrappers own a distinct
`Profile2D`; references have exactly one origin—an observed profile link or
independently owned geometry. Manual history contains only committed
replace/insert/remove operations with contiguous sequence numbers; drafts and
undo stacks remain application state.

`RasterDigitisationRun.candidate_ids` is the authoritative candidate order.
Core aggregate validation requires the supplied candidates to match that order,
reference the same run and evidence, and use contiguous ranks starting at one.
Equal backend scores are valid, and normalized confidence may be absent. A
repeat execution always has a new run id but may reuse the same immutable
evidence id when its complete inputs are unchanged.

`SectionProfileEvidence` provides the minimal 3D extraction boundary without
pulling mesh or plane representations into Profile Core. A section-derived and
a raster-derived `ObservedProfileV2` expose the same `Profile2D` API and differ
only by their typed `EvidenceRef`. This keeps acceptance, reference-catalogue,
matching, and later reconstruction consumers independent of acquisition mode.

## v1 compatibility guard

The immutable v1 JSON snapshots and public package exports are stored under
`tests/fixtures/core_v1/`. Tests load every snapshot through the current
deserializers and require canonical re-serialization. New v2 entities are added
alongside v1 contracts. Any incompatible replacement requires either a tested
v1-to-v2 migration or an explicitly documented unsupported boundary before user
project data is persisted in that format.

Known-version readers reject missing required fields and invalid enum or value
types, but ignore additional top-level fields; canonical writers emit only the
known schema shape. Unknown versions are rejected before a domain object is
returned. The complete policy and independent version inventory are normative
in `PROFILE_CORE_V2_HANDOFF.md`.
