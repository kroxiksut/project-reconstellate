# General Technical Specification

## 1. Purpose

Develop a universal local-first desktop platform for digitising, analysing, matching, assembling and reconstructing objects from two-dimensional profiles, three-dimensional models and fragments. The platform combines a manual research workflow with progressively introduced automation. It must never hide result provenance or replace an expert decision with a “magic button”.

The first domain is archaeological pottery. The architecture must not restrict the system to pottery, archaeology, solids of revolution or museum objects: the same mechanisms should apply to restoration, palaeontology, mosaics, sculpture, architecture and engineering objects.

## 2. Key principles

1. **Universal geometry core.** Core contains no domain entities such as `Vessel`, `Pottery`, `Rim` or `Base`; domain semantics are supplied by domain packs.
2. **Local-first.** All heavy computation runs locally; 3D models are not sent to a server by default.
3. **Source files stay with the user.** PDFs, images and mesh files are opened by path and are not copied into a project. A removable cache is allowed.
4. **Human in the loop.** A researcher can perform manually, confirm, reject or correct every critical stage.
5. **Obvious manual assembly first.** Small fragments that a researcher can join confidently should first become larger assemblies. More informative input geometry reduces the automatic search space.
6. **Non-destructive workflow.** Source meshes and images are never changed; orientation and assembly are transforms and relations between entities.
7. **Reproducibility and provenance.** Derived results store sources, algorithm, version, parameters, manual changes, metrics and confidence assessment.
8. **Hypotheses instead of one answer.** Orientation, section, approximation, matching, assembly and reconstruction may have several alternatives.
9. **Reuse-first.** Before implementing a computational function, review mature OSS code, licences and benchmark implementations.
10. **Modular backends.** Open3D, Trimesh, TEASER++, MeshLab/VCGlib, PCL, CCCoreLib and other implementations are connected through stable interfaces.
11. **Future network layer.** A shared corpus/API and synchronisation are accommodated architecturally but are not required for the desktop application.
12. **Measurability.** Automated and semi-automated methods require reproducible metrics and testing on ground truth and synthetically fractured objects.

## 3. Two complementary reconstruction tracks

### 3.1. Profile-driven reconstruction

The primary early scenario is:

`publications/reference objects → ReferenceProfile` + `3D fragments → Partial/ObservedProfile` → approximation and combination → compatible complete-profile search → geometric hypothesis generation → source 3D-fragment placement → validation.

The scenario “base + top/rim + additional fragments” is especially important: partial profiles from characteristic parts jointly constrain the set of possible complete forms.

### 3.2. Fracture-driven reassembly

The second track assembles directly contacting parts through fracture geometry, boundaries, breaking curves, surfaces and other features. It is used for semi-automatic `FragmentJoin` candidate search and for creating larger `FragmentAssembly` objects before global reconstruction.

The tracks must interact: local assembly reduces the number of fragments, while a profile-driven hypothesis helps place non-contacting assemblies relative to a common form.

## 4. Main user workflows

### 4.1. Digitising profiles from publications

PDF/CDR/image → sheet → ROI for one or more profiles → one or more scale ROIs → explicit calibration assignment → explicit profile axis and section-side selection → semi-automatic vectorisation → manual editing → `ObservedProfile`/`ReferenceProfile`.

One sheet may contain several profile drawings. Each drawing may have its own scale, several drawings may explicitly share one scale, or both patterns may occur on the same sheet. Scale proximity is only a UI hint: every profile region explicitly references its calibration, and no new scale is silently applied to every region on the sheet.

A publication drawing may combine an artistic exterior view on one side of a drawn centreline with the technical section/profile on the other. Raster digitisation extracts only the explicitly selected profile half; it must not trace or mirror the artistic half into a closed full-vessel silhouette. The researcher records the centreline as explicit axis evidence and selects which side of the directed axis contains the technical profile. That axis/revision and side are inputs to every candidate and are preserved for later coordinate-frame construction and surface-of-revolution reconstruction. Calibration alone does not define the axis.

For a complete hollow object, the extracted half-profile is a closed loop around the material section: outer surface, base section, inner surface and rim thickness. In the normal publication workflow that loop is already drawn in the source and is traced as evidence; the digitiser must not invent a closure merely to make an open extraction valid. It is not closed by a radial segment across the mouth from the axis to the rim. Revolving such a mouth-closing segment would incorrectly create a top cap; the application must validate contour topology explicitly rather than silently closing gaps. Partial or damaged profiles may remain open only as explicitly typed observations/hypotheses and are not directly treated as complete reconstructable shells.

