# T016 — Gemma4 12B QAT Q4_0 GGUF on one RTX 3090

Status: acceptance run complete for the listed items; the open items are named in §7.
Everything below is measured on the host that served the E4B stage, from this fork and
this checkpoint. Raw cells and artefacts live under
`/data/sglang-hicache/gemma4-12b/runs/`; the scripts that produced them are in this
directory.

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

Frozen harness `bench_multiturn.py` (ShareGPT, poisson, 1024 in / 256 out, seed 42),
L1-only unless stated, `SGLANG_GEMMA4_SWA_POOL_TOKENS=40960`, chunked prefill 2048.

| cell | rounds | requests | TPS | TTFT s | TPOT ms | latency s | in tok/s | cache hit | failures |
|---|---|---|---|---|---|---|---|---|---|
| c1 | 20 | 20/20 | 36.63 | 3.31 | 13.9 | 6.8 | 1,887 | 0.904 | 0 |
| c8 | 20 | 160/160 | 58.45 | 17.64 | 66.1 | 34.5 | 3,010 | 0.904 | 0 |
| c16 | 20 | 320/320 | 60.37 | 31.00 | 140.6 | 66.9 | 3,109 | 0.904 | 0 |
| c32 | 4 | 128/128 | 51.30 | 58.44 | 388.9 | 157.6 | 590 | 0.440 | 0 |
| three-tier c8 | 6 | 48/48 | 61.94 | 16.60 | 62.7 | 32.6 | 1,022 | 0.707 | 0 |
| long-context c8 (5000 in) | 6 | 48/48 | 17.04 | 65.81 | 211.1 | 119.6 | 1,207 | 0.713 | 0 |

Reading: throughput saturates at batch 8 — the decode step streams the whole 6.5 GB
of Q4_0 weights once per token regardless of batch, so `b ≥ 8` adds almost nothing
(60.37 TPS at c16 vs 58.45 at c8). The 262,144-entry tied LM head makes each prefill
chunk logits-dominated, so prefill is charged per chunk (`#new-token: 2048`,
~5.5 s/request at 2048 tokens).

### 4.1 GPU kernel mix (nsys, 60 s window inside a c8 run)

`nsys stats --report cuda_gpu_kern_sum` over a 60 s steady-state window of an L1-only
c8 run (cell `cells/nsys-c8-w1`, 64/64 requests, profiled TPS 61.06 so it is not used
as an acceptance number). 99.8 % of the window is attributed across 56 kernels:

| kernel | share | time | calls | avg |
|---|---|---|---|---|
| `mul_mat_q4_0<BFloat16>` (GGUF W4A16 GEMM) | **87.0 %** | 49.29 s | 175,315 | 281 µs |
| `_fwd_kernel` (Triton extend attention) | 3.9 % | 2.21 s | 469 | 4.7 ms |
| `_fwd_grouped_kernel_stage1` (decode attention) | 2.8 % | 1.59 s | 24,576 | 65 µs |
| `mul_mat_q6_K<BFloat16>` (tied head / embedding) | 2.8 % | 1.57 s | 514 | 3.1 ms |
| `quantize_q8_1` (GGUF activation quantisation) | 1.1 % | 0.61 s | 175,836 | 3.5 µs |
| everything else (cat, RMSNorm, act_and_mul, stage2, …) | ≤ 0.4 % each | | | |

This is the inverse of the E4B profile (37.9 % GEMM / 48.6 % attention): for the 12B
the whole performance question is one kernel. 175,315 calls in 60 s with a 35 µs
median is the decode path (48 layers × 2 GEMMs × ~1,800 steps), which is why the
Humming question in §6 matters more here than it did on E4B.

Method note: the c32 cell cannot use the frozen 20 rounds inside a bounded window
(640 requests × (1024 prefill + 256 decode) at ~60 TPS ≈ 2.5 h); an earlier
20-round attempt was cut by the harness's outer timeout with the service still
healthy at 10 % of the rounds (`#running-req 24`, no errors). The c32, three-tier and
long-context cells therefore run with reduced rounds, and the reported number is the
steady-state official TPS.

## 5. HiCache

Namespace: the 12B keeps its own extent directory (the
`hicache.*-gemma4-12b-model-gemma-4-12b-it-qat-q4_0.gguf-kv-owner-v1` file family),
never the E4B one.

| tier | evidence | result |
|---|---|---|
| L1 device | repeated 20 k-token request in the priming process | `second_pass_cached=10305/10306` |
| L2 host | three-tier cells, `cache_hit_rate` from the harness | 0.707 (c8, 6 rounds) |
| L3 write | `evt=extent_write component=kv\|swa …` with the expected per-key geometry (8,192 B for the 8 full layers, 163,840 B for the 40 SWA layers) | 222–592 MB per priming run |
| L3 cold restore | second process, empty device and host tiers, same extent dir, identical prompt | **`cached_tokens=4129` of 4130**, `restore_disposition=1`, `extent_read=5` |

The deciding knob is the **device SWA pool floor**, and it is now isolated: three
runs with identical argv (`--max-total-tokens 65536 --hicache-size 1`, same extent
dir, same 4,130-token prompt) differ only in `SGLANG_GEMMA4_SWA_POOL_TOKENS`:

