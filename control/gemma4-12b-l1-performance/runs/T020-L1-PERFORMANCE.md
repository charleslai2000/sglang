# T020 — L1-only compute performance, Gemma4 12B QAT Q4_0 GGUF on one RTX 3090

Status: **complete for the measured matrix**; the V100 source handover is blocked
(§7) and is the only unfinished deliverable.

Scope of this Goal: measure and decompose **real decode compute** with the
hierarchical cache fully off. L2 (host/HiCache) and L3 (extent storage) are
disabled in every cell here — `--enable-hierarchical-cache` is not passed and no
storage backend is configured. The production accuracy contract, the workload
shapes and every compute optimisation already merged (Humming W4A16, FP8 E5M2 KV,
decode CUDA graph, chunked prefill, chunked LM head, FA2 ragged extend) are kept
unchanged.

What this Goal explicitly does **not** do: study eviction, extent, WAL or
persistence (T019 line, paused), invent algorithms or kernels, or rebuild the
cache framework.

---

## 0. Identity and configuration

| item | value |
|---|---|
| repo / branch | `sglang-hicache` @ `3090-24g-hicache`, base commit `70347b7922` |
| model | `gemma-4-12b-it-qat-q4_0.gguf` (weight sha `93567e57…`), tied Q6_K head |
| GPU | 1× RTX 3090 24 GiB, exclusive lock `/tmp/f1-r16b-gpu-exclusive.lock` |
| geometry | 48 layers = 40 sliding (`head_dim` 256, 8 KV heads, window 1,024) + 8 full (`head_dim` 512, 1 KV head), `attention_k_eq_v` ⇒ K only |
| KV bytes/token | full **8,192 B**, SWA window **163,840 B** (20×) |
| attention | `--attention-backend triton`, decode graph `full`, `--cuda-graph-max-bs-decode 32`, prefill graph disabled |
| quantisation | `SGLANG_GGUF_HUMMING=1` (W4A16), `--kv-cache-dtype fp8_e5m2` |
| prefill | `SGLANG_FA2_RAGGED_EXTEND=1`, `SGLANG_T011_BF16_PREFIX_BUDGET_MB=128`, chunked |
| L2 / L3 | **off** — proven per cell by `Host: 0` cached tokens in the client cache report and by the absence of any HiCache/host-tier counter |
| harness | official `python -m sglang.benchmark.one_batch_server` and `python -m sglang.benchmark.serving` |

Runner: `runs/run_official_cell.sh` (one cell, `flock`-guarded, own nsys session,
port from argv), matrices `run_matrix{2,3}.sh`, aggregation `summarize.py`,
per-step decomposition `analyze_nsys.py`. Raw artefacts live in
`/data/sglang-hicache/gemma4-12b/runs/t020/<cell>/`.

### Capacity is a free variable in this Goal

The production launcher pins a 1,146,880-token Full pool because the three-tier
cache needed that capacity. With L1 only, each cell pins only what the cell's
worst-case residency requires, so VRAM is traded away wherever the measured
workload does not need it:

| cell | pinned full | derived full | pinned SWA | chunk | KV pool | note |
|---|---|---|---|---|---|---|
| dec1k / dec1k-shared | 65,536 | 65,536 | 40,960 | 512 | 6.75 GB | 32×1,024 + 128 out |
| dec8k | 294,912 | 294,912 | 51,200 | 512 | 10.06 GB | 32×8,192 + out |
| dec16k | 557,056 | 557,056 | 51,200 | 512 | 12.06 GB | 32×16,384 + out |
| dec30k / dec30k-shared | 999,424 | **976,940** (clamped) | 45,056 | **256** | 14.33 GB | needs 964,096 → 12,844 tokens of slack |
| serv64 / serv1k | 131,072 | 131,072 | 40,960 | 2,048 | 7.26 GB | production pin is 1,146,880 ⇒ **8.4 GB released** |

The serving cells show the trade directly: 1,146,880 → 131,072 Full tokens frees
≈8.4 GB of VRAM and costs nothing measurable in decode compute, because the
workload never holds more than 32 × 1,024 live tokens.

The 30K cells are the one place where the trade runs the other way. Decoding
b32 at 30K **requires** 32 × 30,000 + outputs = 964,096 Full tokens (7.9 GB), and
that plus the SWA pool (7.4 GB at chunk 256, 8.05 GB at chunk 512) plus 7.3 GB of
weights does not fit at chunk 512. Chunk 256 is therefore the only feasible
geometry at 30K, and it is what the reported 30K prefill throughput reflects.

---

## 1. Decode: `bench_one_batch`, b32, 1K / 8K / 16K / 30K

Every row is one server lifetime, 32 concurrent requests, 128 output tokens,
`--dataset-name random` (32 distinct contexts), no shared prompt. `decode
ms/step = (latency − last_ttft) / 127` — the official harness's own end-to-end
numbers, no replay.

| cell | prompt tok | prefill s | prefill tok/s | decode ms/step | output tok/s | total tok/s |
|---|---|---|---|---|---|---|
| b32 / 1K | 1,024 | 9.33 | 3,514 | **27.20** | 1,185.9 | 2,884.8 |
| b32 / 8K | 8,192 | 89.48 | 2,930 | **30.64** | 1,052.5 | 2,851.3 |
| b32 / 16K | 16,384 | 186.82 | 2,806 | **34.30** | 940.3 | 2,763.9 |
| b32 / 30K | 30,000 | 684.42 | 1,403 | **40.80** | 790.6 | 1,398.1 |

Sensitivity to prompt sharing (same cell, all 32 requests carry the identical
prompt, so the prefix cache serves 32 copies of one KV context):

| cell | prefill s | decode ms/step | output tok/s | vs distinct |
|---|---|---|---|---|
| b32 / 1K shared | 0.81 | **24.80** | 1,300.6 | **+9.7 %** |
| b32 / 30K shared | 20.57 | **35.96** | 897.0 | **+13.5 %** |

Distinct contexts are the honest production shape and are what §4 decomposes;
the shared variant quantifies how much of decode is L2-locality-limited.

Reproducibility: the 8K/16K/30K cells were run twice in separate server
lifetimes — decode 1,058/1,052, 949/940, 795/791 tok/s (≤0.9 % spread).

---

## 2. Service: `bench_serving`, c32, 320 requests, all-hot cache

`--dataset-name custom` with 320 byte-identical prompts per cell (character-level
binary search guarantees **exactly** 64 and 1,024 tokens, fixture sha256
recorded), `--request-rate inf`, `--max-concurrency 32`, 256 output tokens,
`--cache-report`, single continuous run, no multi-turn history.

| cell | output tok/s | peak | TTFT mean ms | TPOT mean ms | E2E mean s | cache hit (device / host) |
|---|---|---|---|---|---|---|
| c32 / 64→256, 320 req | **1,432.0** | 1,631 | 374.3 | 20.93 | 5.71 | **100 % / 0 %** |
| c32 / 1,024→256, 320 req | **1,182.9** | 1,311 | 404.6 | 25.52 | 6.91 | **100 % / 0 %** |

Concurrency measured 31.94 in both cells; 320/320 requests succeeded; total
throughput 1,790 / 5,915 tok/s including the (fully cached) prefill. The `Host:
0 %` line is the in-band proof that no L2 tier participated: every cached token
came from the device radix cache.

The two service cells bracket the batch cells: 20.93 ms/step at 64-token context
(almost no attention work) and 25.52 ms/step at ~1.1K live context, versus the
27.20 ms/step of the 1K batch cell whose prompts are *distinct*.

---

## 3. Forward decomposition — native CUDA-graph time

Method: nsys collects the whole measured window (collection opens before the
client starts); `analyze_nsys.py` exports the report to SQLite, joins
`CUPTI_ACTIVITY_KIND_KERNEL` against `StringIds`, drops everything before the
first decode-attention kernel, and classifies by **launch geometry**, never by
name guessing. The geometry audit for every cell is identical and self-checking:

* SWA decode attention `_fwd_grouped_kernel_stage1`, grid (32, 8, 8): 5,120
  launches = 40 per step (40 sliding layers), 141–190 µs each (the low end is the
  shared-prompt cell, where the window pages hit in L2)
* full decode attention, same kernel, grid (32, 1, 8): 1,024 launches = 8 per step
  (8 full layers), 75 µs at 1K rising to 1.56 ms at 30K
* `_fwd_kernel_stage2` (the split-K reduce): 48 per step; launch ratio exactly
  5.0 between the two attention families in every cell

These are the timed kernels inside the captured `cudaGraphLaunch`, so the numbers
below are native graph time, not NCU replay and not wall-clock estimates.

Per decode step (ms), b32:

| cell | Humming | LM head | SWA attn | Full attn | attn reduce | norm | other | rope | act | KV store | **sum** | measured |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1K | 10.35 | 6.26 | 7.53 | 0.60 | 0.40 | 0.74 | 0.66 | 0.12 | 0.16 | 0.08 | **26.91** | 27.20 |
| 8K | 10.54 | 6.31 | 7.60 | 3.55 | 0.41 | 0.75 | 0.68 | 0.13 | 0.16 | 0.09 | **30.21** | 30.64 |
| 16K | 10.54 | 6.31 | 7.61 | 6.90 | 0.41 | 0.75 | 0.69 | 0.13 | 0.17 | 0.09 | **33.60** | 34.30 |
| 30K | 10.43 | 6.30 | 7.58 | 12.44 | 0.40 | 0.74 | 0.70 | 0.13 | 0.16 | 0.08 | **38.97** | 40.80 |
| 30K shared | 9.97 | 6.23 | 5.63 | 10.31 | 0.38 | 0.70 | 0.66 | 0.12 | 0.16 | 0.08 | **34.23** | 35.96 |

Shares at each context, in the five buckets the task asked for:

| context | Humming | Full attn | SWA attn | LM head | other (norm/reduce/rope/act/store) |
|---|---|---|---|---|---|
| 1K | 38.5 % | 2.2 % | 28.0 % | 23.3 % | 8.0 % |
| 8K | 34.9 % | 11.7 % | 25.2 % | 20.9 % | 7.3 % |
| 16K | 31.4 % | 20.6 % | 22.7 % | 18.8 % | 6.5 % |
| 30K | **26.8 %** | **31.9 %** | 19.5 % | 16.2 % | 5.6 % |

### What the decomposition says

**1. Humming W4A16 is a flat 10.4 ms/step and is DRAM-resident-bound.** It does
not vary with context (10.35 → 10.43 across 1K → 30K) and varies by only 4 % with
batch locality, i.e. it streams the 4-bit weight set once per step regardless of
the work per row. ~6.1 GB of GEMM weights in 10.4 ms ≈ 600 GB/s sustained. The
only levers left are fewer bytes or fewer bytes re-read; changing the math
backend cannot help a stream that is already at two thirds of peak bandwidth.

**2. LM head is not bandwidth-bound: 825 MB in 6.30 ms = 131 GB/s, 16 % of peak.**
It is issue/shape-bound at 32 rows and is the one place where real headroom
exists in bandwidth terms. The T018.2 chunked dequant+bf16 path (default-on for
this head) already took it from 13.06 → 6.13 ms; this measurement independently
reproduces 6.30 ms in-application.

**3. Attention overtakes the GEMM at long context.** Full attention scales
exactly linearly — 0.60 / 3.55 / 6.90 / 12.44 ms for 1K / 8K / 16K / 30K, which
is 447 / 605 / 622 / 632 GB/s on the K-only read volume (32 × ctx × 512 × 2 B ×
8 layers; the 1K point is lower because each kernel is only 75 µs long). SWA
attention is context-independent at 7.58 ms (5.37 GB of window reads per step =
708 GB/s). At 30K the two attention families are 51 % of the step and the GEMM
family is 27 %.

**4. Everything else is noise.** All remaining kernels — 241 RMSNorm launches,
48 rope, 48 act-and-mul, 48 KV stores, split-K reduce — total 1.9 ms/step
(≤8 %) and none of them individually exceeds 0.75 ms.

**5. Page sharing is worth 10–14 % at decode time.** With one shared prompt the
SWA window read collapses 7.58 → 5.63 ms (−26 %) and full attention 12.44 → 10.31
(−17 %): the same physical pages are read by 32 rows and hit in L2. This is a
locality effect, not a kernel effect, and it is why the distinct-context cells
must be the reported baseline.

### Consequence for a kernel port (the architect's question)

Every attention bucket is already at 590–710 GB/s of a ~830–900 GB/s device. The
measured headroom in attention is **bytes, not FLOPs**: a TileLang port of the
decode attention kernels wins only if it reads fewer bytes (tighter KV
quantisation, better page sharing, fewer split-K passes) or overlaps better — it
will not win by using tensor cores. T018.1 already established that the
tensor-core-free SWA decode path has no net gain (233.98/234.81 vs 237.81 TPS
baseline, 1.02–1.19× in-model), which is consistent with this bandwidth picture.

---

## 4. Execution-path defect found and fixed (the only one proven in this Goal)

**`bench_serving` materialised the whole GGUF checkpoint on the host.** `--model`
doubles as the model label for the `sglang` backend, so a GGUF deployment
naturally passes the `.gguf` file; `run_benchmark` then calls
`check_chat_template(model)` → `AutoTokenizer.from_pretrained(<file>.gguf)`, which
reads and expands the checkpoint in host RAM.

Measured, before the fix (`runs/probe_serving_oom.sh`, 64 requests, RSS sampled
every 2 s):

```
02:57:58  504 MiB      02:58:14  6,438 MiB
02:58:04  763 MiB      02:58:22 15,504 MiB
02:58:08  901 MiB      02:58:28 19,901 MiB   → SIGKILL (rc=137)
```

~1 GB/s, killed before the first request was ever sent; `client.log` stops at
`Server ready in 0.0s`. This is exactly why the first serving cells of the matrix
died with `rc=4 / client_exit=137` while `dmesg` reported
`Out of memory: Killed process … anon-rss:18913312kB`.

Fix (`python/sglang/benchmark/serving.py`): a `.gguf` path is a checkpoint, not a
tokenizer, and carries no chat template of its own — return `False` without
touching `AutoTokenizer`. Four unit tests in
`test/registered/bench_fn/test_bench_serving_gguf_model_arg.py` assert the
tokenizer is never consulted for `.gguf` (case-insensitive, dotted directories)
and is still consulted for ordinary paths; 4/4 pass. After the fix the identical
command line completes 320 requests (`rc=0`, §2).

Other defects encountered were in my own harness, not the product, and are fixed
in-tree: nsys session-name collisions (unique per-cell session + `nsys shutdown`
first), traces that contained no kernels because collection started mid-replay
(collection now opens before the measured window, and the analyser time-filters
from the first decode kernel), HF Hub lookups stalling an offline client
(`HF_HUB_OFFLINE`/`TRANSFORMERS_OFFLINE`), a wrong GGUF filename, and exact-token
fixtures that were off by one to twenty-nine tokens.

No production compute-path defect was proven in this Goal. The one known
deficiency in this area — prefill CUDA graph capture failing on the packed GGUF
embedding (T016) — was already worked around by `--disable-prefill-cuda-graph`
and is still disabled here; fixing it would be a new capability, not a proven
defect in the current path.

---

## 5. Where the remaining time goes, and what that implies

Ranked per-step budget at 30K (40.8 ms): full attention 12.4, Humming 10.4, SWA
attention 7.6, LM head 6.3, reduce 0.4, norm 0.7, everything else 0.9.

1. **KV read volume** dominates at long context and is linear in context for the
   8 full layers. Halving KV bytes (or sharing pages across the batch) is worth
   ~6 ms/step at 30K; nothing in the kernel math changes that.
2. **Weight stream** is the second irreducible cost: 10.4 ms for ~6.1 GB. Only a
   smaller weight format (or a layer-split cache that avoids re-reading) moves it.
3. **LM head** has 5–6× bandwidth headroom and is the only bucket where more
   parallelism (larger row groups, fewer dequant passes) can still pay.
4. Per-layer elementwise kernels are 5 % together; fusing them is a ≤1.9 ms
   prize and would need kernel work the scope forbids.

---

## 6. Capacity/performance summary across the matrix

Output throughput by shape, all measured in one session each on one RTX 3090,
L1 only:

```
1K batched decode (b32)     1,186 tok/s     27.20 ms/step     6.75 GB KV
1K service (c32, hot)       1,183 tok/s     25.52 ms TPOT     1.07 GB KV
8K batched decode (b32)     1,053 tok/s     30.64 ms/step    10.06 GB KV
16K batched decode (b32)      940 tok/s     34.30 ms/step    12.06 GB KV
30K batched decode (b32)      791 tok/s     40.80 ms/step    14.33 GB KV
64-token service (c32, hot) 1,432 tok/s     20.93 ms TPOT     1.07 GB KV
```

---

## 7. V100 E057/E061 source handover — BLOCKED (external resource)

The task asks for the E057/E061 core kernel sources from the V100 host. That host
is unreachable at the network level, verified three ways today:

```
$ ssh gpushare-v100
ssh: connect to host i-1.gpushare.com port 53003: Connection refused   (exit 255)

$ timeout 8 bash -c 'cat < /dev/null > /dev/tcp/122.9.140.87/53003' → Connection refused
$ timeout 8 bash -c 'cat < /dev/null > /dev/tcp/122.9.140.87/22'    → Connection refused
```

`~/.ssh/config` still maps `gpushare-v100 → i-1.gpushare.com:53003` (user `root`,
key `~/.ssh/id_ed25519_gpushare`), and the DNS name resolves to 122.9.140.87, so
the mapping is intact and the endpoint itself is refusing connections.

Local searches found no copy to fall back on: `grep -rl 'E057|E061'` over the
repo, `/home/ubuntu/workspaces` (including the local `sglang-V100` tree, whose
`experiments/` stops at E035) and `/data/sglang-hicache` returned nothing;
`find -iname '*E057*' -o -iname '*E061*'` found only an unrelated HF cache lock
hash.

To retrieve as soon as the host answers:

```bash
ssh gpushare-v100 'ls -d /root/e001/*E057* /root/e001/*E061* 2>/dev/null'
# then tar the kernel sources + build metadata for the architect
```

Nothing about E057/E061 is asserted here beyond the fact that they could not be
fetched; no stand-in sources are presented as if they were those experiments.

---

## 8. Reproduce

```bash
cd control/gemma4-12b-l1-performance/runs
bash run_matrix2.sh            # decode cells, b32, 1K/8K/16K/30K (+ shared 30K)
bash run_matrix3.sh            # c32 service cells, 320 requests each
python summarize.py            # tables in §1–§3 and §6
python analyze_nsys.py <cell>  # per-step decomposition for one cell
```

Artefacts per cell under `/data/sglang-hicache/gemma4-12b/runs/t020/<tag>/`:
`manifest.txt` (identity, pools, chunk, git head), `server.log`, `client.log`,
`one-batch.jsonl` or the serving report, `window.txt`, `nsys-analysis.json`, and
`*.nsys-rep` (large; not committed).
