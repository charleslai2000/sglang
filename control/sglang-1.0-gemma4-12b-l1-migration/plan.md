# M02 Plan

## Current state
- Worktree: `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`, tracking `origin/v1.0-3090-gemma4` on existing `charleslai2000/sglang`.
- GitHub default branch is `v1.0-3090-gemma4`; `release-v1.0.0` points to the official v1.0.0 commit `168f85b3a1d85935da845cef2dd7fdd777329db1`.
- Existing history is retained: remote `main=5263568bcbf9da7b463e25c136f6aa92eedc3c08`, `3090-24g-opt=d59bfd4bee1d1482075f503dbf447a442f55c530`, `3090-24g-hicache=145866a67699eeebc24d66ec581639adc9047a65`, `3090-gemma4-e4b-hicache=f0ed163f78f2fd2208f61221740680d052a9bfa1`. No force push was used. `v1.0-3090-falcon` was not created.
- `upstream=https://github.com/sgl-project/sglang.git`; `origin=https://github.com/charleslai2000/sglang.git`. The user has directed that repository, branch, and worktree layout is now frozen.
- User reconfirmed the existing repository/branch/worktree layout and directed no further layout changes. GitHub API reports `fork=false`, `parent=null`; record this as repository metadata, not as an active migration task.
- v1.0 has built-in `fp8_e5m2` and platform KV dtype registration; the release does not register built-in Extent in `StorageBackendFactory` per exact-source audit (verify source before future use).
- v1.0 includes Gemma4 causal/multimodal/unified model support, but GGUF `gemma4_text` map/coverage validation was absent. The target repo previously contains a tested Gemma4 GGUF map implementation, but it is not in the current branch yet; do not claim it is integrated.
- The isolated venv `/home/ubuntu/venvs/sglang-v1.0-m02` is installed; reported packages include PyTorch 2.14.1+cu130, FlashInfer 0.7.4, Humming 0.1.18, TileLang 0.1.12 and sglang-kernel 0.4.11. RTX 3090 SM86 detected. No model/service workload has run.
- Generic v1.0 GGUF Q4_0/Q6_K route lacks the accepted Humming conversion/CTA2, fused Q6_K LM head, and FA2 ragged extend/prefix-budget path.
- Old HiCache worktree has three pre-existing Gemma diagnostic source changes; leave unchanged.

## Frozen references
- GGUF `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- T020 frozen report and T020.2/T020.3 under `/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-12b-l1-performance/runs/`.
- T021.2 fixtures/scorers under `/data/sglang-hicache/gemma4-12b/runs/t0212/` and old `control/gemma4-12b-correctness-closure/`.

## Dependency order
1. Revalidate the existing Gemma4 GGUF map commits on `v1.0-3090-gemma4`; compare/tests/config/pool derivation; commit/push the reviewed rules and control migration, then continue small implementation commits.
2. Inspect v1 Gemma4 implementation against frozen loader/checkpoint behavior; narrowly restore necessary model support.
3. Establish Full/SWA shared-K ownership, capacities, FP8 E5M2 scaling and release lifecycle.
4. Restore Q4_0 Humming W4A16 and CTA2, plus fused Q6_K head with independent GGML decoder oracle and safe fallback.
5. Restore accepted FA2 BF16 ragged extend and bounded workspace fallback; keep native FP8 FA2 disabled unless already supported/evidenced.
6. Verify exact L1 capacities, L1 radix lifecycle, graph capture/replay/fallback.
7. Reuse targeted T021.2 fixtures/scorer only, then match frozen T020 config/argv and measure TPS, TTFT, TPOT and cache hits.
8. Consolidate one report; push small authorized WIP commits; verify final clean/synced worktree.

## Branch-layout result
`release-v1.0.0` and `v1.0-3090-gemma4` were pushed to the existing origin. GitHub default branch is `v1.0-3090-gemma4`. Historical branches were not modified. No commits were force-pushed.

## Historical prerequisite
M01 read-only research is complete; see `M01-V1.0.0-MIGRATION-RESEARCH.md` for the summary and historical evidence. M02 implementation is authorized and owned by the task file below.

## Active task
`control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md` owns execution and results. Final acceptance report belongs in this repository.
