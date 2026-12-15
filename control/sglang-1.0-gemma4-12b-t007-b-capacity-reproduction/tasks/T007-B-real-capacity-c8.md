# T007-B — Real-capacity C-8 cache lifecycle reproduction

Status: ACTIVE  
Work area: experiments

## Objective
Run the authorized CPU-only single-client exact-prefix oracle and four-cell
40-client × 20-round lifecycle reproduction using actual Full/SWA logical pool
capacities and production Rust TreeCore behavior.

## Inputs
- User's T007-B instructions in this thread.
- Baseline `8615b742d19760796fa2e989a3d9facbcbf9ac55`.
- M06 C-8 L1 send hashes at
  `control/sglang-1.0-gemma4-12b-l3-final-acceptance/runs/m06-acceptance-20261212T024900Z/cells/c8-l1/hashes.jsonl`.
- Driver and fixture configuration at
  `control/sglang-1.0-gemma4-12b-l3-final-acceptance/runs/T007-B-cpu-capacity-reproduction/`.

## Completion
- [x] Parameterize the existing `_swa_cache` constructor for page, window,
  logical Full/SWA capacities, request count, context, and minimal CPU head size.
- [x] Reconstruct the M06 fixed-history client prompts and prove the exact
  single-client A/B oracle at the production non-speculative commit boundary.
- [ ] Complete all four 800-request serial conditions with exact prompt-hash
  validation, Full/SWA separate eviction totals, request-level prefix accounting,
  first-failure node state and before/after pool/LRU/lock snapshots.
- [ ] Prove enlarged-capacity A has no Full or SWA capacity eviction; otherwise
  explain the measured allocator behavior.
- [ ] Deliver review report, full diff from `8615b742`, fixed commit and
  independent annotated tag. Retain actual generation-history and serial-order
  evidence limitations.

## Result
WIP commit `57db46ac57` is pushed. Exact oracle and fixture hash tests passed in
prior iterations; the latest separated-stream fixture hash test passed 1/1.
The M06 fixed-history prompt RNG reproduces all 800 hashes; cached server
generation uses a distinct deterministic simulation because historical
response IDs are unavailable. The initial 2,000,000/1,000,000 nominally
sufficient A cell evicted 12,750 Full and 24,010 SWA tokens. That diagnostic
artifact is preserved, and the run was stopped before interpreting B/C/D. A
corrected four-cell matrix is prepared at
`/data/tmp/T007/T007-B-capacity-matrix-20261215T1945Z/` with 12,000,000-token
Full and SWA control pools and explicit per-pool no-eviction gates.

## Remaining
Matrix completion, combined final correctness run, report/diff/tag, and final
worktree/resource audit.
