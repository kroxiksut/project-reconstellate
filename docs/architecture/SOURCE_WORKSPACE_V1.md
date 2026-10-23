# Source Workspace v1

## Scope

Source Workspace prepares immutable raster evidence for downstream digitisation. It owns
external-file inspection and relinking, page selection, transient page rendering, raster ROI
revision history, profile-axis evidence and construction of a versioned `RasterRequest`.
It does not extract contours, apply calibration, embed source files, or contain GUI event
handlers.

## Adapter boundary

`SourceDocumentAdapter` isolates media-specific image, PDF and CDR readers from the
application service. An adapter exposes two operations:

- `inspect(path)` returns contiguous zero-based page metadata, content classification,
  rasterisation provenance and optional transient thumbnails;
- `render(path, page_index, rasterisation)` returns transient image bytes for presentation.

Adapters are selected by the inspected MIME type. Decoder failures remain adapter errors and
must not create source, page or ROI records. Thumbnail and rendered image bytes are never
written to project storage.

The production desktop composition uses Qt for Python 6.11.2 behind this contract:

- `QtRasterImageAdapter` supports PNG, JPEG, TIFF, BMP and WebP while recording original
  dimensions, DPI, auto-transform policy, Qt version and PNG presentation encoding;
- `QtPdfDocumentAdapter` inspects all PDF pages, creates transient thumbnails and rasterises
  selected pages with an explicit DPI and renderer version.

LibreOffice/libcdr is the reviewed optional CDR path. When an owner-installed `soffice` is
discoverable, `LibreOfficeCdrAdapter` converts one external CDR into a temporary PDF using a
non-shell argv, timeout and isolated temporary directory, then delegates page inspection/render
to QtPdf. The temporary PDF is deleted and never becomes project data. Without `soffice`, CDR
produces an unsupported-media capability error; the application never claims inactive support.

Fingerprinting, document inspection/thumbnails and page rendering run through the desktop
background runner. Only immutable inputs cross into workers; SQLite reads/writes and source/page
registration remain on the owning UI thread. Per-key generations suppress late render results.

## Registration and page lifecycle

`SourcePageWorkspaceService.prepare` hashes the external file and obtains all page metadata
before a project record is created. Registration requires a non-empty, ordered, unique set of
page indexes. `SQLiteSourceDocumentRepository.save_source_with_pages` stores one
`ExternalSource` and all selected `RasterPageReference` records in one transaction. A failure
while writing any page rolls the source record back as well.

Later selections use `add_selected_pages`. The service first verifies that the current file
matches the registered fingerprint, then adds only pages not already registered. The existing
`ExternalSource` is not duplicated.

External source bytes stay at their original path. Availability can be `available`, `missing`
or `changed`. Relinking accepts only content matching the registered SHA-256 and byte size;
accepted previous paths remain in persisted source metadata.

## ROI and axis evidence

Profile and scale ROIs use the same generic `RasterRegionRevision` type and differ by
`RasterRegionRole`. Creation and move/resize operations append immutable revisions. Deletion
is represented by a non-destructive retirement record introduced by SQLite migration v4; the
source image and revision history are preserved.

`SourceProfileWorkspace` is a thin Qt projection over these operations. It switches persisted
pages, displays transient renders, distinguishes profile and scale overlays by label and colour,
and forwards create/move/resize/retire actions to `SourcePageWorkspaceService`. Missing, changed
or failed-to-render sources retain their stored ROI evidence and expose an explicit recovery
state.

Each profile ROI can have explicit `RasterProfileAxisEvidence`. Axis evidence binds the exact
page and profile-region revision, pixel endpoints, left/right technical section side,
provenance and its own revision identity. The artistic half of the source remains evidence and
is not rewritten.

## Calibration editing and alternatives

A scale ROI may own several independent current `CalibrationRevision` identities. They are
alternative hypotheses, not a last-write-wins property of the ROI. The desktop selector keeps
every alternative visible. Duplicating a calibration copies segment/value inputs into revision
one of a new stable calibration id and deliberately copies no evidence, run, candidate, review,
manual history or accepted profile.

Segment geometry and physical interpretation are separate service commands. A segment revision
preserves real length, unit and uncertainty; a value revision preserves both pixel endpoints.
Both append immutable revisions through the existing v1 persistence contract. Inspector fields
are drafts until Apply; Cancel reloads the persisted revision. Optional uncertainty uses the same
physical unit as the calibration.

Before editing a calibration with descendants, `calibration_dependency_summary` reports distinct
linked profile ROIs and retained evidence, runs, candidates, review decisions, accepted profiles
and manual histories. Confirmation creates only the new calibration revision. It never changes
or removes those descendants and never starts digitisation implicitly.

## Freshness and pixel-only policy

`evaluate_raster_evidence_freshness` compares an immutable evidence snapshot with current source,
profile-region, calibration and axis revisions plus the result-contract version. The returned
typed reasons are a read-only projection; no stale flag is written into historical evidence or
derived geometry. Calibration and axis changes therefore make old results visibly stale while
accepted profiles keep their original provenance. The presentation offers explicit `Run again`,
`Keep for comparison` and `Open old calibration` follow-ups.

Pixel-only evidence is an explicit research mode, never an implicit fallback. Its profile and
frame unit remains `px`; review/edit/accept may preserve it as an uncalibrated observed result.
Core usage policy rejects that result for metric matching, reference-corpus use, reconstruction
and 3D placement until a separate calibrated derivative is created. Source coordinate readout,
candidate metadata and the acceptance action all retain the pixel-only warning.

Calibration validation and recovery remain local: invalid values, units or zero-length/outside
segments block persistence; missing scale ROI, unavailable/changed source, incompatible page
context and storage failure keep the previous revision authoritative. Valid draft fields remain
editable for retry, or Cancel restores the complete persisted state.

## Raster Digitizer handoff

Source Workspace persists `RasterProfileEvidence` and produces a `RasterRequest` containing
the transient rendered raster plus exact evidence, page, profile ROI revision/bounds, axis
revision/endpoints/side, coordinate transform, target unit and coordinate-frame identities.
Raster Digitizer therefore receives immutable evidence references rather than UI state or
image-derived contours. Numerical extraction remains outside Source Workspace and outside the
desktop adapter.

## Verification baseline

The Source Workspace unit tests cover text, graphical and mixed PDF pages, non-empty and
incremental page selection, atomic rollback, transient thumbnail/render bytes, multiple named
profile/scale ROIs, immutable ROI revision and retirement, left/right axes, changed and
relinked files with persisted path history, and the exact Raster Digitizer request.
Production adapter/component tests additionally cover real PNG decoding, multi-page QtPdf
inspection/rendering, corrupt-image failure, desktop ROI revision/retirement and preserved
evidence when the external raster becomes missing.
Calibration coverage additionally verifies separate segment/value revisions, independent
alternatives, optional uncertainty, dependency summaries, draft cancellation, duplicate identity,
and non-mutating calibration/axis stale projection. Profile-review component coverage verifies
the explicit pixel-only acceptance warning and preservation of pixel units.
