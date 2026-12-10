# M03 L1+L2/no-L3 baseline — 2026-12-10

## Run identity
- Run: `l2-baseline-20261210T053000Z/`; branch HEAD at launch: `ff87daea71edf27712913d4d548c1d922b07ce42`.
- Checkpoint: official Q4_0 GGUF at `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`.
- Frozen compute: Humming + fused Q6_K head, FP8 E5M2, CTA2, Full decode Graph, chunked prefill 2,048, SWA 40,960. L2: write_through, 2 GiB host pool, L3 absent.
- Actual device pool for this bounded probe: Full 65,536, SWA 40,960. Probe target 10,306; four distinct fillers × 16,384 = 65,536, total working set 75,842 > Full device pool. `server_info`: `hicache_storage_backend=null`, `hicache_write_policy=write_through`, `hicache_size=2`, `kv_cache_dtype=fp8_e5m2`.
- Runner status: `L2_PROBE_FAILED` (probe itself returned exit 2 after writing `l2.json`). The service process group was stopped; port 30596 is closed, GPU returned to 1 MiB / 0%, exclusive lock free.

## Evidence
- Full-device reference: the 10,306-token target was primed and a 64-token continuation scored while device-resident; cached prefix was 10,306. Repeating the device comparison before pressure matched exactly (`device_after_recompute.equal_to_device=true`).
- Pressure: four unrelated 16,384-token prompts were accepted; after them, target continuation again reported 10,306 cached tokens. The host-resident route was reproducible across two restored requests, but was **not** bitwise correct against the device reference.
- Restored-vs-device comparison: 64 scored positions; 63 differing log-probabilities; max absolute delta 3.49261754 nats; top-5 rows differ; greedy outputs differ. First restore and immediate repeat are identical to each other, so the divergence persists, not a one-request race.
- L2 logprob probe report: `l2-baseline-20261210T053000Z/l2.json`; request-level log and all service logs are preserved beside it.
- The scored results superficially resemble the old T019.2 symptom, but later inspection shows the test ordering can itself change cache residency. They do **not** establish that a Host→Device restore happened or that current v1 shares the historical root cause. No implementation changes have been made to cache source.

## Interpretation / gate
The no-L3 service was active, but a parameter error made the configured Host capacity far below the intended 2 GiB: `--hicache-size` is a byte count, not a GiB value. The first corrected probe therefore still did not force a Host restore; after pressure the target returned only one cached token and no cache-tier attribution was requested. Its score mismatch is not evidence about H→D data correctness. The runner was changed to `--hicache-ratio 2`, but startup then failed because the SWA Host pool requested 13.42 GB with only 8.65 GB available; no requests ran. A bounded smaller ratio is needed to fit host memory while still retaining the 10,306-token target. The runner requests cached-token tier details. M03 correctness remains **unresolved / failed closed** until a subsequent run demonstrates a Host-origin hit and exactness. Do not proceed to paired performance cells or claim Host restore correctness. Preserve the M02 model-quality caveat; this is a separate cache-lifecycle gate.

## Source audit snapshot
Current upstream v1 contains the modern unified tree/controller, Full duplicate tracking (but wired only for write_back), SWA's separate host LRU/eviction path, H->D pending-id and host-lock protection, transactional rollback for multi-pool host allocation, plus queued transfer ownership/cancellation. Compared with historical r60/r61 source, confirmed absences at this HEAD include write_through Full duplicate reclaim with prefix-closed bottom-up release, the demand-driven 64-pass reclaim (current walk is only two passes and does not enforce subtree-leaf eligibility), write_back backup shortfall recomputation/floor-aware precheck and deferred write-through ACK redrain, and operation-owned host-reclaim anchor pins. The historical independent-SWA sanity allowance should be checked against current unified Full/SWA sanity before source changes; current SWA has independent LRU behavior but that is not sufficient proof for every restore lifecycle. Exact code migration remains gated on diagnosis and focused tests.

## Attempts
- `l2-baseline-20261210T000000Z/`: service initialization succeeded but probe exited before sending requests because the copied helper path was wrong; fixed in commit `ff87daea71`.
- `l2-baseline-20261210T040000Z/`: same local probe-import failure on the in-flight earlier runner version; no client requests were issued. Both failed attempts and logs retained.
