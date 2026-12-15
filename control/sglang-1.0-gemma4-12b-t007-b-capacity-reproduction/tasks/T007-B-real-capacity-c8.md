# T007-B — Real-capacity C-8 cache lifecycle reproduction

Status: DONE (2026-12-15)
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
  `control/sglang-1.0-gemma4-12b-t007-b-capacity-reproduction/runs/T007-B-cpu-capacity-reproduction/`.

## Completion
- [x] Parameterize the existing `_swa_cache` constructor for page, window,
  logical Full/SWA capacities, request count, context, and minimal CPU head size.
- [x] Reconstruct the M06 fixed-history client prompts and prove the exact
  single-client A/B oracle at the production non-speculative commit boundary.
- [x] Complete all four 800-request serial conditions with exact prompt-hash
  validation, Full/SWA separate eviction totals, request-level prefix accounting,
  first-failure node state and before/after pool/LRU/lock snapshots.
- [x] Prove enlarged-capacity A has no Full or SWA capacity eviction; otherwise
  explain the measured allocator behavior.
- [x] Deliver review report, full diff from `8615b742`, fixed commit and
  independent annotated tag. Retain actual generation-history and serial-order
  evidence limitations.

## Result
All four serial cells and the exact oracle/config/fixture tests passed. The final
four-cell result, complete B/D Inspector path trace, baseline diff and evidence
limits are in `/data/tmp/T007/final/`. Fixed-history prompts reproduce the M06
hashes; deterministic cache output differs in all 800 client rounds and is not
real Gemma4 output. This serial mechanism reproduction does not model server
concurrent scheduling. The initial diagnostic capacities and incorrect
zero-component-eviction gate are retained but excluded from final conclusions.

## Remaining
Fixed candidate and independent annotated tag are recorded in the final review
bundle. Serial replay does not establish production concurrent scheduling.
