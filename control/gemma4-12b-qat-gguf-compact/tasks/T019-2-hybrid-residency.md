# T019.2 — Hybrid KV residency and recovery

Baseline `e9cffd6131`. Frozen: SWA 40,960, Full pool, all compute optimisations. Forbidden:
enlarging SWA, sweeping capacity ratios, modifying compute kernels, rebuilding the cache
framework. Report: `runs/T019.2-HYBRID-RESIDENCY.md`.

| # | item | state |
|---|---|---|
| 1 | audit #34653 out-of-window slot freeing; reuse existing mechanisms | **DONE** — mechanism present and default-on (`SGLANG_OPT_UNIFIED_CACHE_FREE_OUT_OF_WINDOW_SLOTS=True`, insert path `unified_radix_cache.py:3586`, decode eviction every 128 steps); no port, no change |
| 2 | host SWA backup failure: `host_lock_ref` vs IO lifecycle, release completed locks, reclaim inactive windows with an L3 copy | **DONE (code+tests)** — root cause: backed-up nodes that still own their device window are never inserted into the host LRU, so `drive_host_eviction` cannot see them; new `SWAComponent._reclaim_host_duplicates` + `swa_host_duplicates` index; probe shows 0 drops vs T017's 15 |
| 3 | Extent manifest written on normal exit; `backend.close()`; index readable after restart | **DONE (code+tests+service)** — 30 s WAL checkpoint by default, `close_storage_backend()` on release; probe manifest 1,481,276 B / 7,432 entries, parsed after restart |
| 4 | L2 restore + cross-process L3 cold restore at target SWA capacity; Full/SWA contents, numerics | **DONE (accepted)** — r3m/r3n/r3p drained completely (10,306/10,306 Full, 1,024/1,024 final SWA) and restored cold; all 10,306 stored Full pages byte-identical across three independent prime processes; D→H copy and H→D load byte-exact for every page including the final one (g4/g5); like-for-like continuation `max|Δ| = 0.0` (`d1` N=1, `c1` N≥8); prefix-tail bitwise equal; greedy ids equal; defect reproduces identically without a storage backend (a4), exonerating L3. The apparent trailing-position residual is **mixed chunk-shape numerics**: the device and restored 1-token recomputes write **bitwise identical** Full K/V (m2/m3: 10,397 vs 15,657, 10,398 vs 15,658), so the restored context is bitwise equivalent to the device context; only *which computation* the tree binds differs (prime chunk slot vs recompute slot), which crosses one `fp8_e5m2` quantisation bin on ~80 % of Full-V elements. N=0 probe arms are therefore reported as mixed-shape numerics, never as a correctness gate. |
| 5 | paired L1 / L1+L2 / L1+L2+L3 on C-8 40×20 and T010 long | **DONE** — six cells at the frozen production argv (SWA 40,960, Full 1,146,880, HiCache 8 GiB, write_back, chunked prefill 2,048), sequential with a per-cell lock and a fresh extent dir, only the tier varying; **every cell completed 100 % of requests with 0 failures**. C-8 40×20 (800/800): l1 46.83, l2 50.15 (+7.1 %), l3 **63.85 TPS (+36.4 %)** with hit 3.5→7.4→42.5 % and extend forward 4,120→3,828→2,585 s. Long context (96 clients × 31.3K tokens, 480/480): l1 36.05, l2 38.22 (+6.0 %), l3 **33.01 (−8.4 %)** — L3 forward time equals L2 (3,177.5 vs 3,175.8 s) yet wall clock rises 508 s because 14,453 extent writes (122.9 GB) buy only 86,536 prefetched tokens at a ~1.75× L1+L2 working set; duty falls to 85.3 %. T010's 96×6 shape (36.5K) does not fit the 12B 32,767 context, so the adapter keeps T010's working set at 5 rounds and refuses any round count that would not fit. Comparators: `analyze_tier_cells.py` (fail-closed) and `analyze_tier_counters.py`. Closing the long-context L3 gap needs a durable-token backup gate or a slower-backup policy, i.e. changes to the frozen production config, which this task forbids. |

## Resolved / open

- **Item 4 resolved.** The earlier "restore-completeness defect" framing was wrong and is superseded. The final
  prompt position is genuinely outside the promoted span (63 of 64 pages, `promotion_transfer n=10304` against
  `cached_tokens=10306`), but that corrupts nothing: it only decides that the next request binds the KV the pass
  recomputed with a 1-token extend instead of the KV the prime produced with a 64-token chunk. `run-l2-reqkv-m2`
  and `run-l2-reqkv-m3` show those two recomputes — device-resident and restored-context — write **bitwise
  identical** Full K and V (slots 10,397 vs 15,657 and 10,398 vs 15,658), so the restored context is bitwise
  equivalent to the device context. The scored difference is the mixed chunk shape interacting with `fp8_e5m2`.
  Every like-for-like comparison is exact (`d1` N=1 → 0.0; `c1` N≥8 → 0.0), and the N=0 arms are reported as a
  mixed-shape numerics comparison, never a gate.
- **Item 5 done.** All six cells completed with zero failures. L3 is worth +36.4 % on the C-8 shape and −8.4 % on
  the saturated long-context shape, where its write volume (122.9 GB for 86,536 prefetched tokens) exceeds what the
  forward saving is worth. The bench harness scores throughput, not logprobs, so served-token quality rests on item
  4's like-for-like probe family; no cell altered pools, memory fraction, chunk size or workload.
- **Not claimed.** Today's L1-only C-8 baseline (46.83 TPS) sits below T019.1's 50.60 at `a08a8afd60` with the same
  argv; all six cells share one build (`c2d287d7b7`), so the tier deltas stand but absolute L1 numbers are not
  comparable across builds.
