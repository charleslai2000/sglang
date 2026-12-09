# GGUF eager Humming validation — 2026-12-09

## Executed configuration
- Checkpoint: official Gemma4 12B QAT Q4_0, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- SGLang branch source at run start: pre-milestone HEAD `6baf4bba362be2aaadc6770a1918e2c46fa90d21`, plus then-uncommitted raw-symbol packing correction. Current committed correction: `118332dbfa0c47529abd119b8162eb468662be56`.
- Server: TP1, `SGLANG_GGUF_HUMMING=1`, Humming 0.1.18, FP8 E5M2 KV, `mem_fraction_static=0.96`, max-total 1,146,880, context 32,768, chunked prefill 2,048, Triton attention, full decode CUDA Graph buckets, prefill graph disabled, SWA floor env 40,960. Historical T016 command also specifies chunk size 2048. L3 disabled.
- Because the venv lacks an installed SM86 common_ops binary, selected existing built candidate `/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so` using `SGLANG_KERNEL_COMMON_OPS_PATH`. Import passed. Wrapper owned port 30502 and the GPU lock; completed one one-token diagnostic request and cleaned process, port, GPU and lock.

## Humming conversion/dispatch
- Model loaded as `Gemma4ForCausalLM`; conversion emitted 192 `GGUF Q4_0 converted to Humming W4A16` messages across dense Q4_0 projections, including fused Q/K/V and gate/up shards. Module storage ledger records 192 converted modules and one untouched module (`?`, the embedding/head storage). Existing conversion releases source qweight before replacing it with packed Humming weights and group scales.
- Weight load completed in 109.47s, reports 7.48 GB usage and 15.75 GB available before KV allocation. Decode graphs captured bs 1–32 in 9.25s / 0.10 GB. Humming request completed at `/generate` with finite latency 0.369s. The path is actual Humming execution because conversion is enabled and each converted layer's quant method dispatches to `HummingMethod.forward_layer`; this was a one-token smoke, not correctness validation.
- Numeric encoding proof: synthetic all uint4 symbols passed through Humming 0.1.18 pack/unpack/schema; raw symbol path exactly equals `q-8`, while pre-centering then implicit schema centering introduces +8 error (max 8). On real `blk.0.attn_q.weight`, first row, 30,720 values including scales matched GGML Q4_0 formula elementwise, max abs error 0. Result artifacts `packing-contract-result.json` and `real-q4-humming-block-result.json`.

## Capacity observation (not pass)
- Current v1.0 server allocated FP8 E5M2 Full **1,123,829** and SWA **40,960** tokens. Requested max_total_tokens 1,146,880 was profiled down to 1,123,829 by 23,051 tokens. Full K and V each 4.29 GB; SWA K and V each 3.13 GB; post-pool free memory 0.93 GB and after graph capture about 0.82 GB. T020 Full target therefore fails by 23,051 tokens under this build/config. Need identify memory budget delta and recover without changing target settings or reducing acceptance.

## Correctness status and next work
- The one-token diagnostic input `[818,5279,529,7001,563]` generated ID `236770` (`"1"`), but that is not the requested three-standard-prompt, 32-token test. Do not infer correctness. Runtime tensor dumping was still active for this stale diagnostic wrapper and produced comprehensive captures; these are existing M02 diagnostics, preserved.
- Three standard prompts are available in the W4A16 experimental artifacts. Their token IDs are SGLang tokenizer output, not proven identical to the old llama.cpp GGUF client request IDs; the legacy old client uses `