# T007-F — Validate SWA MatchEnd MRU refresh and multi-round prefix reuse

Status: ACTIVE

## Objective

Under frozen T007-D/E CPU fixtures and the real Rust TreeCore, test whether SWA MatchEnd MRU refresh preserves obsolete old windows at the expense of other clients' reusable windows during capacity eviction.

## Baseline and authority

- Frozen source baseline: `ee103a441402d66ba1de1e8d94212efb4c22e0b2`; keep all existing T007-C/D/E commits and tags unchanged.
- CPU-only experimental implementation is authorized. Keep the candidate behind a default-off experiment switch, use the same build for OFF/ON, and limit behavior to the stated Full+SWA L1 path.
- Do not change production defaults, capacity, scheduling, model configuration, or eviction framework. No GPU, service, L2/L3, full M06 rerun, or production GO.
- Preserve unrelated work already present in the shared worktree.

## Required work

1. Reconcile T007-E per-request interval=128 results against original E/F Oracle, Full, and joint hits; correct the send41 window-outside leaf count with as-of-send snapshots and node/lock state. Include reproducible offline analysis source.
2. Implement the single specified candidate rule at Rust TreeCore MatchEnd: when `H > 0`, `H == full_kv_hit_length`, and `Q-H >= W+P`, skip only SWA MRU refresh while preserving all other match, insertion, lock, checkpoint, retirement, and eviction semantics.
3. Validate OFF/ON on E/F through send42. Capture binary identity, Q/H/W/P and LRU transitions at send40, actual send41 victims and capacity ledgers, and send42 joint reuse against independent Oracle.
4. If the minimal counterexample works, run both 800-request production-interval=128 histories. Use comparable OFF results or add only the necessary same-version OFF runs. Report per-round hit/miss, capacity reclamation, and Full-shortfall boundary separately.
5. Add focused Rust/CPU correctness coverage for boundaries, shared prefixes, locked windows, and OFF compatibility; every hit must represent the right token path and valid SWA window, with allocator/tree/request ownership conserved.

## Completion

The E/F evidence correction is recorded; focused tests pass; minimal OFF/ON mechanism results are definitive; required full histories finish or the candidate is falsified with a preserved counterexample; two concise review files are written under `/cache/tmp/sglang-1.0/`; final commit is frozen with an independent annotated tag and verified remote synchronization. Report production-readiness limitations explicitly.
