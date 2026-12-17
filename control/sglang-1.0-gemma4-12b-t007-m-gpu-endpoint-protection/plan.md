# T007-M plan

Status: BLOCKED. The minimal correctness discriminator failed in native Unified,
ordinary fixed-pool, and endpoint-protection-on paths; do not proceed to E/F
chains or pressure until the shared cache-hit output discrepancy has an
authorized resolution.

## Verified

- RTX 3090 loaded Gemma4 12B GGUF, FP8 E5M2, Triton, Full decode CUDA Graph,
  RustUnifiedTreeCore, native Unified Memory, and `joint_lru`.
- Budget-compliant sizing: arena=15,911,886,848 B; request table=4,325,508 B;
  total=15,916,212,356 B; native sizing budget=15,916,216,320 B; cap=
  15,917,293,568 B. `window_1023` entry=163,840 B and Full entry=8,192 B.
- The default-off adapter ran at real Scheduler Prefill/Decode and finished
  checkpoint. Native Full/SWA receipts acquired and released; first handoff
  protected Full=1,279 and SWA=1,278 tokens across P `[1,1024)` and D
  `[256,1279)`. A repeated prompt matched Full=joint=1,023/1,024, so the frozen
  exact-endpoint rule conservatively selected P+D; record count rose to two.
  Final `/flush_cache` succeeded and ran manager reset.
- Cold and cached E prompt had identical prompt SHA256
  `f0d2218a6c614642be9f276a8e111450d627768c16d165864e8882859c80da53`.
  Unified-off, fixed-pool-off, and endpoint-on all produced identical cold and
  warm output hashes respectively, but cold-vs-warm greedy IDs differed at
  token 0 and across all 256 outputs. Two cold executions matched exactly
  (zero logprob delta). Warm cache hit was 1,023 tokens. This is not unique to
  Unified or to the endpoint adapter; exact cause within common cache-hit
  Prefill/FP8 behavior remains unverified.
- Output divergence is the blocker. No E/F multi-round chain, interleaved
  multi-client case, pressure run, reclaim test, or performance comparison was
  attempted after it was isolated. No production-default change was made.
- All server processes and the GPU lock were released; RTX 3090 is idle.

## Resume condition

Resume only after the shared native cache-hit vs cold-output discrepancy has an
upstream/model-stack correctness resolution or an explicitly approved
correctness standard that addresses it. Do not treat this run as T007-M PASS or
production GO.

## Evidence

Run artifacts are under
`control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/runs/`;
the final review files in `/cache/tmp/sglang-1.0/` identify the qualifying
budget runs, pair results, source diff, and hashes.
