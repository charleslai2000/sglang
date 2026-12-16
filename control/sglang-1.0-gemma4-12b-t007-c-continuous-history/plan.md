# Plan — T007-C

Status: ACTIVE

- Baseline R1 commit and tags are frozen at `39d416635dd8e7de66c4e0193cf0b563aa3b3860`.
- Reuse R1 D data from `/data/tmp/T007/T007-B-R1-20261216T0604Z/D-full-1123829-swa-40960.json`; do not rerun A.
- Build the T007-C CPU driver under `experiments/t007-c-swa-history/`, leaving the R1 driver and results untouched.
- Validate prompt checkpoint retention and decode KV release through production `release_kv_cache(checkpoint=False)` before the matrix.
- Run B/C/D with identical M06 prompt hash fixture and send order; summarize per-round reuse, same-client/cross-client non-additive oracle overlap, component evictions, shortfalls, and first failures.
- Next: implement deterministic continuous output selection and prompt-only release diagnostic, then run small CPU correctness gates before bounded 3-cell matrix.
