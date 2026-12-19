# Base Data Model

## 1. Geometry entities

- `Point2D`, `Point3D`
- `Axis2D`, `Axis3D`
- `Curve2D`, `CurveChain2D`, `CurveLoop2D`, `Region2D`
- `Profile2D`
- `Plane3D`, `Transform3D`
- `MeshReference`, `PointCloudReference`
- `SurfaceRegion3D`
- `BoundaryCurve3D`

## 2. Profile entities

`ObservedProfile` is a directly digitised or 3D-extracted profile with units,
coordinate frame, provenance and one typed primary evidence reference. In Profile
Core v2 this is `EvidenceRef(kind, evidence_id)`, not an ambiguous generic source
id; raster ROI and 3D section evidence remain distinct.

`Profile2D` stores observed meridional-section geometry, not an automatically mirrored full-object silhouette. Its topology is explicit: a complete hollow-object section uses a `CurveLoop2D` around the material section (outer surface, base, inner surface and rim thickness), while a partial observation uses an explicitly open `CurveChain2D`. A complete loop is never formed by adding a mouth-closing segment from the axis to the rim. A profile intended for axial reconstruction references an explicit `Axis2D` through its coordinate frame/evidence. The axis is not inferred from calibration and is not embedded as a fake profile boundary, except where a genuine material boundary reaches the axis at the base.

`ProfileContour2D` is the versioned topology/extent contract introduced beside
the unchanged v1 `Profile2D`: it contains either a `CurveChain2D` or a
`CurveLoop2D` and a separate `ProfileExtent`. `COMPLETE_MATERIAL_SECTION`
requires the loop representation; both `PARTIAL` and `UNSPECIFIED_LEGACY` may
use either form. Legacy closure maps only to topology and never asserts a
complete material section.

`RasterProfileAxisEvidence` records the user-confirmed centreline for one raster
profile region: page and exact ROI-revision identity, two image-space endpoints
defining a non-zero directed `Axis2D`, the explicitly selected section side
(`left` or `right` relative to that direction), stable/revision identity,
optional pixel uncertainty and provenance. The opposite artistic half remains
source evidence and is not candidate geometry.

`SectionProfileEvidence` is the typed counterpart for a profile extracted from
3D data. It records exact source-entity and section-definition revisions,
source/profile coordinate frames, the transform between them, and extraction
provenance. It contains no mesh, plane, or backend payload. Raster and section
evidence both feed the same `ObservedProfileV2` and `Profile2D` contracts.

`MaterialBoundaryRevision` addresses exterior and interior material boundaries
without domain terminology and records observed, missing, or ambiguous support
intervals. `ThicknessMeasurement` is a reproducible derivative of exact paired
boundary revisions; it retains sampling position, unit, method provenance and
measurement uncertainty and never replaces either curve.

`ThicknessSeries` is an ordered reproducible set of measurements over one exact
pair of material-boundary revisions. It permits thinning and local thickening,
but rejects mixed profiles, units, duplicate sampling coordinates and conflicting
boundary correspondences.

`ProfileContourEvidence` records the observed and produced section side plus one
origin record for every contour segment. Observed material segments reference an
exact boundary revision. A complete material section rejects an explicitly
synthetic axis-closure segment, and an observed candidate rejects a mirrored or
opposite-side geometry declaration. Image interpretation still belongs to the
raster backend; core validates the backend's explicit evidence rather than
guessing semantic segment roles from coordinates.

`CoordinateFrame2D` names a persistent 2D space with its length unit, vertical
orientation and handedness. `CoordinateTransform2D` separately maps a source
frame into a target frame through an immutable, invertible affine origin/basis
matrix with provenance. The raster baseline maps the top-left-origin, X-right,
Y-down pixel plane to a profile frame with Y up through an explicit transform;
neither calibration nor UI canvas orientation may supply an implicit flip.

`ProfileApproximationRequest` freezes an exact observed profile revision, coordinate frame,
physical unit, separately addressable outer and inner curves, method, tolerance, parameters and
optional extrapolation distance. `ProfileApproximationResult` contains an ordered, unselected set
of `ProfileApproximationAlternative` entities. Every alternative records outer and inner geometry,
separate boundary residuals, paired thickness samples, uncertainty and either a
thickness-gradient-preserving or independently smoothed policy. Extrapolated endpoint segments
remain separate from observed and approximated curves. The legacy `ApproximatedProfile` is the
compact single-geometry contract; new approximation workflows use the explicit request/result
aggregate.

