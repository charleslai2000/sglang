# M02 — Gemma4 12B production-route migration

Status: ACTIVE — restore GGUF Q4_0 production compute on v1.0.0

## Work area
Worktree `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`, existing origin `charleslai2000/sglang`. User confirms this repository is owned for this task; do not modify `/home/ubuntu/workspaces/3rdparty/sglang-hicache`.

## Objective
Resume the original official Gemma4 12B QAT Q4_0 GGUF production path, based on accepted legacy reference `9cc7b886cb` and current v1.0.0 architecture. CT experiments are closed; retain their records and valid general fixes but do not continue CT work or broadly audit/revert history. Do not require full native MMQ correctness certification before restoring Humming and the tied Q6_K head. Verify exact Humming 0.1.18 pack/schema semantics before changing packing; run same-checkpoint correctness tests, then production KV/capacity/features and matched T020 quality/performance. Keep all work to `sglang-1.0`, commit and push useful milestones promptly, and continue absent a concrete technical/authorization hard blocker.

## Inputs and authority
- Official v1.0.0 baseline `168f85b3a1d85935da845cef2dd7fdd777329db1`.
- Legacy reference `9cc7b886cb4c7c656146f8e7a72cd63402f77cdd`, tag `gemma4-12b-3090-l1-v1.0`.
- Official GGUF `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`, 6,975,879,296 bytes, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- Required GPU serialization lock `/tmp/f1-r16b-gpu-exclusive.lock`; acquire before each workload and inspect processes/ports/GPU/lock. Preserve bounded run artifacts and reap owned services.
- T020 historical report and frozen inputs are under `/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-12b-l1-performance/`; consult as read-only references.

## Completion
Verified Q4_0-to-Humming conversion and actual Humming kernel dispatch; same-checkpoint eager correctness against saved llama.cpp/T021.2 histories; restored/validated fused Q6_K head without expanding a resident vocabulary matrix; production FP8 E5M2, Full within 2% below 1,146,880 (record actual capacity and delta), SWA 40,960 (actual page alignment recorded), chunked prefill 2048; do not investigate the prior ~180 MiB difference, CTA2, BF16 FA2 ragged extend, CUDA Graph and Radix; targeted quality regression and matched T020 performance or concrete evidence-based blockers. Report acceptance accurately, with commit SHA, push status and worktree state. Do not relax targets or imply historical evidence is current acceptance.

## Current result / blocker
- Current branch HEAD: `57ab45e9a2`; `origin` is `2c4598c142`, so this latest report/test commit is local-only after a TLS push failure.
- Current `gguf_humming.py` already implements chunked conversion, ordered fused shards, original-weight release, metadata prep and Humming dispatch. `SGLANG_GGUF_HUMMING` is off in diagnostic wrappers; no Humming runtime pass yet.
- Latest real launch attempt `runs/load-20261209T043254Z/` exited before model load because the venv could not locate SM86 `common_ops`; matching candidate binary exists at `/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so` and must be imported/validated via supported `SGLANG_KERNEL_COMMON_OPS_PATH` selection before retry. GPU/process/port/lock were cleaned. This is an artifact routing issue, not model correctness evidence.
- Humming conversion currently uses `values - 8` then `ops.pack_weight(...,4)`. This matches Humming's signed two's-complement uint4 packing only if its schema applies the implicit -8 once; prove contract using installed package and real Q4_0 weights before changing code. Start with upstream CTA heuristic; CTA2 remains deferred until correctness, then restore shared-memory fit guard.
- v1.0 already contains chunked Q6_K tied-head fallback; old fused T020.2 kernel has not been ported. Integrate it locally at the existing GGUF matmul seam if compatibility/tests support it; retain packed tied embedding and fallback.
- The first uncommitted standard-prompt attempt was not valid (wrong fixture and diagnostic environment); its allocated pools were BF16 Full=65,536/SWA=40,960, but no prompt output was produced. `run-three-prompts-ab.sh` now reuses the frozen three `prompt_ids` and asks llama.cpp plus eager BF16/Humming SGLang for 32 greedy tokens, with no diagnostic tensor or memory-snapshot env. Run it and inspect actual token IDs/results before claiming correctness. Preserve W4A16 CT results without treating them as GGUF results.

## Remaining
Execute the corrected llama.cpp/Humming standard prompts; integrate Q6_K without assuming the legacy fallback's layout; verify M=1/16/32 dispatch; then FP8 E5M2 with the accepted Full tolerance, CTA2, FA2, Graph, Radix, targeted quality and matched T020. Commit/push milestones, remove only concretely disposable diagnostic code/artifacts, and keep all protected/unrelated work untouched.
