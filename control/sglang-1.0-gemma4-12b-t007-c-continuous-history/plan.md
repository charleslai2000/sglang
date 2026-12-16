# Plan — T007-C

Status: ACTIVE

- Baseline R1 commit and tags are frozen at `39d416635dd8e7de66c4e0193cf0b563aa3b3860`.
- Reuse R1 D data from `/data/tmp/T007/T007-B-R1-20261216T0604Z/D-full-1123829-swa-40960.json`; do not rerun A.
- Build the T007-C CPU driver under `experiments/t007-c-swa-history/`, leaving the R1 driver and results untouched.
- Correctness gates passed: exact two-round R1 Oracle; all 800 fixture hashes; continuous-history Oracle = prior prompt + 255 forwarded outputs; production `release_kv_cache(checkpoint=False)` retains published prompt values, frees all 255 request-owned decode slots, and returns lock/request row.
- WIP commits pushed: `8984d67d22`, `4acd799e9d`, `b8b9fde270`, `9ab6b9e2e8` (plus frontier scope correction `f70f990b78`).
- B/C/D bounded CPU matrix started 2026-12-16T07:52:39Z; session is managed by the active task. A is derived from immutable R1 D without rerunning.
- Next: inspect each condition artifact and process status as it completes; correct any failures, then reconcile four-cell result and finish report/tag.