The baseline desktop import accepts still-image formats advertised by an approved decoder capability. PDF and CorelDRAW CDR documents are inspected through adapters: a one-page document opens directly, while a multi-page document requires the researcher to mark one or more pages containing profile drawings before import is confirmed. Each selected page becomes a separately addressable raster sheet under the same external document. Direct PDF/CDR vector extraction remains a future importer.

### 4.2. Preparing 3D fragments

External OBJ/PLY/STL → units and source verification → per-fragment geometric analysis → alternative orientation/axis/plane hypotheses → section/profile candidates with thickness → reference-profile matching and approximation → optional `FragmentPlacement` hypotheses. Direct physical assembly is a separate optional branch and is not a prerequisite for extracting a profile from one fragment.

Semi-automatic orientation strategies are planned for characteristic parts of the first domain:

- base or base fragment: estimate one or more support/base regions and planes, place each candidate “base down”, then evaluate concentric-circle and radial-section evidence; a nearly flat base plane alone does not determine the vessel axis or its origin;
- rim/top or curved wall: use a user-provided three-point circle only as an initial radius/centre seed, then robustly refine it against many surface/boundary samples and several slices; short arcs, near-collinear points and noisy scans must yield high uncertainty or several alternatives rather than a false precise radius;
- general wall: estimate normals, local curvature and candidate surface-of-revolution axes, then search meridional section planes through each candidate axis; a weakly curved or nearly flat wall remains ambiguous and must not be treated as a meaningful profile merely because the scan lies flat in its source coordinates;
- any characteristic class may fall back to manual constraints, but manual assembly of multiple fragments is not required for the first profile extraction.

Core represents these through generic constraints (`support_plane`, `boundary_plane`, `axis`, `landmark`, `normal`) without pottery-specific functions.

### 4.3. Manual and semi-automatic assembly

The researcher must be able to assemble fragments manually in 3D when direct physical contact is actually being investigated, record corresponding points/regions, create a `FragmentJoin` with status `candidate`, `probable`, `confirmed` or `rejected`, and then use automation only to refine a join or find non-obvious candidates. This workflow follows, rather than blocks, independent fragment analysis and profile extraction.

The ground-truth workflow preserves transforms for every source fragment and exports them independently from any derived merged mesh.

### 4.4. Extracting profiles from 3D

`MeshObject/FragmentAssembly + orientation hypothesis + SectionDefinition → one or more ObservedProfile candidates`.

The extractor intersects triangles with each requested plane and preserves the separate outer and inner material boundaries wherever the scan supports both. It derives wall thickness along the section from those paired boundaries and records missing, ambiguous and fracture-contaminated intervals explicitly. It never substitutes the mesh's import pose for an orientation hypothesis.

For a complete object, one fragment or an assembly, `ProfileSeries` may be generated around a candidate axis with arbitrary angular step. Candidate quality considers angular support, section length, radius consistency, outer/inner continuity, thickness plausibility and fit residuals. The longest section is a candidate, not an automatic truth. A 360-degree search, several candidate axes and mass profile generation belong to the cancellable, resource-bounded research track.

### 4.5. Approximating and combining profiles

An observed profile is not assumed to be final form. The system supports smoothing, parametric/spline approximations, generation of several tolerance-bounded variants, explicit extrapolation and combining profiles from several fragments into a `CombinedProfileHypothesis`. Approximation preserves outer and inner boundaries and exposes a thickness function or thickness samples rather than reducing a wall to one centreline.

### 4.6. Matching against a profile corpus

A partial or combined profile is matched against a local reference corpus. The system searches for the observed segment within a full profile, calculates outer-surface, inner-surface and thickness residuals and ranks candidates. A large corpus uses `candidate retrieval → precise fitting`. A reference match may propose height, orientation and radial placement in a common vessel frame, but the resulting `FragmentPlacement` remains a hypothesis.

Thickness continuity is a placement signal: a thick basal observation should normally align with the compatible thick interval of a candidate reference or neighbouring partial profile rather than an unrelated thin upper interval. This is scored together with thickness gradient and uncertainty, not encoded as a universal monotonic rule, because rims, necks, bases and manufacturing transitions may legitimately thicken in different directions.

For archaeological domain workflows, candidate retrieval and ranking may also use explicitly recorded cultural, chronological and geographical context. These values may be imported assertions or researcher hypotheses and therefore retain source, author/method, status, confidence and uncertainty. Geometry score and each context component are shown separately. Context acts as a soft ranking constraint by default; a cultural attribution or date must not become a fact merely because a geometrically similar profile ranks highly. Strict filtering is an explicit user choice and the frozen search context is preserved with the resulting match hypothesis.

### 4.7. Reconstruction and placement of non-contacting parts

A full profile or hypothesis generates a 3D candidate. Surface of revolution is the first method for solids of revolution, but the API must not be restricted to it. Source 3D fragments are placed relative to the candidate manually, through correspondences or automatically, followed by 2D and 3D validation.

