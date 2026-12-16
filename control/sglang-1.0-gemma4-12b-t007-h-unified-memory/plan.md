# Plan — T007-H

Status: COMPLETE — ACCEPTANCE FAIL (valid negative experiment)

## Inputs

- T007-G frozen source and results; T007-D/F CPU lifecycle, fixtures, Oracle and Inspector.
- Official Unified Memory implementation already present in the v1.0.0 checkout at `168f85b3a1d85935da845cef2dd7fdd777329db1`.
- Exact FP8 E5M2 geometry: 8,192 Full and 163,840 SWA bytes/token; total KV budget 15,917,293,568 bytes.

## Decisive frontier

Build an experiment-only adapter over `build_test_unified_pools` / `build_unified_pools` and the production budget sizing path. Preflight true CPU arena sharing and lifecycle correctness before E/F. All cache behavior remains in upstream `ChainAllocator`, `KVArena`, `Band`, `UnifiedRadixCache`, and Rust TreeCore.

## Result

- The upstream budget configurator and CPU `KVArena`/`ChainAllocator`/Rust Inspector build from Gemma4 FP8 geometry at the exact supplied byte budget; fixed request-table bytes are charged inside that bound.
- At a small real pool, native joint admission accepts Full and SWA demands independently above their initial sizing targets, but rejects both together when their joint bytes exceed the arena. Two-round fixed and continuous histories exactly match Oracle (1024 and 1279 joint tokens); the interval=128 run passes request release and virtual/physical/ledger reconciliation.
- MatchEnd suppression is ON in the actual Rust match result for eligible E/F matches; the frozen binary identity is recorded by the driver. The upstream native allocation/reclaim suite passes 16 tests and 33 subtests.
- Missing/changed request identities, a corrupt release ledger, leaked request ownership, and pressure-only causal attribution are rejected by preflight guard checks.
- E and F each completed all 800 requests with exact frozen prompt identity and Oracle totals. E recorded Oracle/Full/joint 9,533,447 / 8,376,117 / 4,615,687; F recorded 9,727,247 / 7,172,844 / 617,352. Both failed exact per-request Full and joint equality.
- First E joint miss: send559 (round13), after send558 evicted the required 255-token leaf and 1,023-token parent from Full and SWA. First F joint miss: send75 (round1), after send74 joint reclaim removed the required client path; Full and joint hit fell to 1 versus Oracle 1,279.
- Peak simultaneous allocations were 15,911,755,776 bytes, 163,840 bytes below the arena. Final allocator/release checks reported no errors. Captured mapping, virtual/physical map, TreeCore ledger and allocator counts reconciled.
- Review materials and final version identity are in the T007-H closeout and `/cache/tmp/sglang-1.0/`.
