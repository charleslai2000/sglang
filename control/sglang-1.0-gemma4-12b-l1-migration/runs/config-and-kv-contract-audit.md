# M02 source/configuration audit — 2026-12-06

## Frozen checkpoint

- Artifact: `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`
- SHA256 verified in this session: `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- Text config: `gemma4_text`, `Gemma4ForCausalLM`, 48 layers, 40 `sliding_attention` + 8 `full_attention`; `attention_k_eq_v=true`; tied embeddings; window 1,024.
- Full attention geometry: 1 KV head × 512; SWA geometry: 8 KV heads × 256. FP8 E5M2 storage with separate K and V buffers gives Full = 1×512×1 B×2×8 = **8,192 B/token**, and SWA = 8×256×1 B×2×40 = **163,840 B/token**. This matches the T020 geometry and historical pool-allocation logs. `attention_k_eq_v` shares the learned projection weights on Full layers; it does not alias the runtime K/V cache buffers.
- Historical T020 report says 8,192 B Full and 163,840 B SWA and uses capped per-cell capacities; its runner `run_official_cell.sh` explicitly permits capacity to shrink and disables HiCache. It is useful as compute evidence but is not equivalent to frozen M02 production capacity. Do not adopt its per-cell pool sizes as production requirements.

## v1.0 source contracts observed

- `python/sglang/srt/models/gemma4_causal.py`: `Gemma4ForCausalLM._get_k_eq_v_layers()` selects only `full_attention` layers when configured; `load_weights()` duplicates a full-attention K checkpoint tensor into both fused K and V shards. SWA layers continue to have independent K/V weights.
- `python/sglang/srt/configs/model_config.py:get_hybrid_layer_ids()` already recognizes Gemma4 architectures and splits by `layer_types`.
- `python/sglang/srt/mem_cache/kv_cache_configurator.py:_build_hybrid_swa_kv_pool()` constructs `SWAKVPool` with those per-layer IDs, full/SWA capacities and configured dtype. `python/sglang/srt/mem_cache/swa_memory_pool.py:SWAKVPool` owns separate Full and SWA sub-pools and routes global layer IDs; it does not establish K/V aliasing based on `attention_k_eq_v`.
- `T020` launcher evidence: `--max-total-tokens` set per cell, `--kv-cache-dtype fp8_e5m2`, triton attention, full decode graph, chunked prefill; `SGLANG_GGUF_HUMMING=1`, `SGLANG_FA2_RAGGED_EXTEND=1`, 128 MiB prefix budget. Hierarchical cache omitted. `T020` report explicitly documents reduced pools (e.g. serving Full 131,072 vs production 1,146,880), so comparisons must retain this caveat.
- The source checkout is v1.0-based, but this audit did not load weights, allocate pools, or execute kernels. No model/GPU inference has been run in this session.

## Current disposition

The distinction is established: Full-layer K/V *weights* are shared, but cache storage retains separate K and V buffers. The old T020 source launch proves L1-only, reduced-capacity compute measurements and is not the frozen production service acceptance; the accepted production record specifies Full=1,146,880 and SWA=40,960 (40,993 allocated after page alignment), FP8 E5M2. Continue tracing any other migration-specific owner/lifecycle semantics against exact source before modifying v1.0 `SWAKVPool`. No GPU operation was launched; lock probe was non-blocking and released immediately.
