# T001 — Equal-budget SWA reallocation

Status: DONE
Work area: experiments

## Objective
Determine whether two fixed-byte-budget SWA expansions restore multi-round joint prefix reuse and whether the resulting Full reductions introduce additional misses.

## Inputs
- Frozen T007-C final commit `d405c8eb3b84a65deae889f64afbf178b491aac1` and its A/B CPU artifacts.
- Production Gemma4 config and `HybridSWAPoolConfigurator` FP8 KV geometry.
- T007-C CPU driver, M06 C-8 hash fixture/order, and production Rust TreeCore lifecycle.

## Completion
- [x] Independently reconcile the FP8 geometry, page alignment, and candidate byte totals.
- [x] Reuse A/B; run fixed/continuous history at both candidate capacity pairs, with 800 matched hashes/order each.
- [x] Record per-round Full/joint/oracle/input rates, separate pool shortfalls/reclaims, first failure node state, and history-window loss.
- [x] Test the driver/accounting, write one report including full T007-C-relative diff and limitations, push commits, and verify an independent annotated tag.

## Result
Equal FP8 KV budget is 15,917,293,568 bytes. Candidate pairs are (Full=919,029, SWA=51,200) and (Full=893,429, SWA=52,480). The first produces 1,049 fixed and 1,304 continuous joint-hit tokens; the second produces 2,074 and 2,584. All four candidates show first pressure during round 1, first Oracle miss one request later, and joint reuse is zero by round 4. Full-capacity contraction moves the first Full shortfall from send724/round18 to send704/round17. All six cells have identical 800 hashes/order; original A/B are reused without rerun. Eight focused tests pass.

## Remaining
- None. Full evidence, Inspector states, 20-round tables, full diff, commit/tag, and remote identities are in `/data/tmp/T007/T007-D-FINAL.md`.
