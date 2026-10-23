# External Reuse Audit — 2026-08-30

## Scope and method

The four priority upstream repositories were shallow-cloned into the ignored
`research/external/` directory. The audit records exact commits, repository-level
licences, runtime assumptions, a direct launch result, and the permitted local
reuse mode. External checkouts are evidence only and are not part of the product.

| Upstream | Audited commit | Repository licence | Launch result | Decision |
|---|---|---|---|---|
| RePAIRProject/AAFR | `4e39082fff9af4cc0293479a82998ae6377bda91` | CC0-1.0 | Demo import stopped at missing `open3d` | Reference pipeline; adapt selected concepts behind contracts |
| MIT-SPARK/TEASER-plusplus | `52a9c52ee7d4c838c5e8a75458c33178be5bfb70` | MIT | Native example stopped at missing `numpy`; compiled binding is not installed | Optional dependency behind the registration adapter |
| RePAIRProject/3D-baselines | `5380be21f1ee1c5f172e931bce1a499157bd7c23` | MIT at repository root | Evaluation entry point stopped at missing `torch_geometric` | Reference and benchmark compatibility only for now |
| RePAIRProject/repair_ground_truth | `b4bb2c72aca008f0ebae54c3958a57fd332d053e` | No explicit licence file | Format inspected without executing Blender/Open3D | Clean-room format adapter; never copy upstream code |

## AAFR

The included demo data and precomputed result make the pipeline inspectable. Its
documented flow is whole/border point-cloud graphs, breaking-curve detection,
region segmentation, pairwise region registration, candidate evaluation, and
selection of the best transform. The current configuration selects TEASER++, and
the implementation refines its coarse result with point-to-point ICP.

The upstream environment is not compatible with the project's supported runtime
as published: the README reports Python 3.9 on Ubuntu 20.04, the requirements pin
SciPy 1.6.0, and TEASER++ needs a separately compiled binding. A direct run under
the project Python 3.12.14 environment reached the upstream entry point and failed
before data processing with `ModuleNotFoundError: open3d`. Installing only Open3D
would not make the demo reproducible because the SciPy pin and TEASER++ native
binding remain unresolved.

Reuse decision:

- retain the decomposition into segmentation, registration, evaluation, and
  selection backends;
- evaluate breaking-curve penalties and region pairing in isolated experiments;
- do not vendor the research pipeline wholesale;
- audit the separately vendored Chamfer-distance subtree before copying anything
  from it, even though the AAFR repository root is CC0.

## TEASER++ adapter prototype

The upstream Python API consumes corresponding source and target arrays shaped
`3 x N`, solves a robust rigid transform, and returns a rotation matrix,
translation, and inlier information. The local prototype maps that behavior to
the stable `RegistrationBackend` contract:

- correspondences are supplied through a project-owned provider;
- the optional native import is lazy;
- scaling is disabled because `Transform3D` is rigid;
- the rotation matrix is converted to the project scalar-first quaternion;
- RMS point residual, inlier-ratio confidence, parameters, frames, and provenance
  are recorded in the result;
- tests use a deterministic solver port and require no native dependency.

The native TEASER++ path remains an optional packaging/build task. It must be
validated on Windows and on the eventual supported distribution platforms before
being advertised as available.

## RePAIR 3D baselines and metrics

The checkout required repository-local `core.longpaths=true` on Windows. The
published evaluation entry point imports PyTorch Geometric before parsing command
arguments and then assumes PyTorch Lightning, a GPU accelerator, checkpoints, and
an externally downloaded dataset. A direct diagnostic launch stopped at
`ModuleNotFoundError: torch_geometric`; the RePAIR dataset is not included in the
checkout. The full upstream benchmark is therefore not reproducible in the clean
project environment without a separate GPU research environment and dataset.

Reusable metric contracts identified for a later clean implementation:

- translation RMSE with an explicit length unit;
- rotation error in degrees, while preferring a quaternion/geodesic definition
  over Euler-component RMSE for the product metric;
- neighbour consistency against an authoritative mating graph;
- overlap/Q_pos-like scoring with a fully specified sampling and tolerance policy;
- area-weighted precision, recall, and F1 for adjacency predictions;
- Chamfer/surface distance as a separate geometry metric with stated sampling.

Metric names alone are not sufficient for comparable results. Every implementation
must version its equation, alignment convention, unit, tolerances, sampling, and
aggregation behavior. Q_pos and overlap metrics stay in review until their exact
upstream definition and data assumptions are reproduced on a controlled fixture.

### Q_pos follow-up — 2026-10-04

The official `RePAIRProject/2D-baselines` README and evaluation script were
reviewed. Q_pos is tied to 2D alpha-mask area: the predicted assembly is globally
aligned to the reference using an anchor fragment, then per-fragment shared image
area is aggregated with fragment-area weighting. These raster, alignment and area
semantics are not equivalent to sampled 3D surface coverage. The repository still
has no explicit licence file, so its implementation remains reference-only and no
code was copied.

The local clean-room metric is deliberately named
`sampled_surface_overlap_f1` v1.0. It uses bidirectional nearest-sample coverage
under an explicit physical threshold, reports precision/recall/F1, and declares
uniform-fragment or reference-point-count weighting. It must not be labelled
Q_pos. See `docs/research/BENCHMARK_EXTENSIONS_V1.md`.

## RePAIR ground-truth mapping

The observed JSON is a top-level fragment-name mapping. Each fragment contains
`location`, `rotation_euler`, and scalar-first `rotation_quaternion`. The reference
reconstruction centers each source mesh, applies Blender-style XYZ rotations, and
then translates it. The JSON carries no schema version, unit, source frame, target
frame, or explicit centering policy.

The project-neutral `GroundTruthAssembly` v1 therefore requires:

- an assembly identifier and target coordinate frame;
- an explicit length unit and coordinate convention;
- one stable fragment identifier and mesh reference per entry;
- one rigid `Transform3D` from the fragment source frame to the assembly frame;
- normalized scalar-first quaternion rotation;
- a source-format label kept only as provenance.

The clean-room adapter requires unit and target frame as caller inputs instead of
guessing them. See `docs/architecture/GROUND_TRUTH_V1.md` for the normative local
contract.

## Reproduction boundary

The clean Python 3.12 project environment remains intentionally unpolluted by the
upstreams' GPU/native stacks. A future full benchmark should use isolated,
commit-pinned research environments and separately checksummed datasets. Completion
criteria are: native dependency installation, dataset provenance, a successful
unmodified upstream run, captured parameters/results, and comparison with local
controlled fixtures.

## Open3D ICP adapter follow-up — 2026-10-04

The Open3D 0.20.0 Python API and MIT-licensed upstream example were reviewed.
The project adapter follows the documented legacy point-to-point `registration_icp`
boundary: source and target point clouds, maximum correspondence distance, an
initial 4x4 transform, point-to-point estimation without scaling, and explicit
convergence criteria. No upstream implementation code was copied.

The adapter imports NumPy and Open3D lazily and is tested through a deterministic
solver port. Neither package is installed in `reconstellate-py312`, so the native
capability remains unavailable. Controlled tests compare the Open3D and TEASER++
adapters' transforms, residuals and confidence without pretending to be a native
runtime/performance benchmark.
