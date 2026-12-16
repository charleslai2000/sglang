# T007-D — Equal-budget Full/SWA capacity reallocation

Status: COMPLETE

## Objective
Measure whether reallocating the fixed production Full/SWA FP8 KV byte budget toward SWA restores C-8 multi-round prefix reuse with native finished checkpoints.

## Scope
- Baseline and frozen T007-C: `d405c8eb3b84a65deae889f64afbf178b491aac1`; preserve all prior tags and results.
- Reuse T007-C's CPU-only fixture, production Rust TreeCore lifecycle, M06 hashes/order, page 1, window 1023, chunk 2048, and admission lock.
- Reuse original-capacity A/B artifacts without rerunning. Run four new cells: fixed/continuous history at SWA 51,200 and 52,480, with Full capacities derived under the same FP8 KV byte budget.
- Report six-cell comparison, all rounds, capacity/reclamation evidence, first mismatch Inspector states, complete T007-C-relative diff, and version/remote identity in `/data/tmp/T007/`.
- Experiment code only. No production/default/scheduler changes, GPU, L2/L3, M06 rerun, cache redesign, or extra parameter search.

## Completion
The geometry and budget are independently verified; four added CPU cells complete 800/800 hash-matched requests and report measured lifecycle/capacity evidence; prior A/B are reused; 8 focused tests pass; the single report contains the six-cell and per-round comparison, Inspector evidence, full T007-C-relative diff, and verified commit/tag/remote identity.
