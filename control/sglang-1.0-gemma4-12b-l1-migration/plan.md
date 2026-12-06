# M02 Plan

## Current state
- Worktree: `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`, tracking `origin/v1.0-3090-gemma4` on existing `charleslai2000/sglang`.
- GitHub default branch is `v1.0-3090-gemma4`; `release-v1.0.0` points to the official v1.0.0 commit `168f85b3a1d85935da845cef2dd7fdd777329db1`.
- Existing history is retained: remote `main=5263568bcbf9da7b463e25c136f6aa92eedc3c08`, `3090-24g-opt=d59bfd4bee1d1482075f503dbf447a442f55c530`, `3090-24g-hicache=145866a67699eeebc24d66ec581639adc9047a65`, `3090-gemma4-e4b-hicache=f0ed163f78f2fd2208f61221740680d052a9bfa1`. No force push was used. `v1.0-3090-falcon` was not created.
- `upstream=https://github.com/sgl-project/sglang.git`; `origin=https://github.com/charleslai2000/sglang.git`. The user has directed that repository, branch, and worktree layout is now frozen.
- User reconfirmed the existing repository/branch/worktree layout and directed no further layout changes. GitHub API reports `fork=false`, `parent=null`; record this as repository metadata, not as an active migration task.
- v1.0 has built-in `fp8_e5m2` and platform KV dtype registration; the release does not register built-in Extent in `StorageBackendFactory` per exact-source audit (verify source before future use).
- v1.0 includes Gemma4 causal/multimodal/unified model support. The carried `gemma4_text` GGUF name map and fail-closed 667-tensor coverage validator exist on the current branch; revalidation and tests passed as recorded below.
- Latest clean v1.0 server run with frozen TP1/FP8 E5M2/.96/context32768/requests32/chunk2048/decode-graph bs1–32 configuration loads the exact GGUF, answers health and an 8-token generation, and shuts down cleanly. Actual Full=988,917, SWA=40,960, so production Full=1,146,880 capacity is NOT met. T016 reference loaded weights at 7.27 GB/15.97 GB free; v1.0 uses 8.51 GB/14.73 GB free, a 1.24 GB difference that accounts for the ~1.21 GiB Full KV shortfall. Logs: `runs/load-20261206T102250Z/`; previous chunk4096 confirmation `runs/load-20261206T101851Z/`. Do not raise mem-fraction or reduce frozen runtime requirements to claim acceptance; investigate loader-resident-memory delta.
- The isolated venv `/home/ubuntu/venvs/sglang-v1.0-m02` is installed; PyTorch 2.14.1+cu130, Transformers 5.19.0, FlashInfer 0.7.4, Humming 0.1.18, TileLang 0.1.12 and sglang-kernel 0.4.11 are present. `pytest` is absent; the existing `unittest`-compatible regression was run directly. RTX 3090 SM86 detected.
- Frozen `config.json` sets `num_kv_shared_layers=0`; user disposition is to retain official independent Full/SWA pools and not port old cross-layer aliasing. Bounded live GGUF load+inference wrapper: `runs/run-v1-load.sh`. The global GPU lock is occupied despite idle RTX3090, so no duplicate workload will be launched.
- Generic v1.0 GGUF Q4_0/Q6_K route lacks accepted Humming conversion/CTA2, fused Q6_K LM head, and FA2 ragged extend/prefix-budget path.
- Old HiCache worktree has three pre-existing Gemma diagnostic source changes; leave unchanged.

