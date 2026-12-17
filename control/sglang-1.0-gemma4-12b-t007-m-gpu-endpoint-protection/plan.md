# T007-M plan

Status: COMPLETE. Native GPU integration, endpoint lifecycle, pressure, reset cleanup, and bounded E/F multi-round GPU validation are complete. This is a controlled concurrent-wave mechanism test, not a 20-round GPU or Poisson/M06 run.

## Verified

- RTX 3090 loaded Gemma4 12B GGUF, FP8 E5M2, Triton, Full decode CUDA Graph, RustUnifiedTreeCore, native Unified Memory, and `joint_lru`. Compliant GPU sizing was arena=15,911,886,848 B plus request table=4,325,508 B, total=15,916,212,356 B under 15,917,293,568 B.
- The default-off endpoint adapter executed real Scheduler Prefill/Decode, finished checkpoints, receipt-backed Full/SWA locks, release, and `/flush_cache`. Its first handoff protected P `[1,1024)` and D `[256,1279)`. A repeated 1,024-token prompt matched only 1,023 tokens and conservatively selected P+D.
- With production chunk=2048, the cold whole-prompt request and warm 1,023-hit/1-token-suffix request differed at all 256 greedy outputs in native Unified OFF, fixed-pool OFF, and adapter ON arms. Cold repeats were identical.
- A one-off shape discriminator (fixed pools, endpoint OFF, diagnostic chunk=1023) made the cold request Prefill as 1,023+1. Its outputs exactly matched the warm request with 1,023 cached + 1 new token (256/256 IDs, zero logprob delta). This supports batch-shape numerical variation as the observed cause; no KV-path corruption or top-2-logit analysis is established. Diagnostic config is not the frozen acceptance config.
- Adapter-ON real GPU three-round chains completed for E and F. E fixed simulated-history prompts matched Full/joint 1,024 then 2,304 and selected P. F substituted actual model outputs into subsequent prompts, matched 1,279 then 2,559 and selected D both times. The handoff log reports SWA protected=1,278 during receipt exchange; this includes the request lock before row release, so it is a transition total, not a post-release steady-state measurement. E/F three-round outputs are mechanism evidence, not 20-round correctness acceptance.
- Final short pressure run: E and F each completed the first 80 frozen requests in two concurrent 40-client waves. E used fixed simulated history; F used actual prior GPU outputs. Both real GPU runs exercised native joint eviction. E had three Scheduler retractions and three same-RID re-admissions; F had none. E round 1 joint hit was 40,960/40,960 Oracle; F round 1 was 51,160/51,160. First-wave cross-client timing left 3 E and 1 F shared-prefix Oracle tokens unavailable at match time.
- The final observed run logged 210 native victims (38 Full walks with cascade and 172 SWA-only strips), active peak 32, and queue peak 37. Peak simultaneous Full+SWA decode residency was E 15,903,080,448 B and F 15,813,222,400 B, below the 15,911,886,848 B arena. The E-only NO_TOKEN reason is recorded as admission rejection; it is not attributed specifically to chunk-budget exhaustion.
- A resumed Prefill can checkpoint beyond the original Prompt boundary after retraction. The endpoint manager now uses native `touch_prefix` to split the already-committed path at P's boundary and resolves the node from that path. E's three real retractions completed after this fix.
- A separate two-client reset smoke measured flush cleanup: released receipt locks were 2 then 6; remaining records, Full protected, and SWA protected were all zero after each flush.
- Exact cold-vs-warm output parity at production Prefill chunk 2048 remains unverified: it diverged identically in native Unified off, fixed pools, and endpoint-on arms, while a diagnostic 1023+1 shape-matched pair was exact. This is recorded as Prefill-shape-sensitive numerical variation, not evidence of an adapter-only or KV-mapping fault.

## Final status

The bounded GPU path used real RustUnifiedTreeCore, Unified allocator, Scheduler, PrefillAdder, model forwards, Decode, checkpoint, endpoint lock handoff, native joint-LRU reclaim, and release. Sizing stayed within the original byte ceiling. Reset reached zero protected state, and all workload processes, port, GPU allocation, and lock were cleared.

The result applies only to this controlled short GPU workload. It does not establish 40x20 GPU completion, exact greedy parity at the original Prefill shape, Poisson serving behavior, GPU throughput, or production GO.
