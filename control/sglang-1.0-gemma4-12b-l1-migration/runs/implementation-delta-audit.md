# M02 source delta and route decision — 2026-12-09

## Active decision
Restore the production Q4_0 GGUF compute route on SGLang v1.0.0. The official W4A16 CT comparison is closed as reference-only. Do not gate Humming or Q6_K migration on full native MMQ/MMVQ correctness certification. Preserve current v1.0 Gemma4 architecture, map, and established QKV evidence; no wholesale decoder replacement or broad historical revert.

## Current implementation and next work
- `python/sglang/srt/layers/quantization/gguf_humming.py` already has chunked Q4_0 decode/convert, ordered fused shard placement, lazy Humming meta preparation/transform/forward dispatch, and original qweight release. `SGLANG_GGUF_HUMMING=1` activates it; diagnostic wrappers set it to zero. First establish conversion parity, then enable in real serving.
- Tied Q6_K LM head currently uses chunked dequant+BF16 GEMM at batch 16–64; v1.0 does not yet have old T020.2 fused kernel. Integrate the legacy fused path narrowly behind that existing GGUF matmul seam, retaining chunked fallback and packed tied embedding storage. No whole-vocabulary resident BF16 expansion.
- Current base GGUF Gemma4 mapping is substantially the migrated map; 667-tensor coverage and Layer0 QKV data already exist. Do not repeat map work.
- Keep T016/T020 historical logs as prior-version evidence only. Current v1.0 GGUF acceptance still requires actual runs.

## Humming uint4 packing contract (measured)
Installed Humming 0.1.18 implementation was examined and GPU-tested on SM86 using `ops.pack_weight`, `ops.unpack_weight`, and `humming.utils.weight.dequantize_weight(..., dtypes.uint4, packed=True)` with schema implicit zero-point behavior. Raw symbols `q∈[0,15]` pack/unpack unchanged and schema-decode as `q-8` exactly (max error 0). Passing `q-8` before pack causes modulo-16 encoding, then schema subtracts 8 again; result is shifted by +8 (max error 8). Therefore current `values - 8` conversion is wrong and must be changed to pack raw symbols. Result: `runs/packing-contract-result.json`; reproducible script `runs/packing-contract-check.py`.

The next required proof is the actual checkpoint Q4_0 block decoder/scale parity. Its initial attempt imported SGLang before providing the explicit SM86 library and therefore failed at AOT kernel import; no model or correctness conclusion. A matching build exists at `/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so`; validate that binary, select it through `SGLANG_KERNEL_COMMON_OPS_PATH`, and run bounded GPU checks under the designated lock.

## CTA2
Do not force two CTAs for the M=32 bucket on the first correctness run. Use Humming 0.1.18 default heuristic. After correctness, compare with legacy `_fits_two_ctas` guard or an equivalent measured shared-memory fit constraint before enabling CTA2.

## Prior findings superseded for execution ordering
- Historical generic v1.0 feature audit listed Humming, Q6_K, FA2 and SWA adaptations as unverified. Humming integration now exists in the branch; the correction is validation and arithmetic fix, not re-implementation.
- Earlier recommendation to hold GGUF user-facing acceptance until extensive native kernel/full-layer RCA is superseded by the user's explicit instruction to restore the original production path and proceed with Humming/Q6_K now.
