# Reconstruction and Technical Illustration v1

## Scope

This baseline implements a headless, dependency-free reconstruction utility and a generic vector-scene generator. It does not activate the deferred desktop single-profile workflow, select a unique reconstruction automatically or persist generated mesh bytes in SQLite.

## Reconstruction contracts

`ReconstructionMethodSpec` identifies a method and version and reports required inputs, supported topology and capabilities without assuming that every future method is rotational. The baseline `surface-of-revolution` method requires physical units, a separate exact axis revision and a complete closed material-section loop.

`ReconstructionSetup` is provisional. It has no entity identity and cancellation creates nothing. It contains the accepted profile and acceptance revisions, profile geometry, explicit axis and axis revision, method parameters, optional `ReferenceSearchContext` and zero or more analogue references.

Preflight reports named satisfied or violated constraints. It rejects pixel or unitless geometry, partial/open contours, geometry that differs from the accepted profile, contours crossing the axis and a synthetic top segment from the axis to the rim. A genuine material boundary may still reach the axis near the base.

Preview is transient. `ReconstructionPreview` freezes a deterministic key over all effective inputs together with backend and method versions. A failed preflight or backend call returns diagnostics but no hypothesis or derived-geometry reference. Confirmation is allowed only when the successful preview key and backend identity still match the setup.

Confirmation creates three immutable values:

- `ReconstructionInputSnapshot`, with geometric and contextual parents kept as explicit fields;
- `GeneratedGeometryReference`, with a derived storage key, canonical content hash, bounds, counts and provenance;
- `ReconstructionHypothesis`, initially a candidate with metrics, uncertainty and optional `FragmentPlacement` parents.

Analogue references are provenance and arguments only. The surface-of-revolution backend never copies, averages or modifies their geometry.

## Surface-of-revolution baseline

The backend projects each material-loop point into axial and radial coordinates relative to the supplied `Axis2D`, samples each ring deterministically and connects adjacent rings with triangles. Source profile geometry is not mutated. The result is a derived `MeshGeometry`; changing radial sampling changes the review snapshot and requires a new preview.

## Technical illustration contracts

`TechnicalIllustrationScene` is a derived vector scene over one exact source revision and coordinate frame. It records an `IllustrationStyle`, physical `IllustrationSheet`, `DrawingScale`, export parameters and provenance.

The v1 profile scene contains generic section, contour, hatching, dimension and label primitives. Primitive ordinals are deterministic and vector geometry remains independent of a renderer or export format. Rendering to SVG, DXF or another format is an adapter responsibility.

Style providers form the extension boundary. Generic contracts contain only drawing properties. The archaeology pack supplies `reference_archaeological_style()` as an explicit reference preset with its own provider identity and extension parameters. It is not a universal geometry rule or a hidden default.

## Verification

Fixtures cover complete profile-to-mesh generation, partial/open input, an axis-to-rim mouth cap, cancellation, preflight and backend preview failure, stale review snapshots, contextual analogue provenance, all vector primitive kinds, sheet/scale metadata and the archaeology domain preset. Architecture tests prevent the domain pack from importing UI, storage, services or backend adapters.
