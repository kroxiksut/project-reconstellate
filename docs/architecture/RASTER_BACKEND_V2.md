# Raster Backend Contract v2

## Reason for v2

The v1 request contained only persisted entity identifiers. That was sufficient to describe
lineage but insufficient for an isolated computational backend: an implementation could not
read pixels, crop the exact ROI, identify the selected side of the axis, or map pixel output to
the profile coordinate frame without reaching into SQLite or the desktop adapter.

Contract v2 makes the execution snapshot self-contained while preserving exact evidence ids.
It is an in-memory backend contract, not a persisted source format or database entity, so the
change requires no SQLite migration.

## Request snapshot

`RasterRequest` v2 carries:

- exact evidence, page, profile ROI revision, axis revision and frame identities;
- transient decoded page bytes with media type and original pixel dimensions;
- exact half-open profile ROI bounds in page pixel coordinates;
- authoritative directed axis endpoints and explicit left/right technical-section side;
- the immutable raster-to-profile `CoordinateTransform2D` and target `LengthUnit`;
- canonical effective backend parameters.

The transient raster bytes are never written to project storage. The request validates page
bounds, axis containment, non-zero axis length, transform/frame agreement, explicit side and
parameter uniqueness/order before a backend is invoked.

## Result orchestration

`AutomaticRasterDigitisationService` freezes start/completion timestamps, invokes one injected
`RasterBackend`, validates evidence identity and backend id/version in run and candidate
provenance, verifies candidate frame/unit, and converts zero-or-many ordered proposals into one
immutable `RasterDigitisationRun` plus `RasterProfileCandidate` records. The repository writes
the run and complete candidate set atomically. A valid zero-candidate result is persisted as
`NO_CANDIDATES`; it is not reported as a backend failure.

Shared request parameters belong to run provenance. Candidate provenance may add only
candidate-specific parameters and receives the application-owned run identity as an additional
parent. A contract mismatch causes no persistence.

## Dependency boundary

The contract and orchestration do not depend on OpenCV, Qt, SQLite or a concrete decoder.
Source Workspace prepares the request from persisted evidence plus a transient rendered page.
A future OpenCV adapter receives only the self-contained v2 request and returns proposals; it
must not query project storage or import desktop code.
