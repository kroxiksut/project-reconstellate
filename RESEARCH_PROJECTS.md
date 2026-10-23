# External Research Projects and Source Code

This document records projects that overlap with our task, the availability of their code/data and their concrete development value.

## 1. RePAIR Project

**Reconstructing the Past: Artificial Intelligence and Robotics Meet Cultural Heritage** is Horizon 2020 grant 964854. GitHub organisation: `https://github.com/RePAIRProject`.

The project is the closest to our fracture-driven track: automated assembly of broken frescoes and other objects, pairwise/group matching, ground truth, 2D/3D benchmarks and robotic physical assembly.

### Public repositories of high value

- `RePAIRProject/AAFR`: virtual assembly of broken objects by breaking curves; CC0-1.0. Direct adaptation candidate.
- `RePAIRProject/3D-baselines`: 3D baseline solvers plus evaluation metrics; MIT. Candidate for benchmark reuse and selected code reuse.
- `RePAIRProject/2D-baselines`: 2D solvers/metrics; no explicit licence found, reference only for now.
- `RePAIRProject/repair_ground_truth`: manual Blender assembly, JSON transform export and Open3D reconstruction reference; no explicit licence found.
- `RePAIRProject/pcd2images`: surface alignment and 3D-to-2D rendering pipeline; no explicit licence found.
- `RePAIRProject/starter-pack`: useful survey of acquisition → processing → pairwise matching → global puzzle solving, including libraries and literature.
- `RePAIRProject/fragment-restoration`: semantic motif segmentation for fresco fragments; useful later for domain-specific texture/motif features.

### Architectural takeaways

1. Explicit separation of preprocessing/segmentation, pairwise alignment and global solving.
2. `BreakingCurveCandidate` and `SurfaceRegion3D` as universal fracture-matching entities.
3. TEASER++ as a candidate for robust coarse registration before ICP/refinement.
4. Ground truth as transforms of source parts rather than only a merged mesh.
5. A benchmark layer with positional, neighbour and overlap metrics.
6. Manual assembly remains a full way to create ground truth and large assemblies.

### How our project differs

RePAIR focuses primarily on puzzle/reassembly of broken objects. Our distinctive track is profile-driven reconstruction: extracting partial profiles from 3D, approximating/combining them, searching a reference corpus of published/reference profiles and placing non-contacting parts relative to a proposed complete form.

## 2. AUTOMATA — grant 101158046

**AUTOMated enriched digitisation of Archaeological liThics and cerAmics** is a Horizon Europe project, 2024–2029.

CORDIS and the project website show active development of an integrated low-cost digitisation pipeline: robotic manipulation, 3D acquisition, archaeometric sensing, 2D/3D integration, metadata/ontology, FAIR and ECCCH interoperability. The periodic report identifies human-in-the-loop and expert control as baseline principles.

### Public deliverables useful to us

The project site publishes or lists:

- D2.1 Methodologies, scenarios and user requirements;
- D2.2 State of the art on enhanced digitisation;
- D2.3 System specification;
- D5.1 Ontology and Metadata scheme for enriched digitisation;
- D5.2 3D Database;
- D5.3 Reference enriched 3D data;
- D10.1 Data Management Plan.

D5.1 highlights the need to record software, hardware, process, calibration and paradata for reproducibility. This directly supports our provenance design.

AUTOMATA IPR plans promise open-source software outputs under GPL/MIT or equivalent, but **the main public GitHub source code was not found in the current search**. The project is therefore currently a source of requirements/metadata/deliverables rather than a code dependency.

### Actions

- D2.3, D5.1 and D5.2 were reviewed on 2026-08-30; see `docs/research/AUTOMATA_REVIEW.md` for storage/metadata implications;
- D5.3 is listed on the reports page but was not publicly retrievable on 2026-08-30; review it before finalising spatially anchored enriched-data support;
- periodically check Tools, GitHub and Software Heritage for released source code;
- compare its ontology with the archaeology domain pack without bringing archaeological semantics into universal core.

## 3. StAr-Doc — grant 101149176

**Standardisation and sustainability of material documentation in archaeology: virtual modelling and time consumption** is an MSCA project, 2024–2027.

