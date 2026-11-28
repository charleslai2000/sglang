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

(in progress)

## Remaining

- Determine the GGUF metadata/tensor inventory and whether SGLang resolves a text-core config.
- Load and serve; verify weights, then Humming equivalence for Q4_0.
- Pool sizing, three-tier HiCache namespace, decode graph.
- Correctness, telemetry, performance matrix, report.
