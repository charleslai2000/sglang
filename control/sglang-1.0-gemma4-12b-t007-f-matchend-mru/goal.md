# T007-F — Validate SWA MatchEnd MRU refresh and multi-round prefix reuse

Status: COMPLETE WITH LIMITATIONS

## Objective

Under frozen T007-D/E CPU fixtures and real Rust TreeCore, test whether SWA MatchEnd MRU refresh retains obsolete old windows at the expense of other clients' reusable windows during capacity eviction.

## Baseline and authority

- Frozen baseline: `ee103a441402d66ba1de1e8d94212efb4c22e0b2`; existing T007-C/D/E commits and tags remain unchanged.
- CPU-only default-off experiment implementation was used on the scoped L1 Full+SWA path. No production default, capacity, scheduling, model configuration or eviction framework changed.
- No GPU, service, L2/L3, M06 rerun or production GO.

## Completed acceptance work

- Corrected E/F cadence evidence from frozen JSON with reproducible offline analysis. All 43 original/interval=128 request rows match on prompt hash, Oracle, Full and joint values. Reclassified send41 using as-of endpoint windows and unique physical slots; explicitly unioned both c00 R0 endpoints.
- Built one Rust binary for OFF/ON; actual Inspector SHA256 `67ad2f3f39ce36b86fa42aeb7468d09b5eb2660e94629206ba74ca67fca90f3d`. Gate uses actual `Q/H/W/P`, preserves every other lifecycle operation, and records activation.
- E/F send0–42 OFF/ON mechanism runs show ON suppresses the send40 SWA MatchEnd refresh without changing that match's prior SWA LRU order. It changes send41 victims and recovers send42 joint hits to E `1024/1024` and F `1279/1279` against Oracle.
- E/F each completed 800 requests OFF and ON at interval=128. The same fixture identities were validated 800/800; every Rust joint hit matched the Req initialized prefix and stayed within its offline Oracle.
- Added focused gate threshold/LRU tests. Full Rust suite: 980 passed, 0 failed, 1 ignored.
- Two review files, final commit and annotated tag are recorded in the final task closeout.

## Result and evidence boundary

The candidate improved E/F total joint reuse from 2,074/2,584 to 7,207,945/7,375,990 tokens in this serial deterministic CPU mechanism. It preserved all oracle joint reuse through round 16, but true independent Full capacity shortfall began at E send697 and F send698 (OFF: send704 in both); Full losses and joint reuse then fell. The fixed serial driver does not model production concurrency, overlap or admission reordering. This evidence does not authorize production deployment.
