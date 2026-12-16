# Plan — T007-C

Status: COMPLETE

- Baseline is frozen at R1 commit `39d416635dd8e7de66c4e0193cf0b563aa3b3860`; A reuses the immutable R1 D trace and its prompt hashes, without rerunning the cache workload.
- B/C/D completed 800/800 requests each with 40 clients × 20 rounds, the M06 send order and all 800 prompt hashes. CPU-only deterministic serial access; no GPU, service, scheduler, or M06 rerun.
- Fixed-history Oracle union is 9,533,447 tokens: 9,533,440 same-client plus 235 non-additive cross-client candidates, with 7 tokens of overlap-aware cross contribution. Continuous-history Oracle union is 9,727,247: 9,727,240 same-client plus 235 cross-client candidates, also with 7 tokens of union contribution. Fixed history reuses the previous prompt; continuous history reuses previous prompt + 255 forwarded fixture outputs.
- A/B native finished checkpoint: Full/joint hits 9,533,447/16; Full/SWA reclaim 202,980/5,948,628. C/D prompt-only: Full/joint hits 8,763,651/30; Full/SWA reclaim 806,624/5,349,232. C and D cache traces are identical; only their theoretical Oracle differs because prompt hashes are identical and finish release frees every generated suffix.
- A/B first SWA shortfall is send32/client32/round0: demand 1,024, SWA available 38, shortfall 986, reclaim 1,023 SWA values, Full shortfall/reclaim 0. C/D first shortfall is send39/client39/round0: one-token SWA demand with zero available; Full shortfall is 0, but production `evict_for_alloc` reclaims 1,023 Full and 1,023 SWA values.
- All four first Oracle mismatches occur at send40/client0/round1. A/C (fixed) Oracle 1,024; B/D (continuous) Oracle 1,279. Native A/B hit 1,024 Full but only 1 joint token; prompt-only C/D hit 1 Full and 1 joint token.
- B Inspector confirms the 255-token generated endpoint exists after send0 release (Full/SWA values 255/255, locks 0, SWA LRU rank 0), then is absent before send40. The intervening SWA capacity pressure co-evicts Full values despite zero Full shortfall. C/D instead lose the prior prompt node itself; `checkpoint=False` retains prompt values at release and frees all 255 decode-owned slots.
- Final correctness suite: 6 passed, including exact two-round oracle, fixture hash/history joins, production config/window, and `checkpoint=False` release semantics. The complete report and R1-relative diff are `/data/tmp/T007/T007-C-FINAL.md`.
- Final source commit and independent annotated tag: `t007-c-continuous-history-20261216`; remote status is recorded in the report.
