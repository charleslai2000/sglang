# T001 — Equal-budget SWA reallocation

Status: ACTIVE
Work area: experiments

## Objective
Determine whether two fixed-byte-budget SWA expansions restore multi-round joint prefix reuse and whether the resulting Full reductions introduce additional misses.

## Inputs
- Frozen T007-C final commit `d405c8eb3b84a65deae889f64afbf178b491aac1` and its A/B CPU artifacts.
- Production Gemma4 config and `HybridSWAPoolConfigurator` FP8 KV geometry.
- T007-C CPU driver, M06 C-8 hash fixture/order, and production Rust TreeCore lifecycle.

## Completion
- [ ] Independently reconcile the FP8 geometry, page alignment, and candidate byte totals.
- [ ] Reuse A/B; run fixed/continuous history at both candidate capacity pairs, with 800 matched hashes/order each.
- [ ] Record per-round Full/joint/oracle/input rates, separate pool shortfalls/reclaims, first failure node state, and history-window loss.
- [ ] Test the driver/accounting, write one report including full T007-C-relative diff and limitations, push commits, and verify an independent annotated tag.

## Result
Implementation underway. Candidate Full capacities are 919,029 and 893,429 tokens for SWA 51,200 and 52,480 respectively; both equal the production pair's calculated FP8 KV byte total exactly.

## Remaining
- Four CPU cells, focused validation, interpretation, final report, commit/tag/remote verification.
