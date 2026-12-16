# T007-I — Native joint_lru CPU verification

Status: ACTIVE
Work area: `experiments/`

## Objective

Test upstream Unified Memory `joint_lru` at the frozen KV byte budget and resolve H's unmapped SWA-reference evidence.

## Inputs

H baseline/tag, H CPU runner and raw E/F results, frozen D fixture/Oracle, upstream native Rust TreeCore and allocator.

## Completion

Follow `goal.md`. Keep all changes experiment-only. Capture actual joint victim returns and component effects, verify the budget and all 800 fixture identities in each cell, and distinguish the tree's SWA metadata from physical read mappings. Commit/tag/push and verify remote state.

## Result

Runner, strict summarizer, exact fixture guard, allocator release checks, actual Rust joint-victim capture, and H focused mapping observer implemented. WIP commits pushed through `de5d45b4f1`. H send559 replay remains active; native preflight and formal E/F have not started.

## Remaining

Complete H mapping trace; perform preflight, E/F, analysis and final evidence.
