# Benchmark Extensions v1

## Scope

This increment adds three independent, solver-neutral boundaries:

- a sampled 3D surface-overlap metric;
- external-backend comparison readiness;
- a research-case candidate manifest that cannot imply ground truth.

The contracts remain in the core package. File hashing and metric evaluation are
application services. Neither layer imports Qt, storage, native registration
libraries, or a research solver.

## Sampled surface overlap

`sampled_surface_overlap_f1` version `1.0` is a project-owned metric. It is not
named Q_pos and must not be reported as Q_pos-compatible. For each fragment:

1. precision is the fraction of predicted samples whose nearest reference sample
   is within the declared physical distance threshold;
2. recall is the fraction of reference samples whose nearest predicted sample is
   within the same threshold;
3. F1 is the harmonic mean of those directed coverages;
4. aggregate precision and recall are weighted either uniformly per fragment or
   by reference sample count, and aggregate F1 is computed from the aggregates.

The metric input records its identity, version, threshold, threshold unit,
weighting policy and exact fragment scope. Sampling itself is deliberately not
hidden: callers must freeze the supplied samples as benchmark inputs. The
dependency-free v1 implementation is quadratic and intended as an auditable
baseline, not as a spatial-index production backend.

The RePAIR 2D-baselines README describes Q_pos as shared 2D image area after
alignment, weighted by fragment size. The repository has no explicit licence at
the reviewed state. No upstream code or equation implementation was copied.

## Comparative backend readiness

`ComparativeBenchmarkPlan` freezes case ids, backend ids, metric ids and an
environment policy. Every backend needs a timestamped capability snapshot with
backend version, environment identity, status and human-readable evidence. A
plan is ready only when all cases exist and every backend is marked available.

This makes a missing native binding, dataset, isolated environment, or captured
diagnostic a result of readiness assessment instead of an implicit skip. It does
not claim that AAFR, ICP, or TEASER++ has been run merely because an adapter or
external checkout exists.

## Research-case candidates

`ResearchCaseCandidateManifest` records immutable asset fingerprints and a
carefully worded subject claim. `UNCONFIRMED` candidates cannot carry evidence
references or a ground-truth assembly. A confirmed candidate requires both.

Benchmark eligibility additionally checks:

- independent evidence is recorded;
- a versioned `GroundTruthAssembly` exists;
- the ground-truth status is confirmed.

Filenames, directory co-location, expected vessel membership and visual
plausibility are not ground truth.
