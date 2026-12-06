# M02 — Gemma4 12B L1 migration

Status: ACTIVE

## Work area
Worktree `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`, tracking the existing GitHub repo `charleslai2000/sglang`.

## Objective
Restore the explicitly listed, previously accepted Gemma4 12B L1 production capabilities on the exact SGLang v1.0.0 source baseline; validate numerical, cache/graph, targeted T021.2 and matched frozen T020 metrics; deliver one consolidated report. Review and commit/push the existing rules/config/control-record migration as WIP. Do not change repository layout, migrate L2/L3 or other models/hardware, rerun the 4200-item test, or add optimizations.

## Inputs
- Official tag `v1.0.0`, peeled commit `168f85b3a1d85935da845cef2dd7fdd777329db1`.
- GGUF `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- T020 frozen report and T020.2/T020.3 under `/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-12b-l1-performance/runs/`.
- T021.2 frozen fixtures/scorers under `/data/sglang-hicache/gemma4-12b/runs/t0212/` and the old repository's correctness-closure control directory.
- Preserve `/home/ubuntu/workspaces/3rdparty/sglang-hicache` and its three pre-existing diagnostic source modifications unchanged.

## Completion
All user-specified L1 features are verified already in v1.0.0 or narrowly restored; exact weight representation/oracle and owner/capacity/lifecycle checks pass; graph capture/replay and fallbacks pass; targeted frozen quality fixtures pass without rerunning the 4200 expansion; T020-compatible resource/configuration and matched TPS/TTFT/TPOT data are measured with no hidden capacity or feature reduction; one report includes actual code delta, evidence, risks, unresolved blockers and final pushed SHA/remote/worktree status.

## Result
- Existing `sglang-1.0` full-history checkout remains based on official v1.0.0 commit `168f85b3a1d85935da845cef2dd7fdd777329db1`; GitHub origin was changed from the standalone private repo to existing `https://github.com/charleslai2000/sglang.git`. `upstream=https://github.com/sgl-project/sglang.git`.
- Renamed the local migration branch to `v1.0-3090-gemma4`; pushed it to the existing origin without force. Created and pushed `release-v1.0.0` pointing at the official release commit. Set GitHub default branch to `v1.0-3090-gemma4`.
- Verified existing remote refs were not rewritten: `main=5263568bcbf9da7b463e25c136f6aa92eedc3c08`, `3090-24g-opt=d59bfd4bee1d1482075f503dbf447a442f55c530`, `3090-24g-hicache=145866a67699eeebc24d66ec581639adc9047a65`, and `3090-gemma4-e4b-hicache=f0ed163f78f2fd2208f61221740680d052a9bfa1`. No `v1.0-3090-falcon` branch was created.
- GitHub API reports `fork=false` and `parent=null` for `charleslai2000/sglang`; the desired official Fork metadata is not established by setting branch/default or Git remote. This is recorded as an unresolved GitHub-side discrepancy.
- v1.0 has built-in `fp8_e5m2` and the platform-registered KV dtype mechanism. No Extent backend is registered in release `StorageBackendFactory`; L3 is out of scope.
- v1.0 includes Gemma4 causal/multimodal/unified model support, config overrides and `Gemma4ForCausalLM` registry support. Pinned GGUF recognizes architecture `gemma4` but the config uses `gemma4_text`; generic loader name map has no corresponding builder, so target load fails before model construction without the narrow map.
- Generic v1 GGUF Q4_0/Q6_K path lacks the accepted Humming conversion/CTA2 hook, fused Q6_K head, and FA2 ragged extend/prefix-budget path. These are in-scope migration items, not yet accepted in this goal.
- Isolated environment `/home/ubuntu/venvs/sglang-v1.0-m02`: Python 3.12.3, PyTorch 2.14.1+cu130, FlashInfer 0.7.4, Humming 0.1.18, TileLang 0.1.12, sglang-kernel 0.4.11; Rust server build and CPU smoke imports completed. RTX 3090 SM86 detected; no model/service or GPU workload has started.
- The target branch already contains earlier Gemma4 GGUF map commits (see branch history, including `f304967cf7` through `fa725c2fcc`). Their tests and real-artifact validation are described in prior task records; re-run them in the current isolated environment before relying on them for M02 acceptance.

## Remaining
Review and commit/push the existing rules/config/control-record migration as an authorized small WIP commit, without layout changes. Revalidate exact source and tests; commit/push loader slice. Inspect and narrowly port necessary model differences; restore and test shared-KV ownership, Full/SWA capacities, FP8 E5M2 lifecycle, Q4_0 Humming W4A16/CTA2, fused Q6_K head, FA2 BF16 ragged extend/workspace fallback, L1 radix and CUDA Graph. Then run targeted T021.2 fixture/scorer and matched T020 configuration/argv, report TPS/TTFT/TPOT without silent capacity/feature changes. GPU workload wrappers require the project-designated exclusive lock. Do not stage any old-repository file into this new repository.