`ProfileHypothesis` contains observed and explicitly reconstructed/extrapolated segments with uncertainty.

`CombinedProfileHypothesis` combines several partial profiles, their 2D placements and common approximated or hypothetical geometry.

`ReferenceProfile` is a corpus/catalog role for a profile from a publication,
reference 3D object or reference corpus. It is never an alias for an automatic
candidate; bibliographic and domain metadata belong to the profile-library/domain
extension rather than universal geometry.

`ProfileSeries` is an ordered collection of profiles plus a generator definition: an axis, angular step/range or another sampling scheme.

Raster-derived profile metric eligibility is computed from the exact accepted
profile, evidence and coordinate frame tuple. Pixel-only evidence has no
calibration identifiers, uses pixel profile/frame units and receives the stable
`UNCALIBRATED` status. It is excluded from metric matching, reference-corpus
admission, reconstruction and 3D placement by default. Later calibration creates
new evidence, observed-profile and geometry identities with provenance back to
the historical pixel result; it never inserts a synthetic scale of 1.0 or mutates
the source result. A legacy contour with `UNSPECIFIED_LEGACY` extent is likewise
ineligible for reconstruction until explicitly classified.

## 3. 3D objects and fragments

`MeshObject` is an external file reference with units, hash and metadata.

`FragmentAssembly` contains members (`MeshObject` or nested assemblies), a `Transform3D` for each member, joins and an assembly status.

`FragmentJoin` is a direct physical correspondence between parts:

- participants;
- matched surface or boundary regions;
- method;
- score and confidence;
- status: `candidate`, `probable`, `confirmed` or `rejected`;
- transform;
- provenance.

`FragmentPlacement` is the placement of a non-contacting part in a reconstruction or common frame, with method, confidence and constraints.

`SurfaceRegion3D` is a surface region with role/feature annotations. Core roles may be generic, such as `planar`, `fracture_candidate`, `boundary` or `textured_surface`; a domain pack adds subject-specific semantics.

`BreakingCurveCandidate` is a 3D curve or ordered point sequence with extraction method and score. It supports fracture-driven matching, including methods in the AAFR class.

## 4. Sections and orientation

`OrientationConstraint` has a type such as `support_plane`, `boundary_plane`, `axis`, `normal` or `landmark`, plus geometry, tolerance and source.

`OrientationHypothesis` contains an object, transform, satisfied constraints, score and method.

`SectionDefinition` contains a source object or assembly, a plane, optional axis/angle and extraction parameters.

## 5. Profile matching

`ArchaeologicalContextHypothesis` is domain-pack metadata attached to a subject,
profile or reconstruction input rather than to universal geometry. It contains
one or more sourced assertions about cultural attribution, chronology and
geography. A cultural value references a `ConceptRef`; chronology contains an
explicit interval and may also reference a named-period concept; geography
references a `PlaceRef` with optional coordinates, CRS and spatial uncertainty.
Every assertion records whether it was imported or entered as a research
hypothesis, its source/evidence, author or method, timestamp, status, confidence
and uncertainty. Alternative hypotheses may coexist and are never overwritten
by a match result.

`ReferenceSearchContext` is an immutable snapshot of the cultural concepts,
time interval, spatial anchor/radius, soft-or-strict mode and component weights
used to retrieve reference profiles. Geometry similarity, cultural
compatibility, temporal overlap and geographic distance remain separate
inspectable score components.

`ProfileRetrievalRequest` freezes one target revision and descriptor, reference-corpus scope,
descriptor/backend versions, parameters, actor, idempotency key, typed eligibility mode and the complete
`ReferenceSearchContext`. `ProfileRetrievalAttempt` is a revisioned operation state machine with
queued/running and
completed-with-candidates/completed-no-candidates/failed/cancelled/interrupted terminal
states. A failed attempt retains a stable correlation id and diagnostics; a no-result completion is
not a failure. `interrupted` closes an attempt that was still queued or running when its
application went away; it carries neither a result nor diagnostics and is never resumed.

`ProfileRetrievalCandidate` is an immutable ranked row with exact target/reference descriptors,
reference revision, separate geometry/culture/chronology/geography scores, weights, overall score
and backend provenance. It is not an expert decision and never creates or implies a
`ProfileMatchHypothesis`.

