# T007-B — Real-capacity C-8 cache lifecycle reproduction

Status: COMPLETE (2026-12-15)

## Goal
Establish whether real Full/SWA pool capacities and normal request lifecycle
eviction can reproduce loss of otherwise reusable prefixes in the fixed-history
40-client × 20-round C-8 workload. Use CPU only, the production Rust TreeCore,
production matching/allocation/checkpoint/decode-retirement/release paths, and
the actual M06 L1 prompt send sequence. Do not change production runtime policy
or rerun M06.

## Scope and constraints
- Baseline is commit `8615b742d19760796fa2e989a3d9facbcbf9ac55`.
- Use page size 1, SWA slot window and retention 1,023, Full=1,123,829 and
  SWA=40,960 tokens, 40 usable request rows, context limit 32,768, and chunked
  prefill size 2,048. CPU tensors use minimal physical head dimensions while
  logical allocator capacities remain exact.
- First prove the one-client two-round oracle for P=1,024, Y=256, Q=1,024,
  divergent Y′, using production commit boundaries. Then run the 40×20 serial
  send sequence under four independently initialized capacity conditions:
  both pools sufficient; only SWA constrained; only Full constrained; both
  production-sized.
- Reuse the M06 benchmark fixture generator and verify every client/round
  prompt hash. Historical response token IDs are unavailable: preserve M06's
  fixed-history prompt RNG separately from a deterministic simulated cache
  generation stream, and state this distinction in results.
- No active match probes, hand-selected eviction amounts, GPU work, production
  code/policy/scheduler/capacity changes, M06 rerun, or unrelated investigations.
- Capture Full and SWA evictions independently, the first Oracle-versus-cache
  failure and exact prior node Full/SWA values, locks, LRU positions, and pool
  state. Report no reproduction when serial access does not reproduce a failure.
- Commit/push WIP promptly; final delivery includes fixed commit, independent
  annotated tag, full `8615b742` task diff, four-cell results, and evidence limits.
  Review material belongs under `/data/tmp/T007/`.

## Completion
All exact oracle/configuration/fixture gates pass; four CPU cells complete with
per-request records and node/pool/eviction evidence; conclusions distinguish
capacity-driven reproduction from the limits of serial CPU ordering; review
bundle, full diff, fixed commit and annotated tag are available under the stated
paths.
