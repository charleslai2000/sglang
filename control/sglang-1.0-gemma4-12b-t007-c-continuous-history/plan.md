# Plan — T007-C

Status: ACTIVE

- Baseline R1 commit and tags are frozen at `39d416635dd8e7de66c4e0193cf0b563aa3b3860`.
- Reuse R1 D data from `/data/tmp/T007/T007-B-R1-20261216T0604Z/D-full-1123829-swa-40960.json`; do not rerun A.
- Build the T007-C CPU driver under `experiments/t007-c-swa-history/`, leaving the R1 driver and results untouched.
- Correctness gates passed: exact two-round R1 Oracle; all 800 fixture hashes; continuous-history Oracle = prior prompt + 255 forwarded outputs; production `release_kv_cache(checkpoint=False)` retains published prompt values, frees all 255 request-owned decode slots, and returns lock/request row.
- WIP commits pushed through `4d961d75f9` (plus frontier scope correction `f70f990b78`).
- The first matrix attempt stopped at the new continuous-oracle preflight before constructing any cache cell. It exposed a fixture binding error; the driver now selects `fixed_history_outputs[client, round_id]`, and a test verifies all 760 adjacent prompt joins.
- A second matrix attempt passed fixture preparation and ran one B request, then exited before writing a cell summary because request rows lacked the split-oracle fields. This was corrected in `34ec519d0b`; no service or GPU remained active.
- B/C/D bounded CPU retry started 2026-12-16T07:59:28Z; session `5905`, supervisor/PGID `510918`, Python PID `510919`, deadline 2h + 60s cleanup. A is derived from immutable R1 D without rerunning.
- B completed 800/800. Continuous native finished output yields same-client Oracle 9,727,240, non-additive cross-client Oracle 235, unique union 9,727,247; Full/joint hits 9,533,447/16; Full/SWA evictions 202,980/5,948,628. First SWA shortfall remains send32 (available 38, demand 1024, shortfall 986, reclaimed 1023); Inspector pre-shortfall occupancy is 32,762 prompt + 8,160 generated, total 40,922. End occupancy is 1,013,753 Full prompt + 1,020 generated and 39,936 SWA prompt + 1,020 generated.
- B first mismatch: send40/client0/round1, Oracle 1,279, Full 1,024, joint 1. After send0 release the generated endpoint node had 255 Full and 255 SWA values (locks 0, SWA LRU rank 0); before send40 that node was absent. Prompt node2 retained Full 1,023 but no SWA; node3 retained one Full/SWA token. After send32's 1,024-window-demand shortfall, subsequent 1-token SWA decode demands at available=0 each caused `evict_for_alloc` to evict 255 Full and 255 SWA values even while Full shortfall remained 0.
- The first retry completed B and C but stopped at D preflight: the oracle incorrectly omitted the fixed-history generated branch in prompt-only mode. This was a measurement-definition defect, not a cache result. The completed C artifact is retained under `matrix/C-fixed-prompt-only.json` as superseded evidence and is excluded from final comparisons.
- Corrected the oracle to use the fixture's next-round fixed history for every policy. Continuous-history cells therefore have same-client Oracle = previous prompt + 255 forwarded fixture outputs, and prompt-only cells can quantify the missing cached branch against the same ideal history. Correctness suite now passes 6 tests, including the prompt-only Oracle definition.
- C/D corrected rerun started 2026-12-16 in `matrix-reconciled/`; managed session `63594`, supervisor/PGID `511904`, Python PID `511905`, timeout 7200s + 60s cleanup. A remains reused from R1 D and B's passing result is unchanged by this Oracle-only correction.
- Next: inspect corrected C/D results, reconcile all four cells, complete report, commit/tag and verify remote state.
