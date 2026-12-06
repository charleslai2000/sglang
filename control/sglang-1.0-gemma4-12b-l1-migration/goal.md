# M02 — SGLang v1.0.0 / Gemma4 12B L1 migration

Status: ACTIVE

## Goal
Continue the accepted Gemma4 12B QAT Q4_0 L1 migration on official SGLang v1.0.0 in the existing local `sglang-1.0` worktree, which tracks `charleslai2000/sglang` branch `v1.0-3090-gemma4`. Keep the established repository, branch, remote, and worktree layout unchanged.

## Scope
- GitHub repository: `https://github.com/charleslai2000/sglang`, with local `origin` pointing there and `upstream=https://github.com/sgl-project/sglang.git`. Do not make further repository/branch/worktree layout changes.
- `release-v1.0.0` identifies the clean official release baseline. The default/development branch is `v1.0-3090-gemma4`; do not create `v1.0-3090-falcon` unless separately requested.
- Preserve historical branches `main`, `3090-24g-opt`, `3090-24g-hicache`, and `3090-gemma4-e4b-hicache`; do not rewrite or delete them.
- Keep two local worktrees: `sglang-hicache` for historical implementation/regression references and `sglang-1.0` for v1.0 migration/development. Do not modify protected old-repo source edits as part of migration.
- Restore only Gemma4 12B L1: QAT GGUF loader/name map; Full/SWA shared-KV owners, FP8 E5M2; Q4_0 Humming W4A16; TileLang fused Q6_K head; Humming CTA2; FA2 BF16 ragged extend; CUDA Graph, L1 radix and only necessary scheduling fixes. Prefer verified upstream support. Do not replace whole Scheduler, ModelRunner, Memory Pool or Attention Backend; do not add abstractions for cosmetic code reduction.
- Correct M01 source judgments as needed based on exact v1.0 source, including KV dtype registration and Extent built-in support.
- No L2/L3 migration, extra model/hardware, new optimization, or complete 4,200-item evaluation. Use only targeted frozen quality regression.
- Continue through implementation, builds, tests, repair, targeted quality and matched T020 TPS/TTFT/TPOT acceptance. Do not silently reduce capacity/features; report regressions and blockers accurately. Commit/push authorized small WIP changes to `v1.0-3090-gemma4`. No force push.

## Completion
Every specified capability is verified already in v1.0.0 or narrowly restored; independent quantization/oracle checks, ownership/capacity/lifecycle and CUDA graph/fallback gates pass; frozen targeted quality regression passes; matched T020 resource configuration and TPS/TTFT/TPOT evidence supports the L1 production baseline; actual source delta and unresolved risks are documented; `v1.0-3090-gemma4` is synced and the target worktree is clean.
