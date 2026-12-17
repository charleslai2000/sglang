# T007-M plan

Status: ACTIVE. The initial cached-output mismatch is now discriminated as Prefill-shape-sensitive. The endpoint lifecycle has completed real E/F three-round chains; the E/F overlap and capacity pressure run is active.

## Verified

- RTX 3090 loaded Gemma4 12B GGUF, FP8 E5M2, Triton, Full decode CUDA Graph, RustUnifiedTreeCore, native Unified Memory, and `joint_lru`. Compliant GPU sizing was arena=15,911,886,848 B plus request table=4,325,508 B, total=15,916,212,356 B under 15,917,293,568 B.
- The default-off endpoint adapter executed real Scheduler Prefill/Decode, finished checkpoints, receipt-backed Full/SWA locks, release, and `/flush_cache`. Its first handoff protected P `[1,1024)` and D `[256,1279)`. A repeated 1,024-token prompt matched only 1,023 tokens and conservatively selected P+D.
- With production chunk=2048, the cold whole-prompt request and warm 1,023-hit/1-token-suffix request differed at all 256 greedy outputs in native Unified OFF, fixed-pool OFF, and adapter ON arms. Cold repeats were identical.
- A one-off shape discriminator (fixed pools, endpoint OFF, diagnostic chunk=1023) made the cold request Prefill as 1,023+1. Its outputs exactly matched the warm request with 1,023 cached + 1 new token (256/256 IDs, zero logprob delta). This supports batch-shape numerical variation as the observed cause; no KV-path corruption or top-2-logit analysis is established. Diagnostic config is not the frozen acceptance config.
- Adapter-ON real GPU three-round chains completed for E and F. E fixed simulated-history prompts matched Full/joint 1,024 then 2,304 and selected P. F substituted actual model outputs into subsequent prompts, matched 1,279 then 2,559 and selected D both times. The handoff log reports SWA protected=1,278 during receipt exchange; this includes the request lock before row release, so it is a transition total, not a post-release steady-state measurement. E/F three-round outputs are mechanism evidence, not 20-round correctness acceptance.
- Current focused run: two-client overlap followed by E/F frozen 800-row fixture replay in twenty concurrent 40-request waves. This is controlled saturation, not Poisson/M06 serving. It uses random opaque RIDs only for evidence joining and actual model outputs for F history. Results are being written incrementally under `runs/gpu-wave-pressure-20261217T215340Z/`.

## Decisive frontier

Finish and audit the active overlap/pressure run: verify requests, M06 fixture identities, Full/joint/Oracle, true victim/reclaim evidence, the final-round capacity/liveness site, flush, row/lock/allocator cleanup, and GPU process cleanup. Then freeze a follow-up commit/tag and refresh the two review files. No full M06 Poisson/performance matrix or production GO.
