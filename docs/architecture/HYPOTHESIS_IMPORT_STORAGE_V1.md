# Hypothesis Orchestration, Interchange and Storage v1

## Hypothesis engine

The engine coordinates existing application stages; it does not implement orientation, section extraction, approximation, matching or placement algorithms. `HypothesisStage` fixes the baseline progression from fragment features through `FragmentPlacement` candidates. Providers return typed payload references and explainable score components while retaining their own method identity and version.

Every `HypothesisNode` has stable identity, explicit parents, branch key, parameters, component scores, aggregate score and uncertainty, confidence, status, pruning reasons and provenance. Nodes are only active or pruned; ranking never accepts a research hypothesis.

Several `ArchaeologicalContextHypothesis` revisions remain parallel graph inputs. The engine does not select a default truth or rewrite culture, chronology or place assertions. Archaeology-specific base/rim/wall/unknown seeds live in the archaeology domain pack and enter the generic engine through `HypothesisSeed`.

Ranking uses named weighted components. A candidate outside the configured active limit is retained when its score interval overlaps the cutoff interval. Only candidates clearly below that uncertainty band receive the `below_uncertainty_band` pruning reason.

`HypothesisResourceBudget` limits generated candidates, active candidates per stage, elapsed time and estimated memory. Cancellation is checked between stages. A run stores a deterministic parameter-and-budget hash plus a checkpoint that counts exactly the nodes of its graph. Resume requires the same snapshot, contexts and seeds and records the predecessor run. Provider failures and budget exhaustion are distinct terminal states with deterministic diagnostics.

A run is `in_progress` while stages remain. `HypothesisEngineService.run` takes an optional `checkpoint_sink` and offers it an in-progress snapshot of the same run identity when the run is registered and after each completed stage, before the next stage starts; a stage that exhausts the memory budget ends the run and offers nothing. A snapshot carries no ranks: ranking happens once, at the end of the run. A sink that fails stops the run with `failed` and a `checkpoint_failure` diagnostic naming the stage, because a stage that could not be recorded must not be silently continued. A sink is never called for a run that has already reached a terminal state.

`HypothesisSearchRun.interrupt` turns an in-progress snapshot into the terminal `interrupted` state: the given time becomes the completion time and the diagnostic `interrupted_before:<stage>` names the stage that was lost. Only an in-progress run can be interrupted.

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

## Storage migration 10

Migration 10 adds `hypothesis_run_entities` and `hypothesis_run_nodes`; rows of migrations 1–9 are unchanged. `SQLiteHypothesisRunRepository` implements the `HypothesisRunRepository` port owned by application services.

A run revision is a small header without nodes: status, checkpoint, diagnostics, start and optional completion time, the run's graph identity, context hypotheses, seed ids, ranks, parameter-and-budget snapshot and provenance. Each node is one canonical JSON payload keyed by run and node id and ordered by its position in the graph, so a run can be listed without decoding candidate graphs and a node holds only a payload reference, never mesh or profile bytes.

Every save appends one revision and inserts the nodes it adds in the same transaction. A revision must leave the stored nodes untouched as a prefix in their stored order and must preserve the run's start time, graph identity, predecessor run and parameter snapshot; a terminal run cannot be revised. An interrupted write therefore leaves the previous revision and its nodes whole, and a checkpoint always extends what was saved before it. The final state of a run may add the nodes of a stage whose checkpoint could not be written.

Reading a run compares the node rows with the checkpoint's candidate count and raises instead of returning a truncated run, so a run that lost nodes is never resumed. Payloads from another serialization or entity schema version are rejected with an explicit error. Compatibility, reopen-after-close, interrupted-write, revision-rule and lost-node tests protect the boundary.

`AttemptRecoveryService` owns the reopen pass. It closes what an earlier application session left unfinished for every attempt kind: profile fit, profile retrieval and combined fit attempts through their services, hypothesis runs through their checkpoint, all stamped with one reopen time and reported in a `RecoveryReport`. A record that resists is reported as a `RecoveryFailure` and the pass continues. The pass is idempotent: a closed attempt is never revised again.
