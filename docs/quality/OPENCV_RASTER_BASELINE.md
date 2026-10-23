# OpenCV raster digitisation baseline

## Scope

This gate evaluates the deterministic OpenCV candidate generator before any
Potrace experiment. It measures proposal quality, not automatic acceptance:
every result remains a reviewable candidate.

The executable evidence is
`tests/unit/test_opencv_raster_preprocessing.py`. Its generated fixtures cover:

- a clean drawing and a noisy low-contrast publication-like sheet;
- an artistic half, directed centreline and technical half;
- vertical and tilted axes with technical geometry on either side;
- open rims, an observed closed material-section loop and an invalid
  axis-to-rim cap;
- two equally plausible profiles, frames, text-like hatching and two scale-line
  distractors;
- calibrated physical output and pixel-only output.

## Current gate

- Repeated preprocessing produces identical masks, component order and bounding
  boxes.
- The tilted technical stroke has at most 3 px bidirectional deviation between
  the extracted stroke envelope and its known source centreline. This tolerance
  includes the four-pixel source stroke width and contour approximation.
- Opposite-side artwork and the axis exclusion band contribute no candidate
  points. Source coordinates are transformed but never mirrored.
- Isolated salt noise is removed by the configured morphology and minimum-area
  gate.
- Equal plausible components remain two ordered candidates; the backend does
  not silently select one. A frozen component rank can explicitly select one
  contour on a rerun.
- A contour is classified as a complete material section only when an observed
  hole, two separated material branches and the `outer → base → inner → rim`
  order are all present. Open rims and axis caps remain open.

## Limits and Potrace decision

The current vector is the external ink contour, so a thick source stroke yields
its envelope rather than a mathematical centreline. Area-first component
ranking can prefer a page frame, and touching labels or hatching can merge with
profile ink. Explicit component selection and mandatory review make these
limitations visible but do not remove them.

The OpenCV baseline is sufficient for production candidate proposals on the
synthetic gate. It is not evidence for unattended extraction, and there is not
yet a licensed real-scan benchmark corpus with ground-truth vectors. Potrace is
therefore deferred: it should be compared only after a separate licence review
and on the same real corpus, using geometric error, topology classification and
review effort rather than visual impression.
