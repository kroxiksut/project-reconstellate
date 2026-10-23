# Registration Contracts and Adapters v1

## Scope

Registration estimates a rigid transform between explicit moving and fixed
coordinate frames. It returns candidates only: it does not confirm a physical
join, global placement, object identity, or archaeological interpretation.

The v1 slice contains:

- a versioned backend request;
- an immutable manual-alignment seed;
- TEASER++ coarse-registration and Open3D ICP-refinement adapters;
- dependency-free rigid-transform conversions shared by adapters;
- controlled transform comparison independent of backend ranking.

## Request and seed invariants

`RegistrationRequest` requires distinct moving/fixed objects and frames,
canonical unique parameters, and an initial transform that connects exactly the
declared frames. `RegistrationSeed` is a first-class derivative of one accepted
alignment preview. Its provenance includes both objects, the preview, its exact
transform, and every manual evidence identity.

Converting a seed to a request retains the same immutable `Transform3D`; it does
not re-evaluate plane/axis/frame alignment. A seed is not a registration result
and cannot create or confirm `FragmentJoin` or `FragmentPlacement`.

## Open3D point-to-point ICP

`Open3DIcpRegistrationBackend` is an optional adapter. Its v1 policy is:

- point-to-point estimation only;
- rigid transform only, with scaling disabled;
- explicit initial transform required by default;
- caller-owned frozen source and target samples;
- explicit maximum correspondence distance and convergence criteria;
- result fitness mapped to confidence and inlier RMSE retained as residual;
- runtime version and seed transform identity retained in provenance.

Point-to-plane ICP is deferred until a versioned normal source and normal-quality
policy exist. The adapter does not estimate normals silently.

The native bridge imports NumPy and Open3D only when invoked. Missing optional
packages raise `BackendUnavailableError`; importing the product packages remains
safe. The approved Python environment currently contains neither package.

## Controlled comparison

`RegistrationComparisonService` compares candidate transforms to an independent
expected transform in the same frames. It reports translation error, quaternion
geodesic rotation error, backend residual and backend confidence separately.
Results use deterministic backend-id order and are not automatically ranked or
accepted. Tests exercise TEASER++ and Open3D adapters through deterministic
solver ports; this validates contracts and mappings, not native speed or
numerical robustness.
