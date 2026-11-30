# Plan — Gemma4 12B QAT Q4_0 compact deployment

## Established

- E4B stage frozen: tag `gemma4-e4b-3090-optimized-v1.0` → commit `483fa08483`, remote branch
  `origin/3090-24g-hicache` at the same commit, working tree clean. E4B is not re-certified here.
- Target checkpoint fetched to `/data/sglang-hicache/gemma4-12b/model/`
  (`google/gemma-4-12B-it-qat-q4_0-gguf`, architecture `gemma4`, Q4_0, 6.5 GiB main file plus a
  separate 0.16 GiB mmproj, so the text weights are in the main file).
- This fork already carries what the task needs at the framework level:
  `gemma4_causal.py` / `gemma4_unified.py`, `GGUFLinearMethod` + `GGUFEmbeddingMethod`
  (`Q4_0` is in `STANDARD_QUANT_TYPES`), GGUF→HF name maps with a hand-authored builder hook
  (`model_loader/gguf_name_maps.py`), native GGUF config/tokenizer builders
  (`utils/hf_transformers/gguf_native.py`), Humming post-load conversion (T012),
  FA2 ragged extend with bounded sub-batch (T013/T015), three-tier HiCache with Full/SWA pools.
- Installed `transformers` knows `gemma4` (`Gemma4TextConfig`, `model_type="gemma4_text"`), and
  `gguf` knows `MODEL_ARCH.GEMMA4`; transformers' GGUF conversion lists `gemma4` as supported.

## Frontier

1. Load and serve the 12B GGUF at all, with the exact 12B geometry (8 Full + 40 SWA layers),
   before any optimisation. Decisive unknowns: whether transformers' GGUF→config conversion
   yields a text-core config for a text-only gemma4 GGUF, and whether the GGUF tensor names map
   onto `Gemma4ForCausalLM`'s parameter names (Full-layer K/V sharing, tied lm_head, no PLE).
2. Then: Humming equivalence for Q4_0 (nibble order, FP16 scale, signed semantics) against an
   FP32 oracle; fall back to the native GGUF path with recorded evidence if not equivalent.
3. Then: KV/pool sizing to Full 1 146 880 + SWA 40 960 within a 15 GiB KV budget, decode graph
   b32, three-tier HiCache with a 12B namespace.
4. Then: correctness (logits/greedy vs llama.cpp and oracle), CUPTI/nsys telemetry, and the
   performance matrix.

## Active tasks

- `tasks/T016-12b-qat-q4-gguf-deployment.md` — ACTIVE (historical task record; delivered through T018.3).
- `tasks/T019-1-l1-cache-reuse.md` — DONE.
- `tasks/T019-2-hybrid-residency.md` — DONE (items 1–5); report
  `runs/T019.2-HYBRID-RESIDENCY.md`.

## T019.1 established

On baseline `a08a8afd60`, the fixed 32×4 c32 load has a token-trie oracle of 58.70 % reusable
prompt tokens and realised only 16.92 % at SWA=40,960 (249.33 TPS). A controlled SWA sweep on the
same load — 40,960 / 45,056 / 57,344 / 65,536 / 73,728 / 81,920 — gives 249.33 / 280.71 / 338.02 /
366.05 / 412.96 / **446.07** TPS and 16.92 / 19.84 / 37.98 / 44.30 / 53.40 / **58.70 %** hits: at
81,920 the oracle is reached exactly, extend falls 98.94 → 44.48 s, decode stays ~28.3 s, and Full
falls 1,119,135 → 300,595 tokens. All six cells 128/128, zero failures.

The acceptance workloads show the trade is not free. Complete SWA=81,920 cells: original 40×20 C-8
**55.62 TPS** (800/800, 6.56 % hits vs 90.39 % oracle, 9,115,818 Full tokens evicted) and hot c32
32×20 **59.89 TPS** (640/640, 14.59 % vs 90.39 %, 6,861,145 evicted). Complete SWA=40,960 C-8:
**50.60 TPS** (800/800, 1.10 % hits, SWA pool exhausted at 98 free tokens, only 226,852 Full
evictions). The 40-client C-8 fails on opposite sides of the same 22.6 GB budget, which the
SWA:Full cost ratio explains: 163,840 B vs 8,192 B per cached token, so 40 clients × (live window +
tail) = 81,920 SWA tokens = 13.4 GB before weights and Full. The short c32 objective (400–500 TPS)
is met; a global pool change is not justified and production stays at 40,960.

PR audit: #26907 eviction-suffix retention is absent (`evict_component` frees the whole SWA node) and
#27210's arbitrary-endpoint lock split is absent (`acquire_component_lock` increments whole-node
refs before checking the window bound); fresh-leaf window splitting exists but is not a general
guarantee. No mechanism was ported because the capacity sweep closes the c32 gap and neither PR is
shown to change the memory trade. One superseded C-8 attempt (655/800, 3,000 s wrapper timeout) is
retained as evidence only.

## T019.2 established

Baseline `e9cffd6131`, SWA frozen at 40,960 with the production Full capacity. The two defects that
blocked the L2/L3 route are fixed and verified: host SWA backups were dropped because a node holding
both its device window and a host copy never entered the host LRU (`swa_host_duplicates` +
`SWAComponent._reclaim_host_duplicates`, 0 drops vs T017's 15), and the extent manifest only appeared
after a 1 GiB WAL checkpoint that real cells never reached (30 s time-based checkpoint plus
`close_storage_backend()`; 1,481,276 B / 7,432 entries parsed after restart).

Restore is accepted. Cold L3 restore with complete manifest coverage (r3m: 10,306/10,306 Full,
1,024/1,024 final SWA) matches the device cell bitwise on the promoted span and on the SWA side; the
device→host copy and host→device load are byte-exact for every page; and the last residual — one
trailing prompt position — is not a defect at all. The promotion covers 63 of the 64 pages the next
request matches, which only decides *which computation* the tree binds: the device cell keeps the
prime's 64-token-chunk slot while the restored cell binds the slot a 1-token recompute wrote, and the
completion-time dump shows those two recomputes (device-resident and restored-context) write **bitwise
identical** Full K/V. Under `fp8_e5m2` the differing kernel shape crosses one quantisation bin, which
is the 1.65–3.06 nats the early probes scored. Every like-for-like comparison is exact (`max|Δ| = 0.0`).

Paired tiers (frozen argv, 0 failures everywhere): C-8 40×20 l1 46.83 / l2 50.15 (+7.1 %) /
l3 **63.85 TPS (+36.4 %)** with hit 3.5→7.4→42.5 %; long context 96 × 31.3K l1 36.05 / l2 38.22
(+6.0 %) / l3 **33.01 (−8.4 %)**, where L3's forward time equals L2's and 14,453 extent writes
(122.9 GB) buy 86,536 prefetched tokens at a working set ~1.75× L1+L2, so wall clock rises 508 s.

## Next action

T019.1 and T019.2 are closed; production pool stays at 40,960 and the L2/L3 route is unblocked. The
open work is on the L3 *policy*, not the mechanism: at saturated long-context occupancy the write-back
store rewrites histories it never gets back inside a run, so a durable-token backup gate (the
`is_l3_durable`/hash-anchor gate kept provisional during T019.2) or a slower-backup policy for
saturated runs is the next thing to evaluate — both are production-configuration changes and need
their own task. The 24 GB L1 re-split remains rejected for 32–40 long-context clients.
