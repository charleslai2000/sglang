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

Runner, strict summarizer, exact fixture guard, allocator release checks, actual Rust joint-victim capture, and H focused mapping observer implemented. WIP commits are pushed through `056d50ee6c`. H send559 replay completed with exact frozen counts; device-pack remaps account for every stale reference, while the actual matched-prefix owner-ID maps passed all 560 request checks. Native preflight passed: joint walk support is active, E/F send40 Oracle hits are 1024/1279, and a low-budget smoke selected 23 actual Rust joint victims over six walks without fallback.

## Remaining

Complete original-budget E/F, analyze round/victim causality and mapping evidence, then publish final evidence and freeze the Goal.
