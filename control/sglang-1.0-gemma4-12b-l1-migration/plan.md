# M02 Plan — GGUF production path restoration

## Current state (2026-12-09)
- User corrected the active route: official W4A16 CT comparisons are closed and retained as reference; the production target is `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b` (6,975,879,296 bytes).
- Active worktree `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`, HEAD `6baf4bba362be2aaadc6770a1918e2c46fa90d21`; user confirms this repository is the only owned scope. The old `sglang-hicache` tree must remain unchanged.
- No uncommitted `python/` or `test/` modifications were present when corrected. CT-related results remain in `runs/w4a16-20261208/` as historical reference; do not run additional CT experiments or undertake a broad historical audit.
- GGUF path already contains the 667-tensor Gemma4 mapping/coverage validation, native Q4_0 -> Humming W4A16 conversion (`gguf_humming.py`), dispatch, chunked conversion and storage release, plus tied packed vocabulary embedding. Conversion is env-gated, defaults off. Latest invocation had no SM86 `common_ops` library in the venv and failed during import before model load; all GPU processes/ports cleaned, GPU 1 MiB, lock free. Existing built candidate at `/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so` must be imported/validated via `SGLANG_KERNEL_COMMON_OPS_PATH` before retry. Log: `runs/load-20261209T043254Z/server.log`.
- T016 historical report records FP8 E5M2 Full=1,146,880, SWA=40,993 page-aligned for 40,960 requested, 7.27 GB packed weights, 15.02 GB KV and 0.14 GB graphs; not current v1.0 acceptance. T020 historical performance is descriptive pending matched v1.0 workloads.
- Current branch has already implemented Q6_K chunked head path; it lacks old T020.2 fused Q6_K kernel. Preserve tied packed storage and integrate fused path narrowly at existing `fused_mul_mat_gguf` dispatch, rather than modifying generic LogitsProcessor unless required.
- Humming encoding question is unresolved: implementation subtracts 8 before `ops.pack_weight`, while user notes legacy path passed unsigned `values`. Inspect installed `pack_weight`, schema, and exact checkpoint block decode; prove resulting dequantized weights numerically before enabling. Current CTA2 branch overrides the bucket containing M=32 to 2 CTAs without the old `_fits_two_ctas` shared-memory guard; initially use upstream Humming default heuristic, defer CTA2 until correctness and then reintroduce a tested safety guard.
- Prior W4A16 quality (BF16 30/32, E5M2 29/32) and exploratory performance are not GGUF results. Do not report them as GGUF acceptance.

## Active frontier and sequence
1. Fix SM86 extension selection/import from the existing matching build; validate direct GGUF kernel and installed Humming contract on real weights. No new duplicate compile until inspecting candidate binary/build artifacts.
2. Turn on `SGLANG_GGUF_HUMMING=1`; bounded eager BF16 model launch. Record conversion coverage, memory, actual Humming dispatch; run same-checkpoint three saved requests and exact llama.cpp reference/logit comparison. Keep request IDs, 32-token cap and settings matched.
3. Integrate and validate the accepted fused Q6_K tied LM head (reference `9cc7b886cb`, old implementation `d6be36dd14`, T020.2 evidence) while retaining chunked fallback and packed embedding storage.
4. After eager correctness evidence, measure production FP8 E5M2 + SWA 40,960 and Full baseline 1,146,880 with up to 2% reduction accepted (record actual capacity and baseline delta), context 32768, chunked prefill 2048. Do not investigate the prior ~180 MiB difference. Then CTA2, FA2 BF16 ragged extend, decode CUDA Graph and Radix one variable at a time. Run matched T020 cells and targeted quality set.
5. Commit/push coherent task-owned results at milestones. Update task/frontier/report as evidence arrives. No blanket staging; preserve prior diagnostics and CT runs.

## Gates and known limitations
- Current v1.0 import failure is a kernel artifact selection/environment issue, not yet a GGUF model failure; investigate independently while doing CPU-only source work.
- Full correctness needs same checkpoint, same history, and aligned llama.cpp/reference logits or equivalent output comparison; previous 5-token one-token probe is not a correctness gate.
- Historical capacity and T020 measurements are reference only; rerun on current branch.
