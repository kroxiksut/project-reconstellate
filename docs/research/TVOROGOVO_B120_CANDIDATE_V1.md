# Tvorogovo B120 Research-Case Candidate v1

## Status

This is an **unconfirmed candidate manifest**, not a benchmark case. The three
filenames suggest a shared Tvorogovo B120 context, but that naming is not
independent evidence of identity, neighbourhood, joining, or authoritative pose.

## Frozen source assets

| Candidate asset id | Project-relative path | Bytes | SHA-256 |
|---|---|---:|---|
| `base` | `assets/3d_examples/2014-01-27-Tvorogovo-B120-dno-P.STL` | 4,906,034 | `bd793e03c95d16c8c289508b9b9c17c9ad2f23332a334febfeba9c215edf0128` |
| `neck` | `assets/3d_examples/2014-01-27-Tvorogovo-B120-Chast-gorla-P.PLY` | 2,122,198 | `0ebcd19322d3744b0db61477c84a8ed9ef16629a5b87ff0451cf56970068b684` |
| `shoulder` | `assets/3d_examples/2014-01-27-Tvorogovo-B120-Chast-plechika-P.PLY` | 955,235 | `be9686fcb4426b9f01d602948193180662c40acb50160392b1a7ff0a91f4bb1c` |

The product files remain untouched. The manifest service can reproduce these
fingerprints from files inside the project root.

## Promotion gate

Promotion to a `BenchmarkCase` is blocked until a reviewer records all of:

1. an independent evidence reference for the fragment identities and asserted
   relationship;
2. source and target coordinate frames, physical unit and centering convention;
3. manually confirmed or independently supplied rigid transforms;
4. independently confirmed joins/neighbours, including an explicit empty graph
   when no relationship is asserted;
5. a versioned `GroundTruthAssembly` that cites the evidence and these exact
   source fingerprints.

No transform, neighbour relation, vessel completion, or ground truth has been
inferred in this increment.
