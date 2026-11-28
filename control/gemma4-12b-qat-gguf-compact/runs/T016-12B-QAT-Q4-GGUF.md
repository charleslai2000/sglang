# T016 — Gemma4 12B QAT Q4_0 GGUF on one RTX 3090

Status: in progress (acceptance matrix running). Everything below is measured on
the host that served the E4B stage, from this fork and this checkpoint.

## 1. Target and configuration

| item | target | configured |
|---|---|---|
| checkpoint | `google/gemma-4-12B-it-qat-q4_0-gguf` | `gemma-4-12b-it-qat-q4_0.gguf`, 6,975,879,296 B, sha256 `93567e57…8a538b` |
| Full KV pool | 1,146,880 tokens | 1,146,880 (measured, `#tokens: 1146880`) |
| SWA KV pool | 40,960 tokens | 40,993 (40,960 + page alignment) |
| KV budget | 15 GiB | Full 4.38 + 4.38 GB, SWA 3.13 + 3.13 GB = 15.02 GB |
| KV dtype | FP8 E5M2 | `--kv-cache-dtype fp8_e5m2` |
| max running requests | 32 | 32 |
| decode CUDA graph | b32 | captured bs 1,2,4,8,12,16,24,32 in 6.0 s / 0.14 GB |
| attention backend | triton | triton (the only Gemma4 backend on this fork) |
| weights | Humming W4A16 preferred | native GGUF Q4_0 kernels (+ equivalence proof, §6) |
| HiCache | complete three-tier, own namespace | L1+L2 exercised; L3 write proven, L3 cold restore open (§5) |

Launch argv: `runs/argv-12b.txt` (the accepted E4B three-tier argv, re-pointed at
the 12B checkpoint, context 32k, `--max-total-tokens 1146880`,
`--mem-fraction-static .96`). `SGLANG_GEMMA4_SWA_POOL_TOKENS=40960` fixes the SWA
pool floor.

Two configuration facts that the 12B forces:

* **Prefill CUDA graph stays disabled.** Enabling it makes the breakable-capture
  path abort with `markCaptureEnd called with no captures in progress`; the GGUF
  packed embedding allocates inside capture. The target only asks for the decode
  graph, which captures and replays correctly (§3).
* **Chunked prefill is 2048, not 4096.** The LM head is tied to a 262,144-entry
  Q6_K table, so one prefill chunk materialises `chunk × 262144` logits: 2.1 GB at
  4096 and 1.07 GB at 2048. With the target pools at mem-fraction .96 the free
  reserve is ~0.7 GB, and a 4096-token chunk over-commits it (measured: c8 OOM,
  `Tried to allocate 240.00 MiB ... 200.50 MiB free`). 2048 keeps the pools at
  target and removes the OOM.

## 2. Correctness

| check | method | result |
|---|---|---|
| weight identity | byte compare of every GGUF tensor against the module parameters (`runs/verify_weights.py`) | 434/666 tensors byte-identical; the remaining 232 are the fused `qkv_proj` / `gate_up_proj` views, which the fused oracle covers instead |
| dequantisation | independent FP32 oracle over q/k/v/o, gate_up, down, embedding lookup and the tied head (`runs/oracle_check.py`) | all pass, max relative error 2.6e-3 … 2.0e-2 |
| full-stack numerics | served model's first generated token for `input_ids=[2]` vs the FP32 CPU reference forward (`runs/ref_forward.py`) | both **236778** |
| end-to-end | chat-templated greedy prompts | "The capital of France is **Paris**.", Jupiter, "1 + 1 = 2", coherent prose |
| llama.cpp reference | `llama.cpp` built from source, same checkpoint, `Q4_0` ftype, greedy | coherent continuation of the same prompt; llama.cpp's own template drives it into the `thought` channel, the HF template used here emits an empty thought channel (no-think), which is why the surface text differs. Numeric authority is the FP32 oracle and the shared first token above. |
| decode graph parity | 4 greedy chat probes, graph on vs `--disable-cuda-graph` | identical text, all four |

The GGUF plumbing that made this possible (commit `9d9188f1f3`): a hand-written
`gemma4_text` tensor-name map plus coverage validator (666 mapped, 1 skipped
`rope_freqs`), `attn_v` omitted on full-attention layers (`attention_k_eq_v`),
`layer_output_scale` → `layer_scalar`, and a quantised token embedding that keeps
the Q6_K table packed instead of expanding 262,144 × 3840 to bf16 (+1.2 GB).

## 3. Capacity and graphs (measured)

```
Full KV Cache is allocated. dtype: torch.float8_e5m2, #tokens: 1146880, K 4.38 GB, V 4.38 GB
SWA  KV Cache is allocated. dtype: torch.float8_e5m2, #tokens: 40993,  K 3.13 GB, V 3.13 GB
Capture target decode CUDA graph end. bs=[1,2,4,8,12,16,24,32] elapsed=6.00 s mem=0.14 GB
max_total_num_tokens=1146880 ... available_gpu_mem=0.73 GB
```

Weights 7.27 GB (packed embedding), KV 15.02 GB, graph pool 0.14 GB.

Stress: 32 concurrent independent 30,720-token requests → 32/32 served, 512
completion tokens, 90.6 s wall, peak 23.8 GiB. A 30,720-token single request also
completes (long-context path, §4).

## 4. Performance matrix

(filled from `runs/matrix-*.md` once the acceptance run completes)

## 5. HiCache

(filled: L1/L2 behaviour in cells, L3 write evidence, L3 cold-restore status)

## 6. Humming W4A16 for Q4_0

Q4_0 and Humming's integer W4A16 are the same arithmetic up to packing:

* llama.cpp stores, per 32-weight block, one fp16 scale `d` and 16 bytes whose low
  nibbles are weights 0…15 and high nibbles weights 16…31; the value is `(q-8)·d`.
* Humming's `dequantize_weight` treats an **unsigned** 4-bit weight with no zero
  point as `q - 8` (`python -c` on the installed package:
  `weight = weight - (1 << (num_bits - 1))`), then multiplies by the group scale.

So the schema is `b_dtype=uint4, weight_scale_group_size=32,
weight_scale_type=group, bs_dtype=float16, has_zero_point=False` and the only work
is a nibble de-interleave plus a re-pack — no requantisation, no scale change, no
extra tensor. `runs/q4_0_humming_equiv.py` proves it on real checkpoint tensors
(§6.1).

## 7. Limitations / open items
