# Archaeology Metadata and Collection Interoperability

Status: design research, proposed narrow baseline

Reviewed: 2026-09-14

## Question

Reconstellate needs enough archaeological context to identify, group, find and
exchange profile records without becoming another excavation database or museum
collection-management system. This note identifies the standards that should
shape that boundary and proposes the smallest useful internal model.

## Standards reviewed

### CIDOC CRM and CRMarchaeo

[CIDOC CRM 7.1.3](https://cidoc-crm.org/sites/default/files/Documents/cidoc_crm_version_7.1.3.html)
is the semantic reference model for integrating heterogeneous cultural-heritage
information. It is also the community basis for ISO 21127:2023. CIDOC CRM is not
an application database schema and explicitly leaves community terminology,
data-entry sequence and application validation to implementations.

[CRMarchaeo 2.1](https://cidoc-crm.org/crmarchaeo/ModelVersion/version-2.1)
extends CIDOC CRM for excavation processes and stratigraphic archaeological
context. It is relevant when mapping an external excavation record, but its
excavation model is outside Reconstellate's geometry workflow.

Decision: use CIDOC CRM/CRMarchaeo as semantic mapping targets at adapter
boundaries. Do not reproduce their class graph in SQLite or expose it directly
as the desktop editing model.

### Spectrum

[Spectrum 5.1](https://collectionstrust.org.uk/spectrum/procedures/) defines 21
collections-management procedures, including object entry, acquisition and
accessioning, location and movement control, inventory, cataloguing, loans,
condition, rights and audit.

Decision: Spectrum demonstrates which responsibilities belong to a museum
collection-management system. Reconstellate must link to those records rather
than implement accession, custody, movement, loans, valuation, conservation or
deaccession procedures.

### LIDO and Linked Art

[LIDO 1.1](https://lido-schema.org/schema/latest/lido.html) is an XML delivery
schema for sharing descriptive and administrative metadata about objects of
material culture. It supports object classification and identification,
repository information, events, relations, measurements, materials/techniques,
record metadata, identifiers and Linked Open Data references. It is designed
for delivery to services and aggregators, not as a complete operational museum
database.

[Linked Art 1.0](https://linked.art/model/) is a streamlined CIDOC-CRM
application profile with JSON-LD 1.1 serialization and documented APIs. It is a
useful future web/API adapter when JSON is preferable to LIDO XML.

Decision: plan versioned import/export mappings, not a native LIDO or Linked Art
storage schema. Begin with link and preview; defer bulk synchronisation.

### ARIADNE AO-Cat and ADS guidance

[ARIADNE AO-Cat](https://ariadne-infrastructure.eu/resources/other-reports/)
describes archaeological resources in a catalogue and supports discovery across
providers. [Archaeology Data Service project metadata guidance](https://guides.archaeologydataservice.ac.uk/guidesintro/projectmetadata/)
distinguishes project-, resource- and file-level metadata, recommends stable
identifiers and controlled vocabularies, and records technical lineage and
fixity for digital files.

Decision: use Dublin Core/AO-Cat-aligned metadata only for future project or
dataset publication. Do not turn every profile into a complete archaeological
archive deposit record. Existing external-source hashes, renderer identity and
derivation provenance already cover the essential file-level lineage.

### Controlled vocabularies

[SKOS](https://www.w3.org/TR/skos-reference/) provides stable concept URIs,
preferred and alternative multilingual labels, concept schemes and mappings
between vocabularies. The [Getty Art & Architecture Thesaurus](https://www.getty.edu/publications/vocabularies-editorial-guidelines/aat-guidelines/1_about_aat/1.1/)
contains generic concepts for object types, materials, techniques, styles,
periods and cultures, including archaeological material culture.

Decision: store a visible label together with optional scheme and concept URIs.
Do not hard-code one international vocabulary, and do not reduce controlled
terms to unqualified strings. Archaeology domain packs may recommend Getty AAT
or regional vocabularies and provide mappings.

## Narrow product boundary

Reconstellate is authoritative for:

- profile geometry and coordinate frames;
- raster/3D evidence and source-file identity;
- calibration, axis, digitisation and manual-edit provenance;
- research review state and reconstruction hypotheses;
- local working groupings of profiles.

An external archaeological or museum system remains authoritative for:

- accession and legal ownership;
- excavation recording and full stratigraphy;
- repository location and object movement;
- loans, condition, conservation, valuation and rights workflows;
- the complete institutional catalogue record.

Reconstellate may cache a small display snapshot for offline identification, but
must label its source and observation time and must not present the snapshot as
a synchronised institutional record.

## Proposed minimum internal model

The following is a design proposal, not yet a versioned persistence contract.

### `ProfileCollection`

A local research grouping, not a museum collection or archaeological
assemblage:

- stable id;
- display name;
- optional short description;
- created/modified timestamps;
- many-to-many membership by stable accepted-profile id.

A profile may belong to zero, one or several working collections. Collection
membership does not own or duplicate geometry.

The Russian UI term should be **Подборка профилей**, not the ambiguous
**Коллекция**, whenever this distinction matters.

### `SubjectRef`

An optional thin identity shell shared by profiles that refer to the same
physical object, object group or published reference:

- stable local id;
- preferred display label;
- optional subject kind supplied by a domain pack;
- zero or more `ExternalRecordLink` values;
- optional short local note.

It is not a locally editable museum catalogue card. Full descriptive data remain
in the linked source system.

### `ExternalRecordLink`

A typed link to an external system:

- owner id and link role, such as `describes-object`, `find-context`,
  `repository-record` or `publication-record`;
- external system identifier and human-readable name;
- external record identifier;
- optional persistent URI;
- optional record type;
- optional display label snapshot;
- link creation method and timestamp;
- optional last-observed version/fingerprint and timestamp;
- mapping profile id/version when data were imported.

The external identifier is not replaced by the local profile id. Equality is
never inferred from matching labels or inventory numbers across unnamed
systems.

### `ConceptRef`

Controlled values used by sourced domain assertions, initially limited to
object type, material, cultural attribution and named periods:

- role;
- preferred display label and language;
- optional concept URI;
- optional vocabulary scheme URI and version;
- provenance: manual, imported, or domain-pack suggestion;
- optional mapping relation when translated between schemes.

Free text remains allowed when no suitable authority exists, but is visibly
distinguished from a linked controlled concept.

### `ArchaeologicalContextHypothesis`

Culture, chronology and geography are reconstruction/search evidence, but they
are often uncertain scholarly attributions rather than object facts. Store them
as one or more parallel hypotheses:

- target subject/profile/reconstruction input;
- cultural `ConceptRef` with optional vocabulary mapping;
- explicit chronological start/end plus optional named-period `ConceptRef`;
- a `PlaceRef` containing label, optional authority URI, optional coordinates,
  CRS, coordinate source and spatial uncertainty;
- record character: imported assertion or researcher hypothesis;
- source/evidence, author or method and timestamp;
- status, confidence and uncertainty;
- relation to alternative, supporting or rejected hypotheses.

A match result may support or contradict an attribution, but it never rewrites
it. Displayed values must distinguish sourced external statements, manually
entered hypotheses and missing context.

### `ReferenceSearchContext`

Reference search freezes its culture concepts, time interval, spatial
anchor/radius, soft-or-strict constraint mode and any ranking weights. Geometry
similarity, cultural compatibility, chronological overlap and geographic
distance are retained and displayed as separate components. Soft constraints
are the default so that an uncertain attribution does not hide a strong
geometric analogue. Strict filtering is an explicit research decision.

## What is deliberately not in the baseline

- a general excavation/site/context table graph;
- a Harris matrix or stratigraphic-unit editor;
- accession, acquisition, custody or movement history;
- museum storage-location management;
- conservation, loans, valuation or rights-management procedures;
- automatic two-way synchronisation with arbitrary databases;
- a full local copy of CIDOC CRM, CRMarchaeo, LIDO or Spectrum;
- mandatory Getty AAT classification for accepting a profile.

## Interoperability progression

1. **Link:** manually attach a system name plus external id/URI and retain the
   profile/evidence locally.
2. **Preview:** a connector may read a record and show a small attributed,
   timestamped snapshot before the user confirms the link.
3. **Import selected fields:** explicitly map only approved identity and concept
   fields with source and mapping-profile provenance.
4. **Export:** add versioned LIDO XML or Linked Art JSON-LD profiles when a real
   receiving system and validation fixtures are known.
5. **Synchronisation:** consider only for a named API with ownership, conflict,
   authentication, deletion and audit semantics. It is not a generic baseline
   feature.

Every adapter must be isolated behind import/export application contracts. A
failed or unavailable external connection must not make accepted profile
geometry unusable.

Link persistence and field import are separate operations. A verified
`ExternalRecordLink` may exist without a cached record. Previewed values are
read-only until the user selects individual supported fields. Each imported
value becomes an attributed assertion with external system, record id/URI,
retrieval time and mapping-profile version; it does not mutate an existing
researcher hypothesis. A later recheck creates a new reviewable snapshot and
change proposal. It must not silently overwrite, delete or synchronise local
assertions. Out-of-scope fields such as repository administration, inventory,
custody and full descriptive text remain authoritative in the external system.

## UI sequence implied by this model

The next visual-design sequence should be:

1. accepted-profile success state with `Open in library`, `Return to source` and
   `Review next`;
2. profile library overview with search, filters and **Подборки профилей**;
3. working-collection view and a small create/rename dialog containing only name
   and description;
4. accepted-profile details with geometry, evidence/provenance, working
   collection membership, optional `SubjectRef` and external links;
5. archaeological-context hypothesis form with culture, time, place,
   confidence and source, allowing alternatives;
6. reconstruction reference search with separate geometry, culture, chronology
   and distance components and soft constraints by default;
7. `Link external record` dialog: system, record id or URI, attributed preview,
   link role and explicit confirmation;
8. controlled-term picker only when object type/material/period filtering is
   designed;
9. controlled conflict review and mapping profiles, for one named external
   format or API at a time; rechecks propose changes rather than overwriting
   local assertions.

The library and working-collection screens can be designed before any external
connector. The external-record screen should use a deterministic mock adapter
until an actual target database and access contract are selected.
