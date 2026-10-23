# CDR Adapter Review

## Decision

CorelDRAW CDR is an optional source capability, not a mandatory runtime dependency. Reconstellate
uses an owner-installed LibreOffice `soffice` executable as a CDR-to-PDF conversion boundary and
then delegates document inspection and page rendering to the existing QtPdf adapter.

LibreOffice documents its CorelDRAW import filter as being based on libcdr and released with
LibreOffice 3.6. The LibreOffice format documentation also lists CorelDRAW (`*.cdr`) among imported
formats. These sources justify an integration trial, but they do not imply that every historical CDR
variant is supported.

Sources:

- <https://wiki.documentfoundation.org/images/5/58/LibreOffice-FOSDEM-2013-Give-me-drawing-back.pdf>
- <https://wiki.documentfoundation.org/images/a/a0/GS7216-OpenSourceEstandaresOpenDoc.pdf>

## Boundary and safety

- Reconstellate does not bundle, install or download LibreOffice.
- The adapter is registered only when `soffice` or `libreoffice` is discoverable.
- Conversion uses an argument vector without a shell, headless mode, a bounded timeout and an
  isolated temporary output directory.
- The original CDR remains the authoritative external source. The temporary PDF, thumbnails and
  rendered pages are derived transient data and are not persisted as replacement source files.
- Failures remain capability or render errors; they do not create a partial `ExternalSource`.

## Remaining acceptance work

Windows acceptance requires owner-provided single-page and multi-page CDR fixtures, including a
malformed file. Tests must cover successful conversion, timeout, converter failure, temporary-file
cleanup and page-render failure before CDR is advertised as an active capability.
