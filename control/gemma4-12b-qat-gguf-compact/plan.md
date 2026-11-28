# Plan — Gemma4 12B QAT Q4_0 compact deployment

## Established

- E4B stage frozen: tag `gemma4-e4b-3090-optimized-v1.0` → commit `483fa08483`, remote branch
  `origin/3090-24g-hicache` at the same commit, working tree clean. E4B is not re-certified here.
- Target checkpoint fetched to `/data/sglang-hicache/gemma4-12b/model/`
  (`google/gemma-4-12B-it-qat-q4_0-gguf`, architecture `gemma4`, Q4_0, 6.5 GiB main file plus a
  separate 0.16 GiB mmproj, so the text weights are in the main file).
- This fork already carries what the task needs at the framework level:
  `gemma4_causal.py` / `gemma4_unified.py`, `GGUFLinearMethod` + `GGUFEmbeddingMethod`
  (`Q4_0` is in `STANDARD_QUANT_TYPES`), GGUF→HF name maps with a hand-authored builder hook
  (`model_loader/gguf_name_maps.py`), native GGUF config/tokenizer builders
  (`utils/hf_transformers/gguf_native.py`), Humming post-load conversion (T012),
  FA2 ragged extend with bounded sub-batch (T013/T015), three-tier HiCache with Full/SWA pools.
- Installed `transformers` knows `gemma4` (`Gemma4TextConfig`, `model_type="gemma4_text"`), and
  `gguf` knows `MODEL_ARCH.GEMMA4`; transformers' GGUF conversion lists `gemma4` as supported.

## Frontier

1. Load and serve the 12B GGUF at all, with the exact 12B geometry (8 Full + 40 SWA layers),
   before any optimisation. Decisive unknowns: whether transformers' GGUF→config conversion
   yields a text-core config for a text-only gemma4 GGUF, and whether the GGUF tensor names map
   onto `Gemma4ForCausalLM`'s parameter names (Full-layer K/V sharing, tied lm_head, no PLE).
2. Then: Humming equivalence for Q4_0 (nibble order, FP16 scale, signed semantics) against an
   FP32 oracle; fall back to the native GGUF path with recorded evidence if not equivalent.
3. Then: KV/pool sizing to Full 1 146 880 + SWA 40 960 within a 15 GiB KV budget, decode graph
   b32, three-tier HiCache with a 12B namespace.
4. Then: correctness (logits/greedy vs llama.cpp and oracle), CUPTI/nsys telemetry, and the
   performance matrix.

## Active tasks

- `tasks/T016-12b-qat-q4-gguf-deployment.md` — ACTIVE.

## Next action

Inspect the downloaded GGUF (metadata, tensor inventory, quant mix), then attempt a first
CPU-side config/name-map resolution before touching the GPU.
