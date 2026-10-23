# Hypothesis Orchestration, Interchange and Storage v1

## Hypothesis engine

The engine coordinates existing application stages; it does not implement orientation, section extraction, approximation, matching or placement algorithms. `HypothesisStage` fixes the baseline progression from fragment features through `FragmentPlacement` candidates. Providers return typed payload references and explainable score components while retaining their own method identity and version.

Every `HypothesisNode` has stable identity, explicit parents, branch key, parameters, component scores, aggregate score and uncertainty, confidence, status, pruning reasons and provenance. Nodes are only active or pruned; ranking never accepts a research hypothesis.

Several `ArchaeologicalContextHypothesis` revisions remain parallel graph inputs. The engine does not select a default truth or rewrite culture, chronology or place assertions. Archaeology-specific base/rim/wall/unknown seeds live in the archaeology domain pack and enter the generic engine through `HypothesisSeed`.

Ranking uses named weighted components. A candidate outside the configured active limit is retained when its score interval overlaps the cutoff interval. Only candidates clearly below that uncertainty band receive the `below_uncertainty_band` pruning reason.

`HypothesisResourceBudget` limits generated candidates, active candidates per stage, elapsed time and estimated memory. Cancellation is checked between stages. A terminal run stores a deterministic parameter-and-budget hash plus a checkpoint. Resume requires the same snapshot, contexts and seeds and records the predecessor run. Provider failures and budget exhaustion are distinct terminal states with deterministic diagnostics.

## Vector import boundary

`VectorImportBackend` exposes a format-specific capability and produces a read-only preview. Request, preview and explicit primitive selection are separate values. SVG and DXF share the framework but require their own production parsers. The dependency-free deterministic backend is a fixture/reference adapter over canonical JSON primitives. CDR remains an explicit research-only capability and is not silently routed through SVG or raster import.

## LIDO 1.1 external-record adapter

The v1 mapping is deliberately narrow and read-only. It maps title, object type, culture, earliest/latest date and repository from LIDO XML into attributed preview fields. Operations remain separate:

1. `verify` reports source availability and mapping identity;
2. `preview` retrieves and maps a read-only record without creating a local link;
3. `link` creates `ExternalRecordLink` and one immutable snapshot;
4. `import_selected_fields` creates a sourced assertion only for explicitly selected supported keys;
5. `recheck` creates a new snapshot and, when values differ, a reviewable change proposal.

Unsupported fields are rejected. A changed remote value never mutates a prior assertion. Generic two-way synchronisation, deletion propagation and arbitrary catalogue import remain out of scope.

## Storage migration 8

Migration 8 adds `derived_workflow_entities` for canonical reconstruction and illustration metadata. `SQLiteDerivedWorkflowRepository` atomically writes a reconstruction input snapshot, generated-geometry reference and hypothesis, and independently stores technical-illustration scenes. Generated mesh vertices and triangles remain outside SQLite; only their derived storage key, SHA-256, bounds and counts are persisted.

The v7 `three_d_entities` data remain unchanged. Compatibility, aggregate rollback, canonical reopen and no-mesh-bytes tests protect the migration boundary. Assembly and section-result persistence remain separate future increments.
