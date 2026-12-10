# M03 write-through Full Host reclaim and L2 restore checks — 2026-12-10

## Scope and method

Two isolated no-L3 runs used the frozen M02 compute path, temporary diagnostic pools (device Full/SWA 16,384/12,288; Host Full/SWA 32,769/24,577), 4,096-token target and four independent 4,096-token fillers. The ON run used the normal reclaim setting; the OFF control inherited `SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1`. The service reported `storage_backend=null`. This does not alter frozen production sizing (SWA 40,960).

Artifacts:

- ON: `runs/l2-reclaim-on-telemetry-20261210T080000Z/`
- OFF: `runs/l2-reclaim-off-20261210T070000Z/`
- Code/tests: commit `2b742d7732`; supporting runner/metric artifacts are in the same run directories.

## Results

Both runs reported the first post-pressure target match as **4,095 Host + 1 Device** tokens. For the 64 scored positions, input log-probabilities and top-5 values matched the device reference exactly, greedy output IDs matched, and there were zero differing positions (max absolute logprob difference 0). Recompute and repeated-restore diagnostics also matched.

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

Pool capacities and host-workset bounds were validated in both run manifests. The probe's attempted passive per-request residency URL is not implemented by this server and returned unavailable; no cache lookup was used as an observer. Metrics are run-level deltas, not per-request measurements.

## Interpretation and limits

These runs demonstrate real Host-origin Full restore and matching SWA/Full-backed continuation under the tested workload. They do **not** establish an ON/OFF reclaim effect: the counters are identical, and the target-plus-four-filler workset is below the allocated Host capacities. Thus this workload did not demonstrate duplicate-reclaim pressure or quantify reclaimed Host tokens. The A/B is not a valid reclaim stress comparison. No L1 vs L1+L2 performance cells were run; latency captured by this correctness probe is not a matched performance result.

The implementation's CPU tests directly passed (five test functions). The installed environment has no pytest module, so the registered lifecycle suite was not run through pytest. Existing lifecycle/settlement/ownership tests still require normal suite execution before the broader M03 acceptance can be claimed.

## Cleanup

Both wrappers recorded `DONE`, verified diagnostic pool sizes and Host capacity, stopped their owned server process groups, and recorded post-run GPU/port state. No claim of full M03 acceptance is made.