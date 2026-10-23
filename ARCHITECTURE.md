# Architecture

## 1. Overall diagram

```text
apps/desktop
      |
application services / workflows
      |
+-----+-------------------------------+------------------+
|                                     |                  |
universal core                        domain packs       research/benchmarks
|                                     |                  |
backend contracts                     archaeology/...    datasets/ground-truth
|
backend adapters
|
OpenCV / Trimesh / Open3D / TEASER++ / RePAIR code / ...
|
project storage + external source files
```

## 2. Repository

```text
project/
├── apps/
│   └── desktop/
├── core/
│   ├── geometry2d/
│   ├── geometry3d/
│   ├── transforms/
│   ├── sections/
│   ├── segmentation/
│   ├── registration/
│   ├── fitting/
│   ├── matching/
│   ├── comparison/
│   ├── reconstruction/
│   └── uncertainty/
├── modules/
├── domains/
├── storage/
├── services/
├── backends/
├── api/contracts/
├── research/
│   ├── datasets/
│   ├── benchmarks/
│   ├── ground_truth/
│   └── experiments/
├── tests/
└── docs/
```

## 3. Responsibility boundaries

The GUI does not implement mathematics. Core does not import Qt or SQLite. Storage does not depend on UI. Domain packs add terminology, metadata schemas, constraints and illustration presets, but do not change universal geometry types.

Research algorithms sit behind stable contracts and must not break the baseline workflow.

The implemented Source Workspace application and persistence boundary is specified in
[`docs/architecture/SOURCE_WORKSPACE_V1.md`](docs/architecture/SOURCE_WORKSPACE_V1.md).
The implemented desktop composition, shell ownership, background-task and SQLite thread policy is
specified in [`docs/architecture/DESKTOP_ARCHITECTURE_V1.md`](docs/architecture/DESKTOP_ARCHITECTURE_V1.md).
The self-contained automatic digitisation boundary is specified in
[`docs/architecture/RASTER_BACKEND_V2.md`](docs/architecture/RASTER_BACKEND_V2.md).

## 4. Main backend contracts

```text
RasterBackend
MeshIOBackend
SectionExtractionBackend
SurfaceSegmentationBackend
RegistrationBackend
FragmentMatchingBackend
ProfileMatchingBackend
ReconstructionBackend
EvaluationBackend
IllustrationBackend
```

Registration example:

```text
RegistrationService
   -> RegistrationBackend
      -> Open3DBackend
      -> TeaserBackend
      -> VCGBackend
      -> PCLBackend
      -> CustomBackend
```

Physical assembly example:

```text
FragmentJoinService
   -> FragmentMatchingBackend
      -> AAFRBackend/Adaptation
      -> GeometryBaselineBackend
      -> LearnedBackend
```

## 5. Human-first workflow as architecture

A manual result is not a temporary fallback. It uses the same entities as an automatic result:

```text
manual transform ─┐
point-based ───────┼──> Transform3D + provenance
ICP/TEASER ────────┘
```

```text
manual join ───────┐
AAFR candidate ─────┼──> FragmentJoin + status/confidence
learned match ──────┘
```

This makes it possible to create ground truth inside the application and use manual assemblies as inputs to automated experiments.

Alignment tools are shared application commands over generic geometry primitives rather than widget-specific calculations. Their inputs may be a point, line/axis, plane/normal, circle, surface region, principal frame or another coordinate frame. A command targets an explicit axis, plane or frame and first returns a preview transform plus satisfied constraints and diagnostics. The caller decides whether accepting it creates an `OrientationHypothesis`, an undoable draft member transform, a `FragmentPlacement` candidate or a registration seed.

Camera alignment is a separate presentation command and never produces `Transform3D`. Object/frame alignment is non-destructive, records parent revision, method, parameters, manual evidence and uncertainty, and cannot rewrite source mesh coordinates. Mesh Workspace owns the reusable command/UI contract; geometry services provide fitting, while assembly, placement, registration and section-definition workflows consume the result through their own application services.

## 6. Two matching tracks

### Local fracture matching

Searches for direct physical joins through breaking curves, fracture regions, boundary congruence, texture and other features. The result is a `FragmentJoin` and larger `FragmentAssembly` objects.

