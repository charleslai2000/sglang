# M03 write-through Full Host reclaim and L2 restore checks — 2026-12-10

## Scope and method

The initial isolated no-L3 four-filler runs used the frozen M02 compute path, temporary diagnostic pools (device Full/SWA 16,384/12,288; Host Full/SWA 32,769/24,577), 4,096-token target and four independent 4,096-token fillers. The ON run used reclaim; the OFF control set `SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1`. Those cells established restore correctness but were not enough to demonstrate reclaim effect. The follow-up capacity-bounded pressure A/B in `runs/l2-pressure-ab-20261210T130000Z/assessment.md` used aggregate workset=36,873 (larger than both Host pools) while each request fit both independent Host capacities. The service reported `storage_backend=null`; diagnostic sizes do not alter frozen production sizing (SWA 40,960).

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

The original native test attempt failed because the tch/PyTorch compatibility setup was incomplete. After deriving the crate build environment through `torch_build_configuration` and fixing the new Rust tests to seed Full/SWA state via valid node paths, the clean Cargo run passed: **978 passed, 0 failed, 1 ignored**. The official production extension was also force-built/loaded through the official loader; artifact and source identities are preserved in `runs/native-rust-validation-20261210T120000Z/`. Focused Python reclaim tests pass **6/6**; the final full CPU transfer lifecycle rerun passes **14/14 plus 4 subtests**; write-back batching passes **34/34 plus 8 subtests**; reserve/bounds suites pass **17/17 plus 4 subtests** on each core; load-back rollback passes **5/5**; observability passes **17/17**. CPU cache fixtures now retain CPU event/stream factories for their lifetime; the earlier event-recording failures were test-fixture mismatches. PythonCore reclaim-enabled write-back parity still fails, while reclaim-disabled parity passes, so reclaim remains disabled by default.

## Interpretation and limits

The original four-filler runs demonstrate real Host-origin Full restore and matching Full/SWA-backed continuation, but do not show a reclaim effect: their counters were identical and the workset fit within Host capacity. The first eight-filler attempt was correctly rejected by the earlier aggregate SWA guard. The corrected capacity-bounded pressure A/B uses individual requests that fit both Host pools while aggregate workset (36,873) exceeds Full/SWA Host capacities (32,769/24,577). In `runs/l2-pressure-ab-20261210T130000Z/assessment.md`, ON released 5,118 Full duplicate Host tokens and the target restored as 4,095 Host + 1 Device with 64-position logprob/top-5 and greedy exactness. OFF released zero duplicates, produced no Host restore, and had the expected score mismatch under this diagnostic test. These results demonstrate reclaim efficacy for this bounded write-through path, not a general performance benefit.

The pressure run exposed and fixed two harness issues: TTFT aggregation used a function before its definition, and the counter parser initially missed labeled Prometheus samples. The OFF cell also needed an explicit expected-miss mode. Each fixed run now completes `DONE` with identity and counter checks.

The matched official one-batch L1/L1+L2 pair is complete at `runs/l1-l2-performance/paired-official-20261210T170000Z/`; see `runs/l1-l2-performance/README.txt` for results and interpretation. Output throughput is 1,474.21 tok/s for L1 and 1,468.93 tok/s for L1+L2, small and mixed rather than a general performance benefit. Lifecycle/rollback acceptance is complete at the scopes recorded above. Final plan/frontier integration and a scoped commit remain. L3 is out of scope.

## Cleanup

All pressure wrappers recorded `DONE` for the accepted ON/OFF cells and stopped their owned service process groups. Final checks showed no listener on port 30596, no serving/probe process, no lock owner, and an idle RTX 3090 (1 MiB reported use). The initially failed probe attempts and their raw artifacts remain preserved alongside the successful reruns.