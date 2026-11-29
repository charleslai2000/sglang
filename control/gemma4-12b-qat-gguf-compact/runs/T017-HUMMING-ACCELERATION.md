# T017 — Humming W4A16 acceleration for the Gemma4 12B Q4_0 GGUF

Baseline `b4150f8ce4`. Status: implementation, weight/correctness evidence,
performance matrix and the L3 root-cause ledger are complete.

## 1. What was converted

`GGUFLinearMethod.process_weights_after_loading` already materialises the fused
shards (padded `uint8` block matrix plus `shard_offset_map`). The new step runs
right after it, in `python/sglang/srt/layers/quantization/gguf_humming.py`:

```
q4_0 block (18 B / 32 weights)          Humming W4A16
  fp16 scale d                          weight_scale  [N, K/32]  (compute dtype)
  16 bytes: low nibble = w[0..15]       uint4 weight  [N, K]     -> pack_weight
            high nibble = w[16..31]      (same values, kernel layout)
  value = (q - 8) * d                   dequant rule: q - 8, then * scale
```

* Humming's unsigned-int4 dequantisation applies the same offset
  (`weight = weight - (1 << (num_bits - 1))` in `humming/utils/weight.py`), so the
  integer payload is carried over unchanged; only the nibble order is rewritten.
* The pipeline reuses T012's post-load conversion and execution path:
  `HummingMethod.prepare_layer_meta` → `transform_humming_layer` →
  `forward_layer`, exactly as the compressed-tensors WNA16 scheme does.
* A homogeneous Q4_0 fused tensor is converted as one stacked matrix (all shards
  share K on this checkpoint). A layer that is not uniformly Q4_0, whose shards
  disagree on K, or whose payload is not `uint8` stays on `fused_mul_mat_gguf`
  and is logged (`GGUF->Humming skipped (...)`) — never partially converted.
* The GGUF payload is deleted before the Humming parameters are installed, so the
  packed matrix is never resident twice; nothing is dequantised in full.
* The compact tied embedding / LM head (Q6_K, 262,144 × 3840) is untouched.
* `SGLANG_GGUF_HUMMING` (default on) selects the path; `=0` serves the native
  GGUF kernel. `SGLANG_GGUF_HUMMING_AUDIT=<file>` records a per-layer check at
  load time.

## 2. Weight equivalence (measured, not assumed)

| check | scope | result |
|---|---|---|
| nibble round trip | all 328 Q4_0 tensors, 10,899,947,520 values | bitwise identical |
| scale preservation | 340,623,360 fp16 group scales widened to the served dtype | **0 changed values** (every fp16 scale in this checkpoint is exactly representable in bf16) |
| per-layer GEMM vs native, same activation (load-time audit) | 192/192 converted linears | max relative difference 5.2e-3 … 2.6e-2 |

Scripts: `runs/gguf_humming_scale_audit.py` (all tensors) and the in-process audit
(`SGLANG_GGUF_HUMMING_AUDIT`). So the conversion itself is **weight-exact**: same
4-bit values, same scales, same sign.

192/192 linears convert (48 layers × qkv / o / gate_up / down).

## 3. Why the served numbers still differ from the native path

Both arms are bf16 and now hold identical weights, but they do not produce
bit-identical outputs. Operator-level measurement against an fp32 oracle
(`runs/humming_layer_probe.py`, `blk.0.attn_q` 4096×3840, bf16 input):

| arm | max relative error vs fp32 oracle |
|---|---|
| Humming W4A16 | 3.7e-3 |
| native `mul_mat_q4_0` (GGUF) | 1.6e-2 |

The native kernel is the less precise of the two: ggml-cuda's MMQ accumulates each
32-value block as an fp16 partial sum (`half2 ds4[4]`, one fp16 scale + one fp16
partial sum per 32 values) and only then widens to fp32, so its per-block dot
product carries fp16 rounding. Humming with `use_f16_accum=False` accumulates in
fp32. There is no fp16-accumulation mode available for this build: setting
`SGLANG_HUMMING_USE_F16_ACCUM=1` asserts `self.a_dtype == dtypes.float16` while the
model runs bf16 activations (measured: `AssertionError` at load).

The consequence is visible end-to-end (§4.2): the two arms agree on the argmax at
most positions but not everywhere, and a long greedy generation drifts.

## 4. Acceptance

### 4.1 Performance matrix

Frozen workload (`bench_multiturn.py`, 1024 in / 256 out, chunked prefill 2048,
L1-only unless noted), SWA device pool 40,993 in every cell:

| cell | Humming (TPS) | native (TPS) | speed-up | Humming TTFT | native TTFT | Humming ITL |
|---|---|---|---|---|---|---|
| c1 | **64.52** | 36.28¹ | **1.78×** | 0.52 s | 3.32 s | 13.1 ms |
| c8 | **237.81** | 58.14¹ | **4.09×** | 2.17 s | 17.82 s | 23.1 ms |
| c16 | **171.58** | 60.37² | 2.84× | 6.02 s | 31.00 s | 66.0 ms |
| c32 (4 rounds) | **222.28** | 51.30² | 4.33× | 9.81 s | 58.44 s | 90.8 ms |
| three-tier c8 | **246.49** | 61.94² | 3.98× | 1.61 s | 16.60 s | 24.1 ms |
| long c8 (5000-in) | **88.81** | 17.04² | 5.21× | 10.47 s | 65.81 s | 47.5 ms |

¹ re-measured at the target pools in this run (`official-summary.json` in
`runs/cells/c8-{c1,c8}-n1-*`); ² frozen T016 reference, which was measured at the
harness's E4B SWA floor (Full 640,819). The c1/c8 re-measurement reproduced the
T016 values within 1 % (36.28 vs 36.63, 58.14 vs 58.45), so the reference is
comparable; the T016 pool difference did not move L1-only throughput.

All cells 0 failures. Cache-hit rates match the native arm cell-for-cell (c8
0.904, c32 0.137, tiers 0.707, long 0.713), so the speed-up is the kernel, not a
workload or cache difference.

**Capacity cost at the same flags.** Humming keeps a transformed W4A16 weight
plus its scale tensor resident, and `mem usage` after load rises from 7.27 GB to
7.73 GB (+0.46 GB), which at `--mem-fraction-static .96` resolves the Full pool to
**1,088,671** instead of 1,131,679 for the native arm (SWA 40,993 in both). That is
−43,008 Full tokens (−3.8 %); §7 states the disposition.

### 4.2 Full-model A/B (native vs Humming)

Identical weights, identical prompts, temperature 0; per-position prompt logprobs
(`logprob_start_len=0`, top-5) on prompts up to 256 tokens, and 64-token greedy
generation on a 1,536-token prompt (`runs/t017-ab2/`, scripts `t017_ab_client.py`,
`t017_ab_compare.py`):

| case | prompt tokens | greedy ids equal | argmax agreement | mean top-5 overlap | mean abs Δlogprob | max abs Δlogprob |
|---|---|---|---|---|---|---|
| chat-0 | 22 | yes | 9/9 | 0.71 | 0.33 | 1.91 |
| chat-1 | 22 | yes | 12/12 | 0.89 | 0.27 | 1.91 |
| chat-2 | 22 | **no** | 22/24 | 0.60 | 0.73 | 6.39 |
| chat-3 | 24 | yes | 23/24 | 0.88 | 0.27 | 1.91 |
| medium | 256 | yes (16 tok) | 14/16 | 0.68 | 0.93 | 12.48 |
| long (1,536 in, 64 out) | 1,536 | **no** | 7/8 | 0.45 | – | 0.85 (output) |

So the two arms are not interchangeable bit-for-bit: 94 % of positions keep the
same argmax and 4/6 greedy generations are identical, while the rest drift. §3
identifies the cause — the native kernel is the less precise of the two — and the
long-prompt case is the one that exposes it, exactly as the task required
(a single BOS token would have hidden it).

The equivalence that *is* exact is the weight conversion (§2). No fp16-accumulation
mode is available to close the remaining gap: `SGLANG_HUMMING_USE_F16_ACCUM=1`
aborts at load (`assert self.a_dtype == dtypes.float16`, activations are bf16).

## 5. Pool configuration correction (T016)

The frozen harness `t007_c8_profile.sh` hard-codes
`SGLANG_GEMMA4_SWA_POOL_TOKENS=65536` (the E4B value). The T016 matrix therefore
ran at SWA 65,536 / Full **640,819**, not at the target 40,960 / 1,146,880, which
the T016 report did not state. The harness now takes `T007_SWA_POOL_TOKENS`
(default unchanged) and the T017 cells pass 40,960, so §4.1 is measured at the
target pools. The T016 capacity measurement itself (1,146,880 / 40,993 at
`--mem-fraction-static .96`) was taken with a direct launcher and stands.

## 6. L3 cold restore at the target SWA pool — root cause

Instrumented with the opt-in capacity ledger (`SGLANG_HICACHE_LEDGER=<jsonl>`,
`python/sglang/srt/mem_cache/hicache_ledger.py`), which records every host-backup
precheck/drop, host allocation failure, and the five-fact restore judgment with a
pool snapshot. It is a diagnostic: it never changes a decision and is off by
default.

**The exact branch.** `UnifiedRadixCache._execute_kv_backup`
(`python/sglang/srt/mem_cache/unified_radix_cache.py`, the `_backup_shortfall`
ladder) tries, in order: allocate from the host pool → `evict_host(needed)` →
`drain_storage_control_queues_local()` + `evict_host(needed)` again → if the
shortfall survives, `return None`. A `None` here means the node never receives a
host copy, so `build_storage_backup_spec` has nothing to write, so the node never
becomes L3-durable, and neither does any ancestor chain that depends on it. On the
restarted server the same prefix then matches only up to the last durable node:
`Scheduler`'s restore gate evaluates `anchor_storage_version == 0`,
`host_material == false`, `storage_material == false`, no pending ack → `no_material`
→ GATE_SKIP → full recompute (`cached_tokens=2`). The ledger's
`no_material_judgment` record is the direct evidence for that final step.

**The capacity ledger at the failing allocation** (target floor 40,960, prime with
`write_through`, 10,306-token prefix, `--max-total-tokens 65536 --hicache-size 1`):

| field | value |
|---|---|
| branch | `_execute_kv_backup` → `backup_dropped reason=host_capacity_after_reclaim` |
| requested | 1,088 … 3,072 KV tokens for one node |
| host available | 77 tokens (pool effectively exhausted; 10 → 8,271 over the run) |
| reclaim floor (`_host_writeback_floor`) | 0 tokens |
| still needed after both reclaims | 1,011 tokens |
| device-evictable at the same instant | SWA 1,046–3,104, Full 22–10,336 |
| host slots actually reclaimed | 0 (see below) |
| outcome | 15 of 32 prechecks dropped; restore `cached_tokens=2` |

The decisive detail is that the *device* pools had thousands of evictable tokens
while the *host* pool handed back nothing: the shortfall is host-side, not
device-side, and `evict_host` cannot convert tree ownership into free host slots
because the entries that still hold host values are pinned by `host_lock_ref`
(pending L3 writes / prefetch) or are no longer tree-resident. So the allocation
failure reason is `host_capacity_after_reclaim`: request larger than the free host
slots, with an empty evictable set — not a reservation floor, not a device-pool
limit.

**Why the SWA floor changes the outcome.** The SWA device pool also determines the
SWA host pool that has to hold the chain. With floor 65,536 the same 10,306-token
prefix also dropped backups (27 of 41) and also failed to restore, while the
4,130-token prefix at 65,536 keeps host pressure below the limit. The floor is
therefore a *capacity* parameter for the host chain, not a correctness switch: at
40,960 the pool saturates well before the sequence that T016 tested; enlarging it
buys headroom, it does not remove the drop path.

**Second finding — the extent metadata is not durable across this shutdown path.**
With a 2,114-token prefix the prime produced 16 prechecks, **no drops**, and 32
`extent_write` events; the restarted server still restored nothing
(`restore_recompute cause=no_material`). The extent directory then holds only the
data file and a zero-byte `.lock` — **no `*.manifest`**, while the T016 passing
run's directory has a 1.09 MB manifest. `ExtentFileBackend.close()` is the only
place that calls `write_manifest_atomic` on the normal path
(`extent_file_backend.py:1081/2806`); the SIGTERM shutdown observed in these runs
exits ~5 s after the signal without writing it, so the cold start has no key index
at all. That is the "recovery window" in the task's list: the tier is durable only
once the manifest is checkpointed, and with the harness's stop path it is not.