### Global/profile-guided placement

Searches for the position of non-contacting parts relative to a proposed complete shape. The result is a `FragmentPlacement` inside a `ReconstructionHypothesis`.

These tracks must not be collapsed into one abstract `match()` function.

## 7. Object state

The source mesh is never modified:

```text
MeshReference + Transform3D + annotations
```

A composite fragment is a collection of references to source meshes/assemblies, transforms and joins. Exporting a merged mesh is a separate derived operation.

A profile stores geometry and provenance. `Observed`, `Approximated` and `Hypothesis` do not overwrite one another.

## 8. Ground truth and benchmarking

Architecturally, ground truth is a regular set of confirmed transforms/joins with a special status and confirmation source. Import/export must support a simple JSON transform format conceptually compatible with RePAIR `repair_ground_truth`.

The benchmark service must not belong to a particular solver. It receives prediction plus ground truth and calculates registered `EvaluationMetric` results.

The implemented baseline enforces this boundary with solver-neutral `BenchmarkCase` and
`EvaluationRun` contracts. Comparison-validation produces versioned profile or sampled-surface
distance summaries; benchmarking may consume those summaries but does not import a fitting,
registration or UI backend. Visual overlays are derived read-only projections over explicit
revisions, units and transforms.

Synthetic surface generation is a benchmark-fixture service, not a reconstruction solver. Its
authoritative axis, plane and radial profiles are frozen before observations are generated;
controlled noise and holes alter only the sampled fixture. Solver outputs are evaluated against
that independent definition through generic metric inputs, so no prediction can become its own
ground truth.

Synthetic fracture generation follows the same separation. It partitions retained sample
identities, moves each partition into an independent local frame and records the exact inverse
assembly transform and neighbour graph. The intact sampled source remains present and
authoritative. The resulting fixture may create a generic `BenchmarkCase`, but it is not a join,
placement or reconstruction result and cannot overwrite any source geometry.

## 9. External code

For every external implementation record:

- upstream URL and commit/tag;
- licence;
- mode: `DEPENDENCY`, `VENDOR/ADAPT`, `REFERENCE` or `REJECT`;
- local adapter;
- compatibility tests;
- modifications for vendor/adapt cases.

AAFR and RePAIR 3D-baselines are priority candidates for direct code investigation because of CC0/MIT licensing. RePAIR code without an explicit licence remains `REFERENCE` until clarified.

## 10. Future web/API

Desktop remains a complete offline/local-first client. A future server layer provides a remote corpus, metadata exchange, project collaboration and optional compute, but is not the required owner of 3D source assets.

## 11. Dependency direction and verification

Core owns universal geometry and provenance. Application services own workflows and repository ports. Backend protocols live in the contracts package; adapters implement them without changing the domain model. Storage implements repository ports. Desktop composes these layers and contains no computational algorithms.

The allowed dependency graph and contract ownership are specified in `docs/architecture/CONTRACT_OWNERSHIP.md` and enforced by architecture tests.

The versioned application and presentation boundary for the accepted profile-library, context, matching and combined-placement workflows is specified in `docs/architecture/PROFILE_WORKFLOW_CONTRACTS_V1.md`. It refines ownership without changing the dependency graph above.

Profile Core v2 persistence and service integration follow
`docs/architecture/PROFILE_CORE_V2_HANDOFF.md`. That document is normative for
the lineage DAG, schema-version inventory, serialization strictness, stale
evaluation ownership, atomic aggregate writes, and adapter responsibilities.
Core performs only local graph and value validation; services and storage own
cross-entity existence, current-revision and transactional checks.

The headless reconstruction and technical-illustration v1 boundaries follow
`docs/architecture/RECONSTRUCTION_ILLUSTRATION_V1.md`. Reconstruction keeps provisional setup,
transient preview, derived geometry and persistent hypotheses separate. Illustration uses generic
vector primitives, while archaeology-specific formatting is supplied only by a domain pack.

Staged hypothesis orchestration, SVG/DXF import boundaries, the narrow read-only LIDO 1.1 mapping
and derived-workflow storage migration 8 follow
`docs/architecture/HYPOTHESIS_IMPORT_STORAGE_V1.md`.