`ProfileFitRequest` freezes one retrieval candidate, exact accepted-target and reference revisions,
normalised target/reference intervals, a calibrated rigid 2D initial transform, surface policy,
backend/version, parameters, actor and idempotency key. Its scale is always `1.000` in schema v1.
The baseline profile-curve backend `calibrated-polyline-interval` requires `residual_tolerance`, a
positive length in the unit of the pair, from version `1.1` on and counts its score in it; a
request of another backend version is neither reused nor run by it and stays readable.

`ProfileFitAttempt` is a revisioned operation with queued/running and
completed-with-alternatives/completed-no-fit/failed/cancelled/interrupted terminal states. Failure
preserves a correlation id, stable error code and diagnostics. Retry keeps the immutable request
and creates a new attempt identity; an interrupted attempt may be retried but never resumed.

`ProfileFitAlternative` is an immutable ranked numerical result. It stores a rigid transform,
matched intervals, typed residual channels (`profile_curve`, `outer`, `inner`, optional
`thickness`), signed samples, coverage and summary statistics, combined score, uncertainty,
ambiguity membership, warnings and backend provenance. Alternatives inside overlapping
uncertainty coexist; this entity does not select or create a `ProfileMatchHypothesis`.

Fit schema v2 additionally stores `ProfileHeightDirection`, reference-axis height offset and named
weighted `FitScoreComponent` values. Thickness continuity and gradient are separate soft evidence;
they do not assert that wall thickness is universally monotonic. The schema-v1 compatibility
reader uses an undetermined direction and an empty component breakdown.

`ProfileMatchHypothesis` is an immutable researcher-created result containing exact target and
reference revisions, the reviewed fit alternative, search-context identity, reference interval,
calibrated 2D transform, height direction/offset, residual channels, algorithmic score components
and uncertainty, optional independent researcher confidence/note and complete provenance. It does
not modify archaeological-context hypotheses or imply identity confirmation.

`ProfilePlacementAlternative` is an immutable placement of one or more exact profile revisions in a shared 2D frame. It stores one rigid transform, role/order, uncertainty and manual/backend history per input plus a versioned placement-constraint snapshot. It never merges source geometry or fills an unobserved gap.

`CombinedProfileGroupRequest` is the explicit researcher-proposed association of two or more exact
partial-profile inputs. Every `CombinedProfileInput` freezes profile/revision identity, typed
evidence and provenance, calibration, axis, unit, coordinate frame and material-section topology.
It contains no copied geometry and is not inferred from a common source or archaeological context.

`UnobservedProfileGap` is an adjacent input pair plus an unobserved height interval. It has no
geometry field and is always excluded from fitting. `CombinedPartFit` preserves one placement
transform, reference interval, separate outer/inner residual metrics, optional thickness metrics,
geometry score, uncertainty and warnings. `CombinedProfileFitResult` retains all part fits and an
additional combined summary score; it cannot replace or omit weak per-part evidence.

`CombinedProfilePairReview` is an append-only reversible decision over one exact combined fit;
`surface_conflict` records incompatible outer/inner evidence without changing operation success.
`CombinedProfileMatchHypothesis` is created only from the current accepted review and freezes the
fit, placement, inputs, reference/search and archaeological-context revisions, backend/version,
actor/time and optional independent researcher confidence/note.

`PlacementConstraintSnapshot` freezes axis policy/tolerance, role-order policy, minimum gap and
material-loop overlap tolerance. `PlacementEditSession` is a transient immutable command history
over one base placement; its pointer/keyboard/numeric/preview commands edit calibrated rigid
transforms only. `NearestValidTransformPreview` stores proposed transform and deltas but is not a
commit. A committed session creates another immutable `ProfilePlacementAlternative`.

`CombinedFitRequestSnapshot` freezes one placement/constraint/reference snapshot, every part
transform, excluded gaps, separate outer/inner policy, parameters and backend/version.
`CombinedFitAttempt` is a revisioned operation with stage-only progress and
completed/failed/cancelled/interrupted terminal states. Only completed attempts identify a result;
failure, cancellation and interruption retain reproducibility metadata without promoting partial
residuals.

`CombinedFitFreshness` is a read-only relation between one immutable result and the currently
selected placement, reference and input revisions. Stale never mutates or invalidates the frozen
result. `ReferenceEvidenceAvailability` separates cached geometry from external evidence:
historical reads remain allowed, while a new fit requires both. `CombinedFitOperationSummary` and
`CombinedFitOperationDetail` project attempt state, timings, backend identity, correlation,
diagnostics, frozen request and optional output separately from the domain fit.

