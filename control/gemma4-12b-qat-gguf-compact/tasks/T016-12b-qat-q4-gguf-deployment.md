# T016 — Gemma4 12B QAT Q4_0 GGUF compact deployment

Status: ACTIVE

## Work area

`control/gemma4-12b-qat-gguf-compact/**` (design, evidence, reports),
`python/sglang/srt/model_loader/gguf_name_maps.py` and
`python/sglang/srt/utils/hf_transformers/gguf_native.py` (GGUF name map and config/tokenizer
builders), plus whatever Gemma4 / KV-pool / HiCache code the 12B geometry actually requires.

## Objective

Serve `google/gemma-4-12B-it-qat-q4_0-gguf` on one RTX 3090 with the targets in `goal.md`:
compact Q4_0 weights (Humming W4A16 where the semantics allow, otherwise the native GGUF
path), FP8 E5M2 KV, Full pool 1 146 880 tokens, SWA pool 40 960 tokens inside a 15 GiB KV
budget, max 32 running requests, decode CUDA graph b32, complete three-tier HiCache with an
independent 12B namespace.

## Inputs

- Checkpoint: `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`
  (6 975 879 296 bytes, sha256 `93567e57a8fe…8a538b`).
- Existing fork state: commit `483fa08483`, tag `gemma4-e4b-3090-optimized-v1.0`.
- Frozen E4B comparison numbers from the tag message, not re-measured here.
- GPU lock `/tmp/f1-r16b-gpu-exclusive.lock`; venv `/home/ubuntu/venvs/sglang-3090`.

## Completion

`runs/T016-ACCEPTANCE.md` reports actual capacity and memory composition, correctness
(weight/quantisation identity, oracle and llama.cpp agreement, graph capture/replay, long
context, concurrency, L1/L2/L3 including a cross-process cold L3 restore), performance for
c1/c8/c16/c32 plus the frozen C-8 and long-context workloads, CUPTI/nsys utilisation,
remaining issues, commit SHA and remote sync state.

## Result

Report: `runs/T016-12B-QAT-Q4-GGUF.md` (renamed from the planned `T016-ACCEPTANCE.md`;
same content). Commit `de0b0aac2d` on `3090-24g-hicache`, pushed.

Delivered and measured: text-core GGUF serving (name map + quantised packed embedding,
`9d9188f1f3`); Full 1,146,880 / SWA 40,993 tokens at FP8 E5M2 inside the 15 GiB budget,
weights 7.27 GB, decode CUDA graph bs 1..32 with identical greedy output; correctness
chain (byte identity, FP32 oracle PASS, first token 236778 = reference argmax); matrix
c1 36.63 / c8 58.45 / c16 60.37 / c32 51.30 / three-tier 61.94 / long 17.04 TPS with
zero failed requests; nsys kernel mix (`mul_mat_q4_0` 87.0 %); L1+L2 and extent writes
plus a cross-process cold L3 restore at SWA floor 65,536; Q4_0↔Humming W4A16 bitwise
equivalence proof.

## Remaining

- Humming W4A16 for Q4_0: load-time repack hook + logits/A-B parity (equivalence is
  already proven bitwise, so this is integration only). Kernel is 87 % of GPU time.
- L3 cold restore at the target SWA pool: works at 65,536, not at 40,960 or the derived
  ~41 k floor; needs either a larger SWA pool (≈503 MB) or a fix in the SWA backup-chain
  completion. Not resolved by shrinking pools.
- Restore at production pools (only the deterministic small-pool shape was validated).
- Optional: c32 at the frozen 20 rounds (≈2.5 h), vision tower (text core only today).
