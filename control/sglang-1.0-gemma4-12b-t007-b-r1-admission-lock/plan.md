# Plan — T007-B-R1

Status: ACTIVE

- Baseline and preserved tag verified at start: `8e4afcebfa6b93012e3822d81b2a18378b8e62c0`; `t007-b-capacity-cpu-20261215`.
- Production review: `Req.init_next_round_input` calls `match_kv_cache` but does not lock. `_commit_prefill_admission` performs `req.lock = tree_cache.lock(req.last_node)`. Unified checkpoint unlocks the current receipt and locks the inserted endpoint; release checkpoints, frees request-owned slots, unlocks, and returns the row.
- Driver fix pushed in WIP `92e2244866`, with capacity instrumentation in `0da5a3c963`. Targeted exact Oracle + prefix-lock test passed 1/1; full current driver tests passed 3/3 before matrix launch.
- Four revised cells are running under `/data/tmp/T007/T007-B-R1-20261216T0604Z/`. Capture actual output and final status after the process exits.
- Compare to R0 artifacts `/data/tmp/T007/T007-B-capacity-matrix-20261215T1945Z/` and final path snapshots `/data/tmp/T007/T007-B-causal-path-20261215T2010Z/`.
