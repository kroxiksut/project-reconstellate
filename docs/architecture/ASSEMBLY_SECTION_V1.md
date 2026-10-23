# Fragment Assembly and 3D Section Contracts v1

## Direct-contact assembly

`FragmentAssembly` is a versioned aggregate for physical, directly contacting
parts. A member references an exact `MeshObject` or nested assembly revision and
stores a rigid transform from the member frame into the assembly frame. Member
identities are unique, nesting is acyclic, and every revision cites the member
revisions and transforms in provenance. Non-contacting whole-form placement is
not represented by this aggregate.

Manual numeric alignment creates a new immutable assembly revision. A reviewed
assembly is also a new revision; neither action modifies member meshes or prior
transforms. Nested transforms retain their frame boundaries rather than being
flattened into source coordinates.

`FragmentJoin` represents one direct physical correspondence between two parts.
Point, region and boundary correspondences are typed evidence. The join stores
the proposed transform, method/backend identity and version, score, uncertainty,
provenance and one of `candidate`, `probable`, `confirmed` or `rejected`.
Automated creation is limited to `candidate`; only an explicit researcher
decision can create a confirmed revision.

Merged mesh export is an explicit derived operation over one exact assembly
revision and exact member geometry snapshots. It transforms copied vertex
values into the assembly frame and never rewrites source geometry or source
files. The merged mesh is not ground truth and does not replace members, joins
or their transforms.

## Section definition and input

`SectionDefinition` binds one plane to an exact mesh-object or assembly revision,
selected orientation revision, section-frame alignment projection, source and
section coordinate frames, physical units, intersection tolerance and effective
parameters. Only an alignment projection whose context is `SECTION_FRAME` and
whose parent is the selected orientation revision is accepted. Camera alignment
cannot satisfy this contract.

For a mesh object, extraction receives exactly one immutable geometry snapshot.
For an assembly, it receives one or more member snapshots plus their exact
member-to-source transforms. The extractor applies transforms transiently and
does not require or create a merged mesh.

## Dependency-free baseline extraction

The baseline backend intersects each non-coplanar triangle with the requested
plane under the definition tolerance. Nearby endpoints are clustered,
intersection segments are assembled into ordered open chains or closed loops,
and branching, gaps, coplanar triangles and fracture-marked triangles remain
explicit diagnostics. Inverted triangle winding does not alter intersection
geometry.

Every candidate reports total length, angular support, continuity, optional
radius consistency, plane residual, uncertainty and deterministic reasons.
`VALID`, `DEGENERATE` and `INVALID` describe computational quality; none of them
means that a profile has been accepted.

Closed paths are ranked geometrically into exterior, interior and ambiguous
material-boundary candidates. When an exterior/interior pair is available, the
baseline returns inspectable thickness samples and preserves missing,
ambiguous or fracture-contaminated states instead of inventing a centreline.
Domain packs may review or relabel candidates but cannot change generic core
semantics.

## Section families

`SectionFamilyDefinition` supports reproducible radial angle ranges and
concentric parallel offsets. It retains the exact source/orientation/alignment
revisions, physical units, evidence identity and a resource budget. Fixed-step
and bounded adaptive radial sampling produce independent versioned section
definitions. Exceeding the section-count budget is an error rather than silent
truncation. The longest result remains one candidate among alternatives.

The initial verification matrix covers curved and weakly curved walls, short
arcs, near-flat and ring bases, thickness variation, thickened rims, noisy and
holed meshes, fracture contamination and inverted normals, plus transformed
assembly and coplanar-degeneracy cases.