Directly revolving one complete profile digitised from a publication is a valid optional utility, but it is not the primary purpose of the raster-profile workflow and is deferred from the current desktop baseline. The immediate product value of digitised publication profiles is comparison, candidate retrieval, precise fitting and the creation of inspectable `ProfileMatchHypothesis` results. Reconstruction becomes meaningful when it consumes an explicitly selected complete-profile hypothesis, combined partial profiles and/or 3D-fragment placement inputs rather than being presented as the automatic next step after acceptance.

### 4.8. Technical documentation

The illustration module is universal. It produces vector sections, contours, hatching, dimensions, labels, scale and sheets. Formatting rules are supplied by style/domain packs and may depend on domain, country, journal, museum or organisation.

## 5. Profile data types

- `ObservedProfile`: a directly digitised or 3D-extracted profile;
- `ApproximatedProfile`: mathematically processed observed profile;
- `ProfileHypothesis`: profile with explicitly reconstructed/extrapolated regions;
- `CombinedProfileHypothesis`: hypothesis combining several partial profiles;
- `ReferenceProfile`: profile from a publication, reference object or reference corpus;
- `ProfileSeries`: ordered set of profiles, for example by angle around an axis.

## 6. Storage and portability

SQLite stores metadata, profiles, transforms, relationships, hypothesis states, history, provenance and metrics. Source publications and heavy 3D files are not copied. An external file record stores path, hash, size, mtime, format, units and availability state. `Relink source` is required.

An exportable portable project package may later allow the user to choose whether external files are included.

## 7. Ground truth, benchmarking and validation

The system supports manual ground-truth creation through its own workspace and/or external tools. The minimum ground-truth record contains source fragment ids, rigid transforms, neighbour/join relationships and confirmation source.

Benchmarks must support position/rotation, geometric agreement, neighbour consistency, profile residual, surface-distance and domain-specific metrics. A separate research pipeline must be able to synthetically fracture a complete 3D model and compare reconstruction with the original.

## 8. External projects as source material

RePAIR Project is the primary external engineering reference for fracture-driven reassembly and benchmarking. Priority references include:

- AAFR: breaking curves → segmentation → region registration → evaluation; TEASER++/ICP;
- 3D-baselines: baseline assembly solvers and metrics;
- repair_ground_truth: manual Blender assembly and JSON transform export;
- pcd2images: plane-normal orientation and 3D-to-2D workflow;
- starter-pack: survey of pipeline, registration and fragment-processing approaches.

AUTOMATA is a reference for scalable 3D digitisation, human-in-the-loop work, FAIR, provenance/metadata, 2D+3D representation and future interoperability. StAr-Doc is a reference for documentation standardisation, low/medium-cost photogrammetry and measuring labour cost.

Details and source status are maintained in `RESEARCH_PROJECTS.md` and `THIRD_PARTY.md`.

## 9. Interface and technologies

The primary GUI is Python + PySide6. GUI calls application services and contains no computational algorithms. Baseline candidates are OpenCV, Trimesh, Open3D, NumPy/SciPy, SQLite and VTK/PyVistaQt. TEASER++ and RePAIR code must be prototyped before writing internal equivalents. Rust/C++ are used for unique algorithms or confirmed bottlenecks.

## 10. Licensing

The working project licence remains GPL-3.0-or-later pending a separate licence review. New findings reduce the need for GPL solely for reuse: AAFR is CC0 and RePAIR 3D-baselines are MIT. Before directly copying GPL code, compare GPL-3.0-or-later with MPL-2.0 in light of future extension plans.

Code without an explicit licence must not be copied; it may be used as a reference until rights are clarified. User data, exported models and illustrations do not become GPL automatically because of the application licence.

## 11. Stages

**Baseline A — raster/profile:** source → ROI/scale → editable profile → local corpus.

**Baseline B — human-first 3D:** mesh → per-fragment geometry/orientation hypotheses → section/profile candidates with thickness → profile comparison and placement hypotheses; direct-contact assembly is an optional parallel branch.

**Baseline C — profile-guided reconstruction:** several partial profiles → matching → candidate geometry → fragment placement → validation.

**Baseline D — assisted fracture matching:** breaking-curve/surface candidate matching and semi-automatic `FragmentJoin` creation.

**Research Track:** candidate axes, 360-degree profile series, profile-approximation families, multi-fragment global hypotheses, automatic fracture assembly, learned registration, pruning/ranking and synthetic fracture benchmarks.

## 12. Architecture readiness criterion

The same computational workflow must be available from desktop GUI, future CLI/batch and future API through application services. An experimental backend can be replaced without changing the data model or user project.
