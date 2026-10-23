# Profile Editor Application Workflow V1

## Scope

Profile Editor owns the explicit human decision that turns one immutable raster profile candidate
into an accepted observed profile or appends a rejection. It does not change candidate geometry,
run output, raster evidence or source data. Qt widgets remain presentation adapters over this
workflow.

## Application boundary

`ProfileReviewService` accepts a `RasterProfileCandidate` and the narrow
`ProfileReviewRepository` port. The port exposes only atomic result persistence, decision listing
and accepted-profile lookup. This keeps the service independent of SQLite and prevents it from
depending on unrelated source, ROI, calibration or digitisation repository operations.

An acceptance always creates a new `ObservedProfileV2` and a new owned `Profile2D` identity. A
clean acceptance copies the immutable candidate geometry into that new identity. An edited
acceptance consumes `EditedProfileResult`, verifies that its `ManualEditHistory` references the
candidate and replays to the exact committed geometry, then persists decision, observed profile
and history atomically.

A rejection appends a decision without deleting candidate geometry. A later opposite decision
supersedes the current decision in the same linear chain. Repeating the current outcome is
idempotent and returns the persisted decision rather than adding redundant history.

## Provenance and failure policy

- Decision provenance includes the candidate and, for a reversal, the preceding decision.
- Accepted-profile provenance includes the candidate and decision and links manual history only
  for an edited acceptance.
- Raster evidence identity, coordinate frame and unit are preserved from the candidate.
- Invalid or non-replayable edit history is rejected before persistence.
- Repository failure cannot leave a partial acceptance because `save_review_result` is the atomic
  storage boundary.

## Desktop adapter

`ProfileReviewWorkspace` shows raster evidence, ROI, saved axis, immutable candidate, editable copy
and accepted geometry as distinct layers. It uses the persisted image-to-profile affine transform
in both directions, so drawing and hit coordinates remain presentation data while edit commands
stay in the authoritative profile frame.

The review stage supports explicit clean acceptance, rejection, reversible later decisions,
optional notes, stale-action guards and restoration of the current decision. A storage failure
leaves the candidate or committed edited result available for retry. No view lifecycle event
implies acceptance.

The edit-copy stage provides control-point drag and numeric replacement, unit-aware keyboard
nudge, insert/remove, pan/zoom, preview cancellation, session undo/redo, commit and discard. The
automatic candidate remains visible and immutable. A committed edit is still not accepted until
the user invokes the separate acceptance command. Smoothing stays visibly unavailable until an
approved application-service contract exists.
