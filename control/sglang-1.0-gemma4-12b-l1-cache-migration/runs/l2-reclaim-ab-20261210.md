# M03 write-through Full Host reclaim and L2 restore checks — 2026-12-10

## Scope and method

Two isolated no-L3 runs used the frozen M02 compute path, temporary diagnostic pools (device Full/SWA 16,384/12,288; Host Full/SWA 32,769/24,577), 4,096-token target and four independent 4,096-token fillers. The ON run used the normal reclaim setting; the OFF control set `SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1`. The service reported `storage_backend=null`. This does not alter frozen production sizing (SWA 40,960).

Artifacts:

- ON: `runs/l2-reclaim-on-telemetry-20261210T080000Z/`
- OFF: `runs/l2-reclaim-off-20261210T070000Z/`
- ON, implementation-on, eight-filler attempt rejected by the capacity guard before probe: `runs/l2-reclaim-on-pressure-20261210T101000Z/`
- Rust implementation commit: `102c974c7f`; probe and evidence commit: `484d274fc6`.

## Results

Both valid four-filler runs reported the first post-pressure target match as **4,095 Host + 1 Device** tokens. For the 64 scored positions, input log-probabilities and top-5 values matched the device reference exactly, greedy output IDs matched, and there were zero differing positions (max absolute logprob difference 0). Recompute and repeated-restore diagnostics also matched.

Run-level counter deltas were identical in the two cells:

| Counter | ON | OFF |
|---|---:|---:|
| D2H backup Full/`kv` tokens | 20,540 | 20,540 |
| D2H backup SWA tokens | 15,422 | 15,422 |
| D2H backup bytes (all pools) | 2,695,004,160 | 2,695,004,160 |
| H2D load-back Full/`kv` tokens | 4,095 | 4,095 |
| H2D load-back SWA tokens | 2,048 | 2,048 |
| H2D load-back bytes (all pools) | 369,090,560 | 369,090,560 |
| `evicted_tokens_total` | 9,278 | 9,278 |

Pool capacities and host-workset bounds were validated in both run manifests. The probe's attempted passive residency URL is not implemented by this server and returned unavailable; no cache lookup was used as an observer. Metrics are run-level deltas, not per-request measurements.

## Implementation and tests

The service actually uses the Rust `RustUnifiedTreeCore`, not the Python fallback. The fix was therefore added to the native Rust path: Full duplicate host values are reclaim candidates under write-through as well as write-back; write-through requires no Full-host-resident child and repeats bottom-up until demand is met or no progress is possible. Existing settled/pending/load-back/host-lock guards and CacheAction release remain in the shared reclaim path, and only Full host slots are freed, leaving independent SWA residency untouched. The OFF environment switch skips this reclaim for controlled comparison. A native Rust unit regression verifies child-first prefix-closed reclaim and sanity after each step. The final Python `CustomTestCase` file was run directly and all five tests passed.

The Rust Cargo test binary could not be built in this environment: the available PyTorch is 2.14.1, while the crate's tch 0.24 bindings expect 2.11 (even with the repository compatibility header, C++ compilation fails on removed APIs). The Python pytest executable is also not installed. Thus the new native Rust test is added but not executed here. `cargo fmt --check`, LSP diagnostics on changed Rust files, Python bytecode compilation, shell syntax, and `git diff --check` passed.

## Interpretation and limits

The valid runs demonstrate real Host-origin Full restore and matching Full/SWA-backed continuation under the tested workload. They **do not demonstrate a reclaim ON/OFF effect**: metrics are identical and four fillers remain within Host pool capacity. The eight-filler attempt was rejected before requests because its 36,873-token working set exceeds SWA Host capacity 24,577; it is not pressure evidence. No passive residency endpoint or reclaim-specific metric currently establishes how many Host Full duplicate tokens were released.

No matched L1 vs L1+L2 performance cells were run. The current work does not satisfy M03 acceptance: the Rust native regression test needs an appropriate toolchain; reclaim needs a valid capacity-bounded pressure test with observable release evidence; the remaining write_back bounds/ACK and async lifecycle audit needs verification; and paired performance remains gated on those conditions.

## Cleanup

Both valid four-filler wrappers recorded `DONE`, validated capacities and Host workset, stopped their owned service process groups and recorded post-run GPU/port state. The invalid eight-filler attempt was stopped by the wrapper before probe execution and cleaned up. No claim of full M03 acceptance is made.