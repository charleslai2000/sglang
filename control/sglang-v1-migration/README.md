# M01 — SGLang v1.0.0 migration research

**Decision package for architecture review; no migration performed.**

- Target: official annotated tag `v1.0.0` → peeled commit `168f85b3a1d85935da845cef2dd7fdd777329db1` (2026-11-30).
- Current source: `3090-24g-hicache`, `5738f015184285d9f1cf94dcda55d404bf1cbf35`, equal to `origin/3090-24g-hicache` when inspected.
- Main report: [M01-V1.0.0-MIGRATION-RESEARCH.md](M01-V1.0.0-MIGRATION-RESEARCH.md).
- Scope: read-only Git/ref/source/dependency research. No merge, rebase, cherry-pick, code modification, GPU workload, new worktree, or quality/performance run.
- The three pre-existing uncommitted files `python/sglang/srt/models/gemma4_causal.py`, `gemma4_mm.py`, and `gemma4_unified.py` remain untouched and excluded. They are T021.2 gated diagnostics as described in the report.

The report proposes a migration sequence for architect disposition; it does not authorize implementation.
