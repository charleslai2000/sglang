# T007-B-R1 — Production admission lock and capacity validation

Status: COMPLETE

## Objective
Correct the CPU reproduction's request lock lifecycle to mirror production prefill admission, then rerun the exact T007-B Oracle and four capacity cells. Capture pre-reclaim capacity arithmetic and retained prompt/generated branch occupancy.

## Scope
- Baseline `8e4afcebfa6b93012e3822d81b2a18378b8e62c0`; preserve `t007-b-capacity-cpu-20261215` unchanged.
- CPU only, existing fixture/capacity/output/send-order/Oracle; no production source, policy, capacity, benchmark protocol changes, no M06 rerun, no L2/L3.
- Final single Markdown under `/data/tmp/T007/` with full incremental diff, lock verification, old/new four-cell results, first reclaim evidence, commit/tag and remote state.

## Completion
Tests and lock assertions pass; all four revised CPU cells complete and compare against the baseline candidate; send-32 shortfall and Inspector occupancy are evidenced; final candidate and a separate annotated tag are pushed and recorded in the single report.