`ProfileFitResult` is an immutable numerical result for one frozen target/reference or placement/reference input snapshot. It stores matched intervals, per-surface coverage and residuals, transforms, scores, uncertainty, warnings and provenance. A running, cancelled or failed operation does not create this entity.

`ProfilePairReview` is an append-only reversible researcher status for one exact fit pair. Each
revision stores actor, status and optional confidence/note. It is separate from creation of a
`ProfileMatchHypothesis` or `CombinedProfileHypothesis`; only the current accepted revision may
create a single-profile hypothesis.

`ProfileCollection` is a local named many-to-many grouping of accepted profiles. It does not copy geometry and is distinct from an archaeological collection, museum accession or excavation record.

`LibraryProfileMetadata` is a revisioned catalogue projection of one exact accepted
`ObservedProfile`. It stores display metadata and exact review, evidence, source, unit and frame
links, but never copies profile geometry. `ProfileCollectionRevision` and
`ProfileCollectionMembershipRevision` preserve collection edits and membership activation as
optimistic append-only revision chains. The accepted observed catalogue is distinct from the
future imported `ReferenceProfile` corpus.

`ReferenceProfileRecord` is the implemented profile-library import envelope around exactly one
`ReferenceProfileV2`. It records the source kind, namespace and record id, citation/URI, origin
fingerprint, licence statement, importer id/version, display metadata and timestamp. Linked
accepted origins must already exist; embedded origins require physical units. Stable id, source
record identity and origin fingerprint are separate duplicate constraints. Reference records remain
separate from accepted-profile catalogue metadata and review decisions.

`SubjectRefRevision` is a thin, revisioned local identity shell shared by profiles that refer to
one physical object, object group or published reference. `ProfileSubjectAssignmentRevision`
preserves assignment and removal history without owning geometry. A subject contains only a display
name, optional domain-pack kind and short note; it is not a museum catalogue record.

`ExternalRecordLink` identifies a local accepted/reference profile owner, link role, named external
system and exact record id. `ExternalRecordSnapshot` is an immutable, content-hashed attributed
observation with retrieval and mapping-profile provenance. `ExternalAttributedAssertion` copies
only explicitly selected exact fields from one snapshot. Rechecking creates another snapshot and,
when values differ, an `ExternalRecordChangeProposal`; a separate append-only decision accepts or
rejects that proposal. None of these entities overwrites an earlier assertion or an
archaeological-context hypothesis automatically.

`ConceptRef` has a stable local identity, preferred label, deterministic synonyms, concept type,
language, vocabulary source/version, deprecation link and optional actual external URI. A concept
may be explicitly local-only and therefore must not invent an external authority URI.

`VocabularySnapshot` is immutable and content-hashed. It provides deterministic offline lookup of
an exact set of versioned `ConceptRef` values. Network availability and later authority changes do
not alter a stored context hypothesis.

The implemented profile-level `ArchaeologicalContextHypothesis` is an optimistic append-only
revision chain. It preserves alternative hypotheses and stores culture concept ids, an optional
chronological interval/named-period concept, an optional `PlaceRef`, research-vs-imported
character, source, author/method, status, confidence, uncertainty and one optional default-search
designation. Rejected hypotheses cannot be defaults. Library retrieval returns these qualifiers
with the values and never presents a bare culture/time/place value as an unqualified fact.

`ProfileFeatureDescriptor` is an immutable derived index for fast candidate retrieval. It stores
the exact profile/revision identity, corpus kind, descriptor name/version, deterministic finite
values and backend provenance with implementation version. It can be rebuilt and is never
authoritative geometry.

`ReferenceCandidateProjection` resolves one exact reference record to immutable `Profile2D`, an
optional selected descriptor, current context hypotheses, optional subject and separate
culture/time/geography compatibility. Soft context constraints retain candidates and expose
incompatibility; strict constraints require one coherent active hypothesis. The projection is not a
persisted match result and does not create a `ProfileMatchHypothesis`.

