# Layer-0 QKV capture disposition — 2026-12-08

## Result
Migration remains **BLOCKED / correctness not accepted**. Frozen-config correctness remains previously observed FAIL (`01111111`); this run does not establish its cause.

## Verified evidence
- Corrected the temporary hook import path and QKV module-prefix access. A bounded TP1 real-model run on port 30229 loaded the 7.27 GB model, registered the hook on `model.layers.0.self_attn.qkv_proj`, completed one request, and cleaned up the service/GPU lock.
- The post-load packed Layer-0 Q/K/V shards are each Q4_0, have logical shard order Q/K/V, and their unpadded payload bytes are equal to the matching source GGUF tensors. Oracle: `/data/sglang-hicache/gemma4-12b/runs/layer0-qkv-final-20261208T052832Z/shard-oracle.json`; GGUF SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- A second request with one prompt token completed (output ID 236770). In-model captures report position 0 and shape `[1,3840]` at Layer 0; raw QKV is `[1,8192]`. Post-RoPE Q/K are captured. V is not RoPE-transformed by this model path, so no V post-RoPE tensor exists.

## Limitation / blocker
No valid raw-projection oracle verdict is available. The external `forward_hooks` callback fires during startup eager forwards as well as client forwards, but its API provides only `(module, inputs, output)` and not the `ForwardBatch` request IDs. The temporary adapter's static `active-request.json` allowlist therefore falsely labels startup/warmup activations as the named request. Observed hook input values do not match the model's request-RID-filtered Layer-0 input, so they must not be compared. The earlier large projection errors were invalid due to this mismatching and layout/filename errors; they are explicitly discarded, not defect evidence.

## Required next step
Use an instrumentation seam that has the actual `forward_batch.rids` in the same call as `qkv_proj`, or use the already request-RID-filtered in-model probe to save both `hidden_states` and the exact `qkv` returned by `qkv_proj` with one shared invocation ID. Then compare matching rows against per-shard `gguf.quants.dequantize` FP32 GEMM; only continue downstream if this passes. Do not change production math or reopen optimization/quality/performance acceptance from the present evidence.

## Run state
- First full-history run: `/data/sglang-hicache/gemma4-12b/runs/layer0-qkv-final-20261208T052832Z/`; output ID 202022.
- Single-token run: `/data/sglang-hicache/gemma4-12b/runs/layer0-qkv-single-20261208T055834Z/`; output ID 236770.
- Both services are stopped; no server process/port/GPU allocation remains, and `/tmp/f1-r16b-gpu-exclusive.lock` is free.
- Large tensor artifacts remain outside Git under those run directories. Do not commit them.
