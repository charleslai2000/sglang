# M01 — SGLang v1.0.0 migration study

Status: complete; pending architectural disposition.

## Objective
Produce one read-only, source-grounded comparison of `3090-24g-opt`, `3090-24g-hicache`, and `3090-gemma4-e4b-hicache` work against official SGLang v1.0.0 (`168f85b3a1d85935da845cef2dd7fdd777329db1`); classify functional work A–D with commit/path/symbol evidence; assess extension boundaries and RTX3090 SM86 / V100 SM70 constraints; recommend migration strategy, risks, effort, sequencing, and proposed acceptance criteria. Use accepted Gemma4 12B L1 V1.0 and T021.2 as historical regression references.

## Scope and constraints
- Read-only Git/source/dependency study. No production code changes, merge/rebase/cherry-pick, migration implementation, new worktree, model quality evaluation, performance experiment, or GPU workload.
- Preserve the three pre-existing uncommitted Gemma T021.2 diagnostic edits untouched and uncommitted.
- Deliver one consolidated Markdown report and push the task-owned documentation.
- End after the study and await architecture review; do not implement or run its proposed regression plan.

## Completion
Report, task result, repository/remote identities and state are recorded; task-owned docs are committed/pushed; architecture questions and migration boundary are explicit.