Goals include a standardised documentation pipeline, 3D models from low/medium-budget photography devices, open-source orientation, a data repository and use of AI on standardised data. The pilot concerns Roman pottery.

CORDIS currently provides a Data Management Plan in Results; **no open software repository was found in the current search**.

### Value to us

- reference for low-cost acquisition and practical standardisation;
- possible future metrics for operation time/cost;
- comparison of documentation and metadata schemes;
- a potential source of pottery datasets/workflows once results are published.

### Actions

- monitor CORDIS Results, OpenAIRE and related websites for code/data releases;
- later compare its acquisition pipeline with our `Mesh Workspace` and a possible photogrammetry import/acquisition extension.

## 4. Pottery orientation and 3D profile-extraction literature

The per-fragment profile path is informed by the following primary sources:

- H. Mara and M. Kampel, *Automated Extraction of Profiles from 3D Models of Archaeological Fragments*. The method estimates an orientation/rotation axis, intersects the oriented triangulated fragment with several planes, selects a longest profile candidate and evaluates axis quality from the consistency of the resulting diameters. It also derives wall thickness from minimum/maximum radial distance. The reported failures for flat bases, handles, small pieces and weak curvature are requirements for explicit ambiguity rather than silent top-1 acceptance. Source: `https://www.researchgate.net/publication/228831419_Automated_Extraction_of_Profiles_from_3D_Models_of_Archaeological_Fragments`.
- H. Mara, B. Sablatnig and colleagues, *Profile-based Pottery Reconstruction*. It uses several section planes around an estimated axis and evaluates diameter consistency; it explicitly notes that a flat base with little curvature cannot be oriented reliably from the rotation axis alone. Source: `https://cvl.tuwien.ac.at/wp-content/uploads/2014/12/ACVA03.pdf`.
- A. Karasik and U. Smilansky, *3D scanning technology as a standard archaeological tool for pottery analysis: practice and theory*, Journal of Archaeological Science 35(5), DOI `10.1016/j.jas.2007.08.008`. It validates axis estimation and representative-profile drawing at collection scale, while noting instability for noisy data and small angular spans.
- M. I. Stamatopoulos and C.-N. Anagnostopoulos, *3D digital reassembling of archaeological ceramic pottery fragments based on their thickness profile*, `https://arxiv.org/abs/1601.05824`. It treats the thickness profile as persistent evidence for fragment comparison and reassembly.

Development implications are: a three-point circle is a seed rather than a final estimate; several orientation/axis/section candidates must be preserved; flat-base and weak-curvature branches need different evidence; outer and inner surfaces plus thickness are first-class profile data; and the combinatorial orientation × section × approximation × reference search must be cancellable, reproducible and uncertainty-aware.

## 5. Calibrated 2D rigid profile fitting

The dependency-free profile-curve baseline uses a clean-room two-dimensional specialization of
the least-squares rigid-alignment principle described by Wolfgang Kabsch. The primary references
are *A solution for the best rotation to relate two sets of vectors* (Acta Crystallographica A,
1976, `https://journals.iucr.org/paper?buy=yes&cnor=a12999`) and *A discussion of the solution for
the best rotation to relate two sets of vectors* (Acta Crystallographica A, 1978,
DOI `10.1107/S0567739478001680`). No source code or runtime dependency was copied from these
publications. The local implementation uses the closed-form 2D dot/cross form after centroid
subtraction, fixes calibrated scale at one, resamples by arc length, searches frozen reference
intervals and both height directions, and reports ranked residual-bearing alternatives.

This is a production baseline for open profile curves, not a material-section solver. Separate
outer/inner boundary semantics and an external labelled benchmark corpus remain required before a
material-section backend can be selected.

## 6. Monitoring status

| Project | Code found | Licence of usable code | Priority |
|---|---:|---|---|
| RePAIR | Yes | CC0, MIT plus repositories without explicit licences | Very high |
| AUTOMATA | Main code not found yet | Open-source releases announced | High for metadata/digitisation |
| StAr-Doc | Not found yet | — | Medium; monitor |

Update this file whenever a significant new project or public source-code/dataset release appears.
