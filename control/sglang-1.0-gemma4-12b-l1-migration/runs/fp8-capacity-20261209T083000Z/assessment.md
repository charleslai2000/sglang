# FP8 E5M2 production capacity and startup — 2026-12-09

- Checkpoint: official Gemma4 12B Q4_0 GGUF, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- Launch config: TP1, Humming enabled, FP8 E5M2 KV, `mem_fraction_static=0.96`, `max_total_tokens=1,146,880` requested, SWA floor 40,960, context 32,768, chunked prefill 2,048, decode CUDA Graph backend `full` with buckets through 32; prefill CUDA Graph disabled; Radix enabled (normal default); M=32 CTA2 request with shared-memory guard. Diagnostic dumps/snapshots disabled.
- Actual allocation: Full **1,123,829** FP8 E5M2 tokens; SWA **40,960**. The runtime logged the requested total exceeds profiled value and used the profiled value. Do not investigate the difference, per user direction. Full K/V each 4.29 GB; SWA K/V each 3.13 GB.
- Production decode graph capture completed for bs `[1, 2, 4, 8, 12, 16, 24, 32]` in 17.95 s, 0.10 GB measured graph memory. Server reached application startup and a real greedy smoke request completed with output `42`, IDs `[236812, 236778, 106]`.
- Wrapper exited 0; owned service stopped; GPU 1 MiB/0%, lock released, port 30582 closed.
- This establishes production FP8 allocation, one short smoke and startup decode-graph capture. It does **not** yet establish graph replay equivalence, concurrent service throughput, Radix cache reuse or long-capacity workload.