`HypothesisGraph` is a provider-neutral aggregation of explicitly parented stage nodes. Each node
stores its payload reference, branch, method/version, parameters, score components, aggregate
uncertainty, pruning reasons and provenance. Context hypotheses remain parallel graph inputs.
`HypothesisSearchRun` stores a deterministic parameter/budget snapshot and a resumable checkpoint;
completion or ranking never means researcher acceptance. A run is `in_progress` until it reaches
one of the terminal states `completed`, `cancelled`, `budget_exhausted`, `failed` or
`interrupted`. The checkpoint counts exactly the nodes of the run's graph and carries the hash
of its parameter snapshot. The engine offers an in-progress snapshot when the run is registered
and after every completed stage, before the next stage starts; ranks exist only in a terminal
run. `interrupted` is assigned when a project is reopened while a run is still in progress: its
completion time is the reopen time, its diagnostic names the stage that was lost, and it may be
continued only as a new run that references it.

## 6. Reconstruction

`ReconstructionHypothesis` contains method, source profiles/fragments, parameters, generated geometry reference, placements, metrics, uncertainty and provenance.

`ReconstructionMethod` must be versioned. The first domain-relevant method is surface of revolution, but the model is not restricted to it.

Schema v1 separates provisional `ReconstructionSetup` and transient `ReconstructionPreview` from
persistent `ReconstructionInputSnapshot`, `GeneratedGeometryReference` and
`ReconstructionHypothesis`. The input snapshot freezes exact acceptance/profile/axis revisions,
physical units, a complete material-section loop, method parameters and contextual analogue
references. Analogue references are not geometric inputs to the baseline surface generator.

`TechnicalIllustrationScene` contains one exact source revision, coordinate frame, generic vector
primitives, physical sheet, drawing scale, style identity, export parameters and provenance.
Domain packs provide presets over `IllustrationStyle`; they do not add domain rules to vector
geometry.

## 7. Ground truth and benchmarks

`GroundTruthAssembly` is a set of source fragments, authoritative transforms, confirmed joins/neighbour graph, coordinate frame and source/method: manual, imported, scanned intact object or synthetic fracture.

`BenchmarkCase` contains inputs, ground truth, allowed methods/configuration and dataset metadata.

`EvaluationRun` contains solver/backend version, parameters, predictions, runtime/resource data and metric results.

`EvaluationMetricResult` contains a metric id/version, value or values, units and scope. Baseline candidates include:

- translation and rotation RMSE;
- geometric overlap / Q_pos-like score;
- neighbour consistency;
- profile residuals;
- point-to-surface and mesh distances;
- join precision/recall;
- top-N hypothesis accuracy.

Implemented benchmark schema v1 keeps `BenchmarkCase`, `PredictedFragmentPose`, canonical
`NeighbourPair`, `EvaluationRun` and `EvaluationMetricResult` solver-neutral. A completed run
freezes backend/method versions, parameters, resource measurements, predictions and metrics;
translation/rotation RMSE and neighbour precision/recall/F1 are calculated only after exact input
and coordinate-frame validation. Profile and sampled-surface distance summaries enter through the
generic metric boundary and retain their own id/version, units and scope.

Comparison-validation schema v1 defines separate `ProfileComparisonRequest` and
`SurfaceComparisonRequest` inputs. `ProfileOverlayProjection` contains transformed sampled curves,
signed radial/Euclidean residual vectors, explicit uncertainty display bounds and a versioned
distance summary. `SurfaceOverlayProjection` contains both sampled surfaces in one common frame,
nearest reference samples, directed distances and optional uncertainty radius. These are derived
read-only projections and never mutate a hypothesis or source geometry.

Synthetic benchmark schema v1 defines an authoritative `SyntheticSurfaceDefinition` independently
from generated observation points. It stores a unit axis, perpendicular base plane, ordered outer
and inner radial profile samples, derived thickness, angular support, deterministic radial-noise
parameters, explicit height/angular hole masks, units and provenance. `SyntheticSurfaceFixture`
contains paired sampled outer/inner observations plus retained sample keys; it cannot replace or
modify the definition from which its ground truth is read.

Controlled scenarios cover short angular support, weak curvature, flat and ring bases, local rim
thickening and non-monotonic thickness. `AxisErrorMetrics`, `BasePlaneErrorMetrics`,
`ProfileErrorMetrics` and `ProfilePlacementMetrics` keep angular and physical errors separate and
report interval IoU, height-direction correctness and joint recall at N without automatic
acceptance. They enter an `EvaluationRun` through versioned `EvaluationMetricInput` values.

