# AUTOMATA Deliverable Review — 2026-08-30

## Scope and source status

This review examines the public AUTOMATA deliverables relevant to Reconstellate storage and metadata v1:

- [D2.3 System specification](https://automata-eccch.eu/app/uploads/2025/08/D2.3-System-specification.docx.pdf), public, dated 2025-03-31;
- [D5.1 Ontology and Metadata scheme for enriched digitisation](https://automata-eccch.eu/app/uploads/2025/08/D5.1-Ontology-and-Metadata-scheme-for-enriched-digitisation.pdf), public, version 0.3;
- [D5.2 3D Database](https://automata-eccch.eu/app/uploads/2026/01/D5.2-3D-Database.docx.pdf), public, dated 2025-12-31.

The [AUTOMATA reports page](https://automata-eccch.eu/results/reports/) lists D5.3, *Reference enriched 3D data*, but its link was not publicly retrievable on 2026-08-30. D5.2 describes RIS3D integration as the forthcoming D5.3 stage. No D5.3-specific model is adopted until its publication can be reviewed.

## Findings that reinforce the current design

1. **Source assets remain authoritative.** D5.1 requires raw photogrammetry/scan outputs to remain unmodified, including embedded metadata where present. D5.2 separates raw, calibrated and derived products. This reinforces Reconstellate's external-source references, hashes and non-destructive derivative model.
2. **Acquisition and processing need distinct evidence.** D5.1 records acquisition method, device configuration, calibration, system parameters, timestamps and generated raw files separately from on-the-fly computation. Reconstellate provenance already covers method, backend, version and parameters, but storage v1 needs a structured acquisition layer rather than a free-form provenance note.
3. **Spatial frames must survive repositioning.** D2.3 records robot position, orientation and trigger time per acquisition so data can be aligned to the 3D model. This validates explicit coordinate frames and `Transform3D`; later sensor/measurement annotations need an explicit spatial anchor to a source mesh or reconstruction frame.
4. **The metadata backbone can be hybrid.** D5.2 combines file-based assets with a relational metadata core and flexible technology-specific parameters. Reconstellate keeps local SQLite rather than AUTOMATA's PostgreSQL/JSONB stack, but follows the same separation: stable typed core entities plus versioned parameter payloads at backend boundaries.
5. **Persistent identity and traceability are first-class.** D5.2 assigns persistent internal identifiers, keeps metadata next to acquisition sets and links raw/processed assets. Reconstellate must keep stable ids across `ExternalSource`, derived entities, process runs and future portable packages.
6. **FAIR is a metadata outcome, not a cloud requirement.** D5.1 targets findable, accessible, interoperable and reusable data; D5.2 plans long-term deposit after validation. Reconstellate remains local-first, but should make optional portable export and future corpus exchange preserve identifiers, licence/source metadata and provenance.

## Storage v1 additions to evaluate before implementation

- `AcquisitionRun`: source object, operator if known, device/hardware profile, calibration references, settings, start/end times and ordered acquisition events.
- `ProcessRun`: explicit parent assets, algorithm/backend/version, parameters, output assets, status and warnings. This refines generic provenance for persisted workflows.
- `SpatialAnchor`: a region, point, plane or local coordinate reference attached to a mesh/assembly/reconstruction frame; required later for analytical measurements and overlays.
- `AssetRole`: explicit distinction between `raw`, `calibrated`, `derived`, `preview` and `export` assets while retaining `ExternalSource` as the file-reference mechanism.
- `MetadataExtension`: namespaced, versioned, technique/domain-specific payloads that do not alter universal geometry entities.

These are review candidates, not accepted v1 schema. They require a data-model decision, migration plan and compatibility tests before implementation.

## Boundaries retained deliberately

- Do not import AUTOMATA's robotics, PostgreSQL or RIS3D design into the local desktop core.
- Do not copy their ontology into universal geometry types; compare it later with the archaeology domain pack.
- Do not make cloud storage mandatory for user mesh files.
- Do not infer D5.3 requirements until the public deliverable can be inspected.