## Frozen references
- GGUF `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- T020 frozen report and T020.2/T020.3 under `/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-12b-l1-performance/runs/`.
- T021.2 fixtures/scorers under `/data/sglang-hicache/gemma4-12b/runs/t0212/` and old `control/gemma4-12b-correctness-closure/`.

## Dependency order
1. **Rules/control WIP DONE:** reviewed and pushed migration in `8566ccc523`; layout unchanged. **GGUF map revalidation DONE:** frozen artifact SHA256 matches; all 5 existing test methods pass in isolated venv, including real 667-tensor coverage, loader dispatch, shared-K/V, untied-head and unknown-tensor gates. Baseline source/model and T020 comparisons: 48 layers (40 SWA / 8 Full), Full geometry 1×512 and SWA 8×256; Full and SWA cache buffers retain separate K/V despite shared Full K/V projection weights. Independent pools are implemented. Production target is Full=1,146,880 / SWA=40,960, FP8 E5M2; T020 L1-only performance used reduced capacities and disabled HiCache. Audit: `runs/config-and-kv-contract-audit.md`. **Fresh v1.0 service and decode-graph run DONE, capacity FAIL:** latest final chunk2048 run is in `runs/load-20261206T102250Z/`; it answers health and generation and captures decode graph bs1–32, but allocates Full=988,917 / SWA=40,960. No production capacity or matched performance/quality acceptance claim. v1.0 post-load resident weight usage 8.51 GB versus T016 7.27 GB; the 1.24 GB difference explains the ~1.21 GiB Full-token shortfall. Investigate loader resident memory without raising `.96` budget or reducing runtime requirements.
2. Inspect v1 Gemma4 implementation against frozen loader/checkpoint behavior; derive exact expected Full/SWA ownership and sizes from the T020 production launcher and checkpoint config.
3. Establish Full/SWA shared-K ownership, capacities, FP8 E5M2 scaling and release lifecycle; migrate only unimplemented contracts.
4. Restore Q4_0 Humming W4A16 and CTA2, plus fused Q6_K head with independent GGML decoder oracle and safe fallback.
5. Restore accepted FA2 BF16 ragged extend and bounded workspace fallback; keep native FP8 FA2 disabled unless already supported/evidenced.
6. Verify exact L1 capacities, L1 radix lifecycle, graph capture/replay/fallback.
7. Reuse targeted T021.2 fixtures/scorer only, then match frozen T020 config/argv and measure TPS, TTFT, TPOT and cache hits.
8. Consolidate one report; push small authorized WIP commits; verify final clean/synced worktree.

## WIP rules/control migration
The tracked agent rules, Pi settings/notes, and M02 Goal/Plan/Task/Frontier migration were reviewed and committed as `8566ccc523` (`chore: migrate agent rules and M02 control records`), pushed to `origin/v1.0-3090-gemma4`. JSON parsing and staged whitespace checks passed before commit; no repository/branch/worktree layout changed. GitHub Fork metadata is recorded as observed (`fork=false`, `parent=null`), not an active task.

## Source/configuration and capacity audit
The frozen checkpoint SHA256 and text config were verified. v1.0 already handles Gemma4 hybrid layer classification, Full K-to-V weight-shard duplication, separate Full/SWA KV owners, and FP8 E5M2 sizing. The historical T020 report explicitly reduces capacities per workload; its production server acceptance remains a separate Full=1,146,880 / SWA=40,960 target. Exact source/config geometry and caveats are recorded in `runs/config-and-kv-contract-audit.md`. No model load/inference has occurred.

## GGUF-map validation
The exact pinned GGUF SHA256 matches the frozen value. All five existing unittest methods pass in the isolated v1.0 venv, including 667-tensor real-file coverage and `GGUFModelLoader` dispatch, shared-K/V mapping, untied-head missing-tensor rejection, malformed config rejection, and synthetic unknown-tensor rejection. The environment has no pytest module, so the same unittest class was invoked directly. No model weights were loaded and no GPU inference was run.

## Branch-layout result
`release-v1.0.0` and `v1.0-3090-gemma4` were pushed to the existing origin. GitHub default branch is `v1.0-3090-gemma4`. Historical branches were not modified. No commits were force-pushed.

## Historical prerequisite
M01 read-only research is complete; see `M01-V1.0.0-MIGRATION-RESEARCH.md` for the summary and historical evidence. M02 implementation is authorized and owned by the task file below.

## Active task
`control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md` owns execution and results. Final acceptance report belongs in this repository.
