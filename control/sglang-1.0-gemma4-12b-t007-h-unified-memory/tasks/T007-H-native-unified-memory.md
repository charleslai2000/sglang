# T007-H — Native Unified Memory experiment

Status: ACTIVE
Work area: `experiments/`

## Objective

Complete the CPU-only native Unified Memory experiment and evidence contract in `goal.md`.

## Inputs

Frozen T007-G baseline/tag, T007-D/F fixture/lifecycle/Oracle/Inspector, official v1.0.0 Unified Memory allocator and the original KV byte budget.

## Completion

Follow `goal.md`. Preserve unrelated work. Prove the allocator path and byte budget from runtime objects; complete both 800-request conditions or preserve a concrete upstream CPU capability blocker; commit/tag/push and verify remote state.

## Result

WIP `56b5e2ee5c` is pushed. The CPU native-pool builder and interval=128 two-round preflight pass at a small byte budget; exact 15.9 GB E/F replays and native eviction test remain.

## Remaining

All implementation, preflight, full CPU runs, analysis and final review materials.
