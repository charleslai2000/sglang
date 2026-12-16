# Plan — T007-H

Status: ACTIVE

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

## Remaining

Complete E/F 800-request CPU cells, analyze any first miss, and freeze review evidence/tag.
