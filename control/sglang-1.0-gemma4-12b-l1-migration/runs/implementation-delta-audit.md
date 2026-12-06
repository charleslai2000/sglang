# M02 missing-feature / source-delta audit — 2026-12-06

## Already present on v1.0 target (do not port twice)

- Gemma4 layer config and `layer_types` splitting, and `attention_k_eq_v` projection-weight sharing on Full-attention layers, are present.
- `gemma4_text` GGUF map and coverage gate are already on this branch (`f304967cf7` plus follow-ups); the five existing unittest methods passed on the frozen 667-tensor artifact.
- The production acceptance target is Full=1,146,880 and SWA=40,960 (allocated 40,993 after page alignment), FP8 E5M2. T016 logs separately report K/V buffer sizes of 4.38 GB each on Full and 3.13 GB each on SWA. Thus Full K/V *weights* are shared for the relevant projections, but runtime cache K and V remain separately allocated/owned.

## Frozen checkpoint KV sharing disposition

The frozen checkpoint config at `/data/sglang-hicache/gemma4-12b/model/config.json` explicitly sets `num_kv_shared_layers: 0` (verified 2026-12-06 08:37 UTC); its layer types contain 40 `sliding_attention` and 8 `full_attention`. Adopt the official v1.0 Full/SWA independent pools, with no old cross-layer owner aliasing. Full K/V projection *weights* remain shared by `attention_k_eq_v=true`; runtime K/V cache storage remains distinct. Do not add old owner aliasing for this checkpoint. The pool capacity and dtype targets remain Full=1,146,880; SWA=40,960 (40,993 page aligned); FP8 E5M2.

The audit's earlier hypothesis of a missing v1 Full owner-sharing contract is superseded by this explicit frozen config and user direction. Per-layer physical owner geometry/capacity must be verified in runtime logs during actual initialization; no source blocker remains on cross-layer aliasing.

## Missing accepted paths and narrow adaptations

1. **Q4_0 Humming W4A16**: target `GGUFLinearMethod.process_weights_after_loading()` validates qtype/pads merged shards; `.apply()` always goes through native `fused_mul_mat_gguf`. Historical adaptation has `gguf_humming.py` plus these seams. Port only conversion and apply dispatch, preserve native fallback per unsupported shard/layer, keep Humming imports lazy. Add canonical `SGLANG_GGUF_HUMMING` in `Envs` per `env-var-conventions` (frozen production has it enabled). Humming's existing W4A16 schema helper in `humming.py` is a candidate for bit-transform+repack: inspect exact scale handling before adapting. Need unit/synthetic coverage, real checkpoint GPU oracle and CUDA Graph capture/replay.
2. **Humming CTA2**: independently trace the installed Humming API and accepted `SGLANG_HUMMING_DECODE_TUNING=cta2` hook. It is a compute selector, not GGUF mapping.
3. **Tied Q6_K head optimization**: target `GGUFEmbeddingMethod.embedding()` always uses `apply_gguf_embedding()`. Accepted T018.2 path is chunked Q6_K dequant + BF16 GEMM (8,192 rows, M=16..64); T020.2 fused Q6_K head is also an accepted production optimization. Neither exists in target `gguf.py`. Inspect both accepted paths and their exact qualification evidence before choosing integration order; preserve native fallback and independent GGML oracle.
4. **FA2 BF16 ragged extend**: target Triton attention has no flag/adapter. Historical implementation is opt-in, Full-only, BF16, with one plan per forward and bounded prefix workspace. Inspect installed FlashInfer 0.7.4 API and historical blockers/fallback, adapt narrowly and keep Triton authoritative. Do not infer native FP8 FA2 support.
5. **SWA pool floor/capacity**: target `HybridSWAPoolConfigurator` derives SWA from `swa_full_tokens_ratio` and has no historical Gemma floor env. v1.0 already has `SWARequestCapPoolConfigurator`, only applicable when radix is disabled; this is not an equivalent solution. Determine exact required owner geometry and capacity math before adding any model-specific override. Must preserve 1,146,880 Full and 40,960 SWA without hidden reduction.

## Not yet verified

No model load, pool allocation, inference, graph capture/replay, targeted quality fixture or performance workload has run on v1.0. The official lock `/tmp/f1-r16b-gpu-exclusive.lock` is currently held (file mtime 2026-12-05 16:59 UTC), although RTX 3090 reports 1 MiB used / 0% utilization and no serving process/ports are visible; ownership cannot be conclusively determined from this session, so do not remove it or launch competing GPU work. A bounded, lock-aware loader/inference wrapper is `runs/run-v1-load.sh`. The direct test-file invocation for the map suite completed without output; a module-style unittest invocation failed because `test.registered` is not importable. Historical acceptance is reference evidence, not a v1.0 pass. Next: get the designated lock through its owning run/session; continue CPU-only Q4_0 source adaptation and unit tests meanwhile.