Synthetic fracture schema v1 retains a complete `SyntheticIntactSurface` as the authoritative
source. `SyntheticFractureDefinition` freezes the intact identity, angular-sector or height-band
partition policy, fragment count, seed and pose limits. Every `SyntheticFragment` owns a disjoint
set of exact intact sample indices, paired local outer/inner points and one authoritative rigid
transform back to the intact frame. `SyntheticFractureFixture` validates that fragments partition
all samples exactly once and carries the canonical neighbour graph plus a `GroundTruthAssembly`.
The intact source is never reconstructed from fragment predictions or a merged derivative.

## 8. Sources

`ProjectManifest` is the versioned package entry point. It has a stable project
identifier, a local display name, database/derived-asset paths relative to the
package root, and an explicit source-asset inclusion policy. It does not contain
machine-specific external-source paths.

`ExternalSource` is a versioned non-destructive asset reference: path, SHA-256,
byte size, modified time, media type, availability state, optional URI, and prior
paths retained during verified relinking. A `RasterRegionRevision` identifies a
sheet/page ROI; a `CalibrationRevision` maps a pixel segment to an explicit
physical length unit and may carry an uncertainty in that same unit. A sheet may
have several calibrations. Evidence explicitly selects the calibration revision
for each profile region; several profile regions may share one calibration, but
there is no implicit page-global calibration.

`ExternalSource` contains an absolute or relative path, content hash, size, modified time, media type, availability status and optional source URI.

`RasterPageReference` is an adapter-neutral Profile Core contract identifying one
selected page by source id/content fingerprint, zero-based page index, original
raster dimensions and, where required, a renderer/version/resolution/transform
snapshot. A still image has one equivalent page reference with index zero.
Selecting pages creates references, not copies of page bytes; cancelling document
import creates neither the `ExternalSource` nor page references. Source Workspace
creates and validates the reference, while Project Storage persists it.

Raster coordinates use one continuous image-plane convention: `(0, 0)` is the
top-left outer boundary, X increases right, Y increases down, and pixel `(i, j)`
is the half-open cell `[i, i + 1) × [j, j + 1)`. Pixel centres are therefore
`(i + 0.5, j + 0.5)`. ROI bounds are likewise half-open; fractional positions
are valid authoritative evidence, not display rounding. A still image has page
index zero, while selected multipage document pages use their zero-based index.

`RasterRegionRevision` contains a logical `region_id`, immutable `revision_id`,
page reference, role (`profile` or `scale`), ROI and optional user label. It does
not embed a calibration reference: one scale can support several profile regions,
and evidence records the exact calibration revision used. The reference is
explicit even when a calibration is shared by several regions on the same sheet.
A digitisation request for an axial profile also references the exact
`RasterProfileAxisEvidence` revision; axis/side selection is not a transient
canvas preference.

The in-memory Raster Backend contract v2 additionally carries transient decoded page bytes,
exact ROI bounds, axis endpoints/side, raster-to-profile transform and target unit. These
execution values make a backend independent of SQLite and desktop state. The transient bytes
are never a persisted entity and do not change the external-source reference policy.

`CalibrationRevision` contains page/scale-region references, real-world
length/units, a pixel segment, derived scale and optional physical-length
uncertainty. It has stable calibration identity plus an immutable revision
identity; it never embeds a profile-region association.

`PublicationSource` and domain metadata store bibliographic provenance separately from a geometry file.

## 9. Provenance

Each derived entity has:

- parent ids;
- algorithm/method id;
- implementation/backend id;
- version/commit where applicable;
- parameters;
- timestamp;
- manual edit/history reference;
- confidence/uncertainty;
- optional external project/reference.

Legacy `Uncertainty` remains readable for v1 fixtures. New multi-source
uncertainty uses versioned `UncertaintyV2`: every named component has a finite
non-negative value and an explicit unit, so calibration (`mm`) and extraction
(`px`) uncertainty cannot be silently collapsed into one standard deviation.

## 10. Licensing information for external artefacts

For vendor/adapt components and imported datasets, store a `LicenseRecord`: upstream, licence SPDX/text reference, version/commit, attribution requirements and local modifications. This is separate from the licence of user data.

The authoritative Profile Core v2 lineage DAG, independent version inventory,
serialization rules, aggregate transaction boundaries and consumer handoff are
specified in `docs/architecture/PROFILE_CORE_V2_HANDOFF.md`. Staleness is a
derived comparison of immutable evidence inputs with current project context;
it never changes historical geometry or review outcomes.
