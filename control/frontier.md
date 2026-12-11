# Frontier

## sglang-1.0-gemma4-12b-l3-extent-migration
- T001 L3 Extent Storage migration — ACTIVE; M03 accepted and its three commits pushed; duplicate reclaim remains default-off. No M03 retest authorized or needed.
  - frontier: native 4K/8K official FastFile cold-process L3→Host→Device baseline PASS (`runs/native-baseline-20261210T213000Z/output/restore-verdict.json`); restore server shutdown was orderly, prime shutdown had detokenizer SIGTERM→SIGQUIT / timeout-wrapper KILL despite cleanup success. Narrow storage group API now has optional base methods and fail-closed injected `open_group`; no call sites yet, no tests run. Continue mapping resolved legacy Extent/T019.2/group-transaction source and implement Extent with atomic Full/SWA group commit, recovery, reclaim, and tests; E052 abbreviated refs remain unresolved. Preserve frozen M02 compute settings and M03 Rust TreeCore.
  - task: control/sglang-1.0-gemma4-12b-l3-extent-migration/tasks/T001-l3-extent-migration.md
