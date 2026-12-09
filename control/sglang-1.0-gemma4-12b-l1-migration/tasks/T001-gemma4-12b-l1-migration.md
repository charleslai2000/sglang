# M02 — Gemma4 12B production-route migration

Status: ACTIVE — production recipe frozen; targeted FP8 quality and correctness disposition remain open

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
- Production GGUF recipe and closeout evidence are frozen in `../runs/M02-CLOSEOUT-20261209.md`; commit/push state is tracked separately in Git after integration.
- Final production FP8 E5M2/CTA2/Graph/Radix GGUF quality rerun scored 29/32 versus prior same-fixture BF16/eager 31/32. Failures: `health:21` wrong option, `philosophy:24` stopped at `Question:`, `chemistry:49` reached 1,024 tokens; `business:51` now parses correctly. This is a small targeted regression, not broad quality acceptance. Earlier BF16 assessment wording was corrected: 31/32's sole failure was business:51, not psychology:48.
- Correctness/equivalence remains OPEN: three-prompt token parity, selected-row Q6_K oracle, and same-dtype graph/eager replay are bounded checks; they do not establish full logits/output equivalence. Do not claim full M02 acceptance.
- Do not repeat passed capacity, Graph, operator, or Radix checks. No evidence supports porting old FA2 Ragged Extend; active v1 source lacks that path and measured config is not feature-matched to historical T020.
- Current `gguf_humming.py` implements chunked conversion, ordered fused shards, original-weight release, metadata prep and Humming dispatch.
- Latest real launch attempt `runs/load-20261209T043254Z/` exited before model load because the venv could not locate SM86 `common_ops`; matching candidate binary exists at `/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so` and must be imported/validated via supported `SGLANG_KERNEL_COMMON_OPS_PATH` selection before retry. GPU/process/port/lock were cleaned. This is an artifact routing issue, not model correctness evidence.
- Humming conversion uint4 packing was verified against installed Humming 0.1.18 and real GGUF blocks; exact decoded block values matched (max error 0).
- Restored the historical Q6_K fused candidate at the GGUF matmul seam. Actual real-checkpoint routes: M=1 native MMVQ; M=16 and M=32 fused TileLang. Six selected vocabulary rows vs independent CPU GGUF dequant+FP32 GEMM max errors: 0.01240/0.00662/0.00795, all outputs finite. Fused failure now falls back to native MMQ first; only non-MMQ types use chunked decode. Detailed evidence: `runs/q6k-dispatch-20261209T070939Z/result.json` and `runs/gguf-standard-20261209T071500Z/q6k-dispatch-check.md`. This is not a full-vocabulary oracle.
- Standard prompt parity run completed on 2026-12-09: all three frozen prompts were evaluated against same-GGUF llama.cpp using identical token IDs and greedy sampling. Generated token sequences match exactly for all three (3/3, 32/32, 29/29 tokens). SGLang was eager Humming, BF16 KV, Full 65,536, SWA 40,960. This is limited short-prompt output parity only, not logits equivalence or a broad quality test. Evidence: `runs/gguf-standard-20261209T071500Z/assessment.md`.

## Remaining
Production operational configuration is frozen; remaining acceptance issue is explicit disposition of 29/32 final FP8 targeted quality and unresolved GGUF correctness/equivalence. Do not repeat passed capacity/Graph/operator/feature tests absent new evidence or authorization. Performance and old-T020 comparability, including decision not to port FA2 absent a clear regression, are in `../runs/M02-CLOSEOUT-20261209.md`. Finish narrow documentation/control-state commit and push without staging unrelated worktree changes.
