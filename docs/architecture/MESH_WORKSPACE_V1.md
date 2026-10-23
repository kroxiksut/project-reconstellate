# Mesh Workspace Contracts and Readers v1

## Object and source identity

`MeshObject` is a versioned, non-destructive reference to one exact external
source fingerprint. It records format, coordinate frame, bounds, vertex/triangle
counts, unit status and provenance. Decoded `MeshGeometry` is transient input to
viewing and computation; it is not a replacement for the original OBJ, PLY or
STL file.

The import service checks source availability and content identity before
decoding. The reader checks SHA-256 and byte size again at its boundary. Missing
or changed source content is never silently decoded under an existing mesh
identity.

## Units

OBJ, PLY and STL coordinates do not provide a sufficiently reliable universal
physical-unit contract for this workflow. Import therefore has two states:

- `USER_DECLARED`: the caller explicitly supplies millimetres, centimetres or
  metres;
- `UNRESOLVED`: no physical unit is attached and metric downstream operations
  must remain blocked.

Pixel and unitless values cannot be presented as a declared physical mesh unit.
Coordinate magnitude, filename and scanner/vendor comments never infer units.

## Built-in reader scope

The dependency-free v1 reader supports:

- OBJ positional vertices and polygon faces, including positive/negative vertex
  indices and optional slash-separated face fields;
- PLY 1.0 ASCII, binary little-endian and binary big-endian scalar/list
  properties, extracting `x/y/z` vertices and `vertex_index(es)` faces;
- ASCII and binary STL triangle geometry.

Polygon faces use deterministic triangle-fan expansion. Unknown OBJ appearance
records and unknown PLY elements/properties are ignored. STL normals, ambiguous
vendor colour extensions, materials, textures and scene hierarchy are not
promoted into v1 geometry. Readers do not repair topology, merge duplicate STL
vertices, recalculate normals or mutate source bytes.

The supplied Tvorogovo files decode as:

| Source | Vertices | Triangles | Unit state |
|---|---:|---:|---|
| `2014-01-27-Tvorogovo-B120-dno-P.STL` | 294,357 | 98,119 | unresolved |
| `2014-01-27-Tvorogovo-B120-Chast-plechika-P.PLY` | 23,326 | 46,545 | unresolved |
| `2014-01-27-Tvorogovo-B120-Chast-gorla-P.PLY` | 51,967 | 103,264 | unresolved |

## Viewer boundary and availability

`MeshViewerScene` is a read-only projection of exact mesh identity, transient
geometry, one transform, source availability and generic constraint displays.
The application passes it to `MeshViewerAdapter`; rendering implementation and
widget events stay outside core and services. When the source is missing or has
changed, the scene reports that state and contains no decoded geometry.

## Manual transforms

Numeric absolute edits and gizmo deltas create new immutable transforms and
`ManualMeshTransformRevision` records. Gizmo translation is expressed in the
target frame; rotation is composed in the target frame around the current object
origin. Every revision cites the mesh object, predecessor transform and manual
history. Source vertices and source files are never rewritten.

## Generic orientation constraints

The core kinds are `support_plane`, `boundary_plane`, `axis`, `normal` and
`landmark`. Directional constraints require a unit direction; landmarks forbid
one. All constraints retain an anchor, tolerance, evidence identity and
provenance. Viewer status is explicitly `proposed`, `satisfied`, `violated` or
`ambiguous`. Pottery-specific roles and automatic acceptance do not belong here.

## Generic feature extraction and orientation analysis

`MeshFeatureSet` is the dependency-free baseline shared by orientation,
registration seeding and section workflows. It contains connected triangle
components, ordered boundary paths, triangle and vertex normals, a principal
frame, local normal-deviation curvature, coplanar regions and circular boundary
patches. These are geometric observations only; domain packs assign semantic
labels.

`OrientationAnalysisRequest` binds an analysis to the exact `MeshObject`, source
fingerprint, coordinate frame, declared physical unit, backend/version and
parameters. Unresolved units block the request. A result preserves all ranked
support-plane, boundary-plane, axis and normal candidates with residual,
support, uncertainty and explicit status. Rank does not mean acceptance.
Ambiguous and low-support candidates remain inspectable hypotheses.

The profile-extraction gate accepts either an explicitly accepted orientation
candidate or an explicitly parameterised research sweep. An import pose cannot
act as orientation evidence.

## Circle evidence

A manual three-point circle seed records all three picked points and evidence
identities. Collinearity, insufficient angular span and poor conditioning are
rejected before a result is created. Refinement projects additional samples into
the seed plane, performs robust inlier selection against the manual seed, fits a
circle and returns residual, support, uncertainty and seed lineage. It does not
replace the manual evidence.

## Alignment preview and apply

`AlignmentPrimitive3D` supports point, line/axis, plane/normal, circle, surface
region, principal frame/bounds and coordinate frame inputs. `AlignmentCommand`
always names the exact source object and revision plus explicit target geometry.
The application service previews point-to-point, directional, frame-to-frame,
three-point-frame and circle-normal-to-frame rigid transforms. Preview contains
constraint residuals, diagnostics and alternatives, including axis reversal and
the unconstrained twist of a circle normal.

Only explicit apply creates a new derived transform with manual-history
provenance; neither preview nor apply changes mesh vertices. Camera alignment
has separate command/result types and cannot produce `Transform3D`. Adapter-
neutral context projections expose one preview to orientation hypotheses,
assembly drafts, fragment placements, registration seeds and section-frame
definitions without importing Qt or context-specific domain models into core.
