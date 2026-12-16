# T007-I — Native joint_lru CPU verification

Status: DONE
Work area: `experiments/`

## Objective

Test upstream Unified Memory `joint_lru` at the frozen KV byte budget and resolve H's unmapped SWA-reference evidence.

## Inputs

H baseline/tag, H CPU runner and raw E/F results, frozen D fixture/Oracle, upstream native Rust TreeCore and allocator.

## Completion

Follow `goal.md`. Keep all changes experiment-only. Capture actual joint victim returns and component effects, verify the budget and all 800 fixture identities in each cell, and distinguish the tree's SWA metadata from physical read mappings. Commit/tag/push and verify remote state.

## Result

Both frozen 800-request CPU cells completed. Strict summary reports `FAIL` only for the complete-prefix target; frozen identities/Oracle, native route, byte budget, request release, allocator ledger, and actual L1 read mappings pass for E and F. Review evidence and the implementation diff with source call chain are in `/cache/tmp/sglang-1.0/`.

## Remaining

None within this Goal. The result does not establish GPU behavior or production readiness.