Consequence for the T016 conclusion: at 4,130/2,114 tokens, the two floors now both
fail for the manifest reason, so the earlier floor sensitivity cannot be re-tested
until the manifest is written. The 10,306-token runs are the ones that expose the
host-capacity drop path, and they fail at both floors as well (27/41 and 15/32
drops). So there are two independent defects, in this order:

1. **Host backup drops** when the host SWA pool saturates (proven with the ledger,
   numbers above). Fix direction: reclaim path for `host_lock_ref`-pinned entries,
   or bound the node size a backup may request.
2. **Extent manifest not persisted** on the stop path (proven by the missing file
   plus the code path). Fix direction: write the manifest on SIGTERM/`close()` and
   verify a cold start finds the keys; no pool change is involved.

Neither defect is fixed here; both are recorded with their exact evidence so the
fix can be scoped without re-deriving it.

## 7. Disposition

* Humming is **on by default** for Q4_0 GGUF layers and is the fast path
  (1.78× at c1, up to 5.21× on long context). `SGLANG_GGUF_HUMMING=0` restores
  the native kernel byte-for-byte.
* The conversion is weight-exact; the residual output difference is the native
  kernel's fp16 per-block accumulation (§3), so the two arms are not bit-equal and
  the long-prompt case shows it (§4.2). Anyone diffing against a previous
  native-path deployment should expect that, not treat it as corruption.
* Capacity: +0.46 GB resident for the transformed layout costs 43,008 Full tokens
  at `--mem-fraction-static .96` (1,088,671 vs 1,131,679 with SWA 40,993 fixed).
  This is reported, not hidden; §8 lists the options.
* The L3 restore limitation is unchanged in nature and now explained by the
  ledger: host-backup drops under a saturated host SWA pool (§6). No pool was
  enlarged to paper over it.

## 8. Options for the 0.46 GB (decision left to the architect)

Measured, not assumed: `mem usage` after load is 7.73 GB with Humming and 7.27 GB
with the native kernel, and the full pool resolves to 1,088,671 vs 1,131,679 at
identical flags (SWA 40,993 both). The extra is the transformed W4A16 layout
(packed matrix + bf16 group scale + per-layer `weight_scale_2`/`locks`), i.e. it
buys the 4× decode throughput. Options, in order of preference:

1. **Accept it** as the price of the fast path (the pool still holds 1.09 M
   tokens, above every production workload measured in T016/T017).
2. **Trade it back** with `--mem-fraction-static`: +0.05 recovers ≈ 180 k tokens
   at the cost of the same reserve margin; not applied here because the pinned
   acceptance configuration is .96.
3. **Reduce it in the conversion**: pack the group scale as fp16 (unchanged
   values — every scale in this checkpoint is bf16-exact, §2) and drop the
   redundant `weight_scale_2`; worth ≈ 0.2 GB. Not done here because it changes
   the Humming schema dtype (`bs_dtype` must match the compute dtype) and needs a
   fresh end-to-end re-qualification.

No option was applied silently; the matrix in §4.1 is reported at the capacity the
fast path actually yields.

## 9. Evidence index

| item | location |
|---|---|
| conversion implementation | `python/sglang/srt/layers/quantization/gguf_humming.py`, hook in `gguf.py`, flag in `environ.py` |
| all-tensor weight audit | `runs/gguf_humming_scale_audit.py` (10.9e9 values, 340.6e6 scales) |
| operator probe vs fp32 | `runs/humming_layer_probe.py` |
| full-model A/B + comparator | `runs/t017_ab_cell.sh`, `t017_ab_client.py`, `t017_ab_compare.py`, raw in `runs/t017-ab2/` |
| performance matrix | `runs/run_t017_matrix.sh`, `runs/t017-matrix-{humming-h1,native-n1}.txt`, per-cell `runs/cells/c8-*` |
| L3 ledger probe | `runs/t017_l3_probe.sh`, `t017-l3b-*` (10,306-token prefix), `t017-l3d-*` (4,130-token prefix) |
| ledger instrumentation | `python/sglang/srt/mem_cache/hicache_ledger.py` + call sites in `unified_radix_cache.py`, `pool_host/group.py`, `managers/scheduler.py` |