| SWA floor | host pools | cold restore |
|---|---|---|
| 65,536 | 5,813 tokens each | `cached_tokens=4129/4130`, `extent_read=5` |
| 40,960 | 33,082 / 22,761 tokens | no restore (`cached_tokens=2`) |
| derived (~41 k, unset) | same | no restore |

(`--hicache-size` differs between the first two rows and changes nothing; the
40,960 row with `--hicache-size 1` still fails.) Without the larger floor the node's
backup chain never becomes durable and the cold process falls back:

```
[P2A] evt=restore_recompute cause=no_material final_storage_survivability=host
[P2A] evt=restore_disposition disposition=RECOMPUTE …
```

Every failed variant is preserved under `runs/restore-*` with its own extent and
server log. The mechanism itself is healthy on this build: the same procedure run
against the E4B checkpoint in the same session restores 10,304 tokens with
`disposition=RESTORE requested=10304 granted=10304 reason=full` and `extent_read=11`
on both attention arms, so the earlier 12B failures were configuration, not a broken
tier.

Capacity consequence: the target SWA pool (40,960) is exactly the configuration that
does **not** complete an L3 restore on this checkpoint, while the E4B stage's 65,536
does. Raising the floor to 65,536 costs 24,576 SWA tokens ≈ 503 MB of KV, which would
have to be taken from the Full pool (~61 k tokens) or from the 15 GiB KV budget — a
trade this milestone does not make silently. The target pools are reported exactly as
measured (Full 1,146,880 / SWA 40,993) with the L3 gap stated.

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

### 6.1 Executed proof

`runs/q4_0_humming_equiv.py` reads the real Q4_0 blocks out of the checkpoint, builds
the Humming inputs (raw nibbles as `uint4`, fp16 group-32 scales, no zero point) and
dequantises through `humming.utils.weight.dequantize_weight` on the GPU, comparing
against the llama.cpp rule in FP32:

```
blk.0.attn_q.weight      [3840, 4096]  bitwise_equal=True  max_abs_diff=0.0
blk.5.attn_k.weight      [3840,  512]  bitwise_equal=True  max_abs_diff=0.0
blk.5.attn_q.weight      [3840, 8192]  bitwise_equal=True  max_abs_diff=0.0
blk.0.ffn_gate.weight    [3840,15360]  bitwise_equal=True  max_abs_diff=0.0
blk.0.ffn_down.weight    [15360,3840]  bitwise_equal=True  max_abs_diff=0.0
blk.47.attn_output.weight[8192, 3840]  bitwise_equal=True  max_abs_diff=0.0
blk.47.ffn_down.weight   [15360,3840]  bitwise_equal=True  max_abs_diff=0.0
EQUIVALENT
```

### 6.2 What is not done

The GEMM is still the native GGUF Q4_0 kernel. Switching to Humming needs a load-time
repack (nibble de-interleave plus `humming.ops.pack_weight`), a `HummingLinearMethod`
hook in `GGUFLinearMethod.apply` for the fused shards, and a logits/A-B parity pass —
the same shape of change T012 made for compressed-tensors, gated behind its own env
flag so the E4B path stays untouched. The measurement above removes the format
question from that work; the integration itself is open. Perf context for why it is
worth doing: `mul_mat_q4_0` alone is 87.0 % of GPU kernel time (§4.1) and decode is
weight-bandwidth-bound at 36.6 TPS single stream / 60 TPS saturated, i.e. the kernel,
not the scheduler, is the limit.

## 7. Limitations / open items

1. **Humming W4A16 is proven equivalent but not enabled** (§6.2). The target lists
   Humming as preferred; this milestone delivers the equivalence proof and keeps the
   native GGUF GEMM.
2. **L3 cold restore is not available at the target SWA pool.** It works at
   `SGLANG_GEMMA4_SWA_POOL_TOKENS=65536` (the E4B value) and not at 40,960 or the
   derived ~41 k floor (§5). Either the target SWA pool or the L3 requirement has to
   move; the deeper fix is in how the SWA backup chain completes.
3. **Restore is validated in the deterministic two-process shape** (65,536-token full
   pool, 1 GiB host pool), not at production pools — the same limitation the E4B stage
   had.
4. **c32 / three-tier / long-context cells use reduced rounds** (4 / 6 / 6) because a
   20-round c32 cell needs ≈2.5 h at this throughput; the frozen 20-round default is
   kept for c1/c8/c16.
5. **llama.cpp agreement is qualitative.** Its own chat template drives this
   checkpoint into the `thought` channel, while the HF template used here emits an
   empty thought channel, so the surface text differs by design. Numeric authority is
   the FP32 oracle and the shared first token (236778).
6. **Prefill CUDA graphs stay disabled** (breakable capture assert-fails on the GGUF
   packed embedding); the decode graph b32 is captured and replays identically.
7. **Chunked prefill is 2048**, not the E4B 4096, because a 262,144-entry tied head
   makes each chunk logits-dominated. Prefill throughput follows from this.
8. **Text core only.** The multimodal `Gemma4UnifiedForConditionalGeneration` config is
   kept as `config.unified.json`; the served config is a text-only
   `Gemma4ForCausalLM`. The vision tower is not loaded or validated.
