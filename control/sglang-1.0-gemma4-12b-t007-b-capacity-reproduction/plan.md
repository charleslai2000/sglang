# Plan — T007-B real-capacity C-8 reproduction

Status: COMPLETE (2026-12-15)

## Result
- The production Rust TreeCore CPU experiment ran all four 40-client ×
  20-round cells, 800 requests per cell, in the M06 L1 global send order.
  Every prompt hash matched the existing fixture. The final exact oracle,
  config and fixture tests passed 3/3.
- Aggregate Oracle/Full/joint/SWA-contiguous tokens: A
  9,533,440/9,533,447/9,533,447/777,487; B
  9,533,440/9,533,447/16/16; C
  9,533,440/9,533,447/9,533,447/777,487; D
  9,533,440/9,533,447/16/16. Full/SWA component values evicted: A 0/0,
  B 202,980/5,948,628, C 94,095/94,095, D 202,980/5,948,628.
- B/D first failed at send 40 (client 0, round 1): Oracle 1,024, Full hit
  1,024, SWA contiguous 1, joint prefix 1. The final Inspector trace records
  the prompt path before and after 39 other requests: node 2 kept its 1,023
  Full values but lost all 1,023 SWA values; node 3 retained one Full/SWA value.
  A/C had no Oracle failure. Raw lock, LRU, node-value, eviction and pool
  evidence is retained in the review bundle.
- Sufficient controls had at least 32,768 free tokens after every request:
  A Full/SWA minima 10,782,247/10,976,807; B Full 10,985,227; C SWA
  11,055,336. The other pool can evict shared-node values, so component-value
  eviction totals are not themselves proof that the enlarged pool was short.
  The initial zero-component-eviction gate was incorrect and remains preserved
  as a diagnostic artifact alongside the corrected headroom gate.
- M06 fixed-history tokens reproduce the prompts; cache outputs use a separate
  deterministic stream and differ in all 800 client rounds. They are not real
  Gemma4 generations. The deterministic serial mechanism replay does not
  establish production concurrent-scheduler behavior.

## Evidence
- Full four-cell records: `/data/tmp/T007/T007-B-capacity-matrix-20261215T1945Z/`.
- Final B/D path snapshots: `/data/tmp/T007/T007-B-causal-path-20261215T2010Z/`.
- Summary, report, test log and full baseline diff: `/data/tmp/T007/final/`.
- Baseline: `8615b742d19760796fa2e989a3d9facbcbf9ac55`.
- Code is under `runs/T007-B-cpu-capacity-reproduction/` in this Goal folder.

## Remaining
None. No GPU work, M06 benchmark rerun, production policy change, or unrelated
investigation was performed.
