# T018.3 — Prefill acceleration (FA2 ragged extend on 12B Full)

Baseline `9736f8cef3` (T018.2 chunked LM head kept). Prefill only; FA2 is reused, not
redeveloped, and no E4B component is recertified.

## Scope

1. From the existing service records and DeviceTimer counters, account for the c32
   decode-batch distribution, extend time, repeated prefill tokens and GPU idle, and
   name the main loss behind 243.63 TPS.
2. Confirm the current FA2 enablement state and its coverage on the 12B checkpoint.
3. Reuse the T015 bounded sub-batch, adapted to Full attention 16 Q heads / 1 KV head
   / dim 512, with the group capacity derived from real KV bytes (128 MiB ↔ 65 536
   prefix tokens).
4. Measure the complete forward on real 2 048-token extends with long prefixes, then
   complete c8/c16/c32 service comparison.

Keep FP8 KV, existing capacity, Humming and the LM head. No new FA2 development, no
SWA decode work, no three-tier cache change.

## Result

The dominant loss at c32 is prefill: 102.06 s of a 134.53 s window (75.9 %) at
3 692 prompt tokens/s, with decode running at 29.4 of 32 requests and GPU idle under
1 %. FA2 is off by default, so its coverage was 0; enabling it with the T015
sub-batch at a 128 MiB budget (65 536 prefix tokens per group on this geometry)
covers every eligible forward (`skip_over_budget = 0`) and cuts extend time by
11.1 % at c8, 4.5 % at c16 and 4.3 % at c32 — **+5.6 % / +3.0 % / +3.3 % TPS**, with
decode time unchanged in every pair.

The 128 MiB transient does **not** fit the frozen `--mem-fraction-static .96` pools
without `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` (measured: fatal CUDA OOM
needing 60 MiB with 22.5 MiB free). A 64 MiB free-memory floor was added so the path
falls back to Triton instead of crashing; both the guard and the working
configuration are verified in service. Deployment recipe and limits are in
`runs/T018.3-PREFILL-FA2.md`.
