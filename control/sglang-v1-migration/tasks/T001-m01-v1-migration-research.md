# T001 — M01 v1.0.0 migration research

Status: DONE

## Work area
`control/sglang-v1-migration/`

## Objective
Complete a read-only, evidence-backed comparison of selected 3090 fork work against official SGLang v1.0.0; report migration paths and stop for architecture review.

## Inputs
- Target tag `v1.0.0` (`168f85b3a1d85935da845cef2dd7fdd777329db1`)
- Branches `3090-24g-opt`, `3090-24g-hicache`, `3090-gemma4-e4b-hicache`
- Accepted Gemma4 12B L1 V1.0 and T021.2 records

## Completion
One consolidated report with branch/commit/source/symbol evidence, A–D capability classifications, OOT/core assessment, SM86 and SM70 build/runtime constraints, risks, effort bands, sequencing and proposed regression criteria; task docs committed/pushed; no migration implementation or new experiments.

## Result
Research is complete in `runs/M01-V1.0.0-MIGRATION-RESEARCH.md`. Recommendation is a functional port to exact v1.0.0 by subsystem, not wholesale merge or commit-list replay. Major findings include existing Extent and radix/tree extension mechanisms, but no v1.0 registered KV dtype plugin API and no demonstrated Gemma per-layer Full/SWA external backend registry; v1.0's cu13 dependency pins differ from the installed workstation runtime, and V100 is separately unqualified. No code migration, new worktree, installation/build, GPU workload, quality run, or performance run was done.

## Remaining
None. Documentation-only commit `ead95d6e64` is pushed and origin sync verified; diagnostic diff hash is unchanged (`575547a5…`), GPU is idle, and the exclusive lock is free. Stop for architecture review; no implementation is authorized by this task.
