# Plan — T007-H

Status: ACTIVE

## Inputs

- T007-G frozen source and results; T007-D/F CPU lifecycle, fixtures, Oracle and Inspector.
- Official Unified Memory implementation already present in the v1.0.0 checkout at `168f85b3a1d85935da845cef2dd7fdd777329db1`.
- Exact FP8 E5M2 geometry: 8,192 Full and 163,840 SWA bytes/token; total KV budget 15,917,293,568 bytes.

## Decisive frontier

Build an experiment-only adapter over `build_test_unified_pools` / `build_unified_pools` and the production budget sizing path. Preflight true CPU arena sharing and lifecycle correctness before E/F. All cache behavior remains in upstream `ChainAllocator`, `KVArena`, `Band`, `UnifiedRadixCache`, and Rust TreeCore.

## Result

Pending.
