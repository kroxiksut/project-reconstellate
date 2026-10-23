# Profile Approximation and Analysis Storage v1

## Approximation boundary

`ProfileApproximationRequest` freezes an exact observed profile revision, physical unit,
coordinate frame, separately addressable outer and inner curves, method, tolerance,
parameters and optional extrapolation distance. The baseline service never mutates that
input. It returns an ordered set of alternatives and does not select a winner.

The dependency-free v1 methods are a moving-average smoother and a Catmull–Rom-style
parametric smoother. Every result records the effective strength and is blended back toward
the observation when necessary to satisfy the requested maximum point residual. The method
identifier keeps these implementations replaceable by future numerical backends.

Each alternative retains outer and inner curves, separate residual summaries and paired
thickness samples. `THICKNESS_GRADIENT_PRESERVING` retains the observed outer-to-inner
offset vectors while `INDEPENDENTLY_SMOOTHED` processes the two boundaries separately.
Neither branch assumes monotonic thickness. Extrapolated endpoint segments are separate
uncertainty-bearing entities and are never appended to observed geometry.

## Profile Editor projection

The editor-facing projection exposes three explicit layers: editable `observed`, read-only
`approximated`, and read-only `inferred`. Solid, dashed and dotted style identifiers are
presentation hints only. They do not alter domain geometry or create an acceptance decision.

## SQLite migration v9

Migration v9 adds `analysis_workflow_entities`, a canonical JSON metadata table isolated
from previous schema versions. Its allow-listed tagged serializer covers only assembly,
section and approximation contracts and their value objects. Mesh snapshots, source bytes
and transient render state are not accepted by the serializer.

`SQLiteAnalysisWorkflowRepository` provides these aggregate boundaries:

- append-only `FragmentJoin` and `FragmentAssembly` revisions with optimistic predecessor
  checks;
- atomic `SectionDefinition` plus `SectionExtractionResult` persistence;
- atomic `SectionFamilyDefinition` plus `ProfileSeries` persistence;
- atomic `ProfileApproximationRequest` plus `ProfileApproximationResult` persistence.

The repository keeps stable identity, revision identity, ordinal and parent identity in
indexed columns while the versioned payload preserves exact transforms, links, method and
backend identity, parameters, timestamps, residuals, uncertainty and provenance. Migration
and repository tests cover v8 compatibility, canonical reopen, conflict rejection and
transaction rollback.
