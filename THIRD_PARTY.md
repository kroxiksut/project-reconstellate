# External Code Reuse Candidates

Before implementing a computational function, a reuse review is mandatory. Statuses are `DEPENDENCY`, `VENDOR/ADAPT`, `REFERENCE`, `REJECT` and `EVALUATE`.

The machine-readable authority is `third_party/registry.toml`; this document is
the corresponding human-readable review. Both must be updated together.

| Project | Licence | Relevant functions | Status |
|---|---|---|---|
| Qt for Python / Qt PDF 6.11.2 | GPL-3.0-only or commercial | raster image decoding, thumbnails and PDF page rasterisation | DEPENDENCY behind `SourceDocumentAdapter`; CDR not supported |
| LibreOffice / libcdr | MPL-2.0 or LGPL-3.0-or-later | optional CorelDRAW import and temporary CDR-to-PDF conversion | EVALUATE; capability adapter implemented, owner installation still required |
| RePAIRProject/AAFR | CC0-1.0 | breaking curves, segmentation, region pairing, TEASER++/ICP registration, broken-object reassembly | REFERENCE; selectively ADAPT behind contracts |
| RePAIRProject/3D-baselines | MIT | 3D assembly baselines, SE(3) prediction approaches, evaluation metrics | REFERENCE / benchmark compatibility |
| RePAIRProject/repair_ground_truth | no licence found in repository | manual Blender assembly, JSON transforms, Open3D reconstruction reference | REFERENCE; clean-room format adapter only |
| RePAIRProject/pcd2images | no explicit licence found | plane-normal alignment, 3D-to-2D rendering, Open3D/vedo/Blender workflow | REFERENCE until licence clarified |
| RePAIRProject/2D-baselines | no explicit licence found | geometric/genetic 2D solvers, Q_pos/neighbour metrics | REFERENCE until licence clarified |
| RePAIRProject/starter-pack | see repository | survey of fragment processing, segmentation, registration, datasets/papers | REFERENCE |
| TEASER++ | MIT | robust coarse/global registration | OPTIONAL DEPENDENCY behind adapter |
| NumPy 2.5.4 | BSD-3-Clause and bundled compatible licences | array representation for computational backends | OPTIONAL DEPENDENCY; direct dependency of the raster backend |
| OpenCV / opencv-python-headless 5.0.0.93 | Apache-2.0 | raster processing, contours, preprocessing | OPTIONAL DEPENDENCY behind the raster-digitizer backend contract; no OpenCV GUI |
| Trimesh | MIT | mesh IO, plane sections, section series | USE candidate |
| Open3D | MIT | point selection, plane segmentation, registration, ICP/GICP/global registration | USE candidate |
| MeshLab | GPL | manual alignment UX, point-based alignment, ICP/global alignment, mesh tools | STUDY / possible reuse under GPL strategy |
| VCGlib | GPL | geometry, point matching, registration primitives | STUDY / possible reuse under GPL strategy |
| PCL | BSD | point clouds, ICP/GICP/NDT, features | EVALUATE |
| CCCoreLib | LGPL | registration/comparison algorithms | EVALUATE |
| VTK/PyVista | BSD-compatible | scientific 3D visualisation | EVALUATE/USE candidate |
| Potrace | GPL | raster-to-vector tracing | EVALUATE |
| PDFium / MuPDF alternatives | varies | PDF page rasterisation | EVALUATE |
| Kabsch rigid-alignment papers (1976/1978) | publication; no software licence | least-squares rigid rotation principle | REFERENCE only; clean-room 2D implementation, no copied code or runtime dependency |

## RePAIR Project — priority review

### AAFR

The most valuable discovered repository for direct technical reuse. Pipeline:

`point cloud → whole/border graphs → breaking-curve penalties → region segmentation → pairwise region registration → registration evaluation → best transform`.

The README states that the current registration path uses TEASER++ because it is more robust to initial position, while ICP remains an alternative. The code is CC0-1.0, making it legally much more convenient to adapt than MeshLab/VCG. Before use, audit quality, dependencies and numerical robustness.

### 3D-baselines

An MIT-licensed repository with baseline solvers and benchmark metrics for the RePAIR Dataset. It is useful less as a ready production solver and more as:

- a reference architecture for multi-part SE(3) assembly;
- a set of baselines against which to compare our methods;
- a source of ideas/implementations for Q_pos-like, RMSE and neighbour-consistency metrics.

### repair_ground_truth

It supports the chosen human-first approach: RePAIR manually aligns fragments in Blender, then exports rotation/translation to JSON and reproduces the assembly through Open3D. We should support an analogous ground-truth model inside the project. Do not copy code until an explicit licence is found.

### pcd2images

It is useful for automatic orientation by planar-surface normal and transforming a 3D fragment into a 2D representation. Its README describes manual Blender alignment, subsequent orientation/rendering and Open3D. Use as a reference until its licence is clarified.

## Impact on licence strategy

The project licence is GPL-3.0-or-later. This permits later GPL-compatible reuse,
but every dependency or adapted code path still requires its own provenance and
compatibility review. RePAIR CC0/MIT components do not require the GPL choice;
the unlicensed `repair_ground_truth` repository remains reference-only.

The reproducibility audit and exact upstream commits are recorded in
`docs/research/REUSE_AUDIT_2026-08-30.md`.

The profile-curve fitting baseline in
`services/src/reconstellate_services/profile_fitting_backend.py` is a local clean-room
implementation of the published least-squares rigid-alignment principle. It introduces no
third-party package or vendored source. Its scientific references and remaining validation scope
are recorded in `RESEARCH_PROJECTS.md`; boundary-aware material-section fitting is deliberately
not claimed.

## Rules for including external code

1. Never copy code without an explicit licence.
2. For `VENDOR/ADAPT`, record upstream URL, commit/tag, licence and local modifications.
3. For scientific methods, preserve a link to the publication and baseline parameters.
4. An external library must not define the public domain model; isolate it behind an adapter.
5. Before writing an ICP, fracture matcher, global registration or benchmark metric, review the listed implementations first.
