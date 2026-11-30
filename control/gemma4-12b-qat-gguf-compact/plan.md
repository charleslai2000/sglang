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

- `tasks/T016-12b-qat-q4-gguf-deployment.md` — ACTIVE (historical task record; delivered through T018.3).
- `tasks/T019-1-l1-cache-reuse.md` — DONE.

## T019.1 established

On baseline `a08a8afd60`, the fixed 32×4 c32 load has a token-trie oracle of 58.70 % reusable
prompt tokens and realised only 16.92 % at SWA=40,960 (249.33 TPS). A controlled SWA sweep on the
same load — 40,960 / 45,056 / 57,344 / 65,536 / 73,728 / 81,920 — gives 249.33 / 280.71 / 338.02 /
366.05 / 412.96 / **446.07** TPS and 16.92 / 19.84 / 37.98 / 44.30 / 53.40 / **58.70 %** hits: at
81,920 the oracle is reached exactly, extend falls 98.94 → 44.48 s, decode stays ~28.3 s, and Full
falls 1,119,135 → 300,595 tokens. All six cells 128/128, zero failures.

The acceptance workloads show the trade is not free. Complete SWA=81,920 cells: original 40×20 C-8
**55.62 TPS** (800/800, 6.56 % hits vs 90.39 % oracle, 9,115,818 Full tokens evicted) and hot c32
32×20 **59.89 TPS** (640/640, 14.59 % vs 90.39 %, 6,861,145 evicted). Complete SWA=40,960 C-8:
**50.60 TPS** (800/800, 1.10 % hits, SWA pool exhausted at 98 free tokens, only 226,852 Full
evictions). The 40-client C-8 fails on opposite sides of the same 22.6 GB budget, which the
SWA:Full cost ratio explains: 163,840 B vs 8,192 B per cached token, so 40 clients × (live window +
tail) = 81,920 SWA tokens = 13.4 GB before weights and Full. The short c32 objective (400–500 TPS)
is met; a global pool change is not justified and production stays at 40,960.

PR audit: #26907 eviction-suffix retention is absent (`evict_component` frees the whole SWA node) and
#27210's arbitrary-endpoint lock split is absent (`acquire_component_lock` increments whole-node
refs before checking the window bound); fresh-leaf window splitting exists but is not a general
guarantee. No mechanism was ported because the capacity sweep closes the c32 gap and neither PR is
shown to change the memory trade. One superseded C-8 attempt (655/800, 3,000 s wrapper timeout) is
retained as evidence only.

## Next action

T019.1 is closed with the evidence above; production pool stays at 40,960. If the deployment should
recover the short-c32 gain, it must choose per workload class: concurrency-based SWA sizing needs the
still-open L2/L3 restore paths (T017/T010 work) rather than a 24 GB L1 re-split, because 32–40
long-context clients cannot hold both their SWA windows and Full histories. Two L3 defects from T017
remain the blocker for that route.
