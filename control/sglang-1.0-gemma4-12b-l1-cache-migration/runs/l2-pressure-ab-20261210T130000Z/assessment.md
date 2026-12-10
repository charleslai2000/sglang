# Bounded write-through duplicate-reclaim pressure A/B

## Configuration and validity
- Serial GPU cells, native Rust backend, Torch 2.14.1+cu130, forced official-loader source fingerprint `ee708b648cbaa8d08898dfa9c10aa5789aad552bd3ef8d4032c19aeae43ed180`; no L3 (`server_info.hicache_storage_backend=null`). The loaded artifact is identified in each cell's `rust-extension-identity.json`.
- Both used diagnostic Device Full/SWA 16,384/12,288, Host Full/SWA 32,769/24,577, ratio 2, target 4,096, eight independent 4,096 fillers, one generated token. Every request fits both individual pools and context; aggregate planned workset 36,873 exceeds both Host capacities, so it exercises Host pressure. These do not change frozen M02 production sizing (SWA=40,960).
- The only intended switch was `SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=0` (ON) versus `=1` (OFF). The L2 probe's OFF expectation accepts the correctly observed miss; ON requires restore.

## Results
| Cell | status | reclaim counter delta | first post-pressure target cache | scored correctness | elapsed request time |
|---|---|---:|---|---|---|
| ON | DONE | 5,118 Full duplicate tokens | 4,095 Host + 1 Device | 64/64 logprob and top-5 positions exact; greedy exact | device 0.289s; restored 0.206s |
| OFF | DONE | 0 | 1 Device, 0 Host | restore intentionally unavailable; 63/64 logprob/top-5 differ, greedy continuation equal | device 0.305s; miss/recompute 1.676s |

The ON cell demonstrated a real reclaim effect under valid Full Host pressure, separately counted by `sglang:hicache_host_duplicate_reclaimed_tokens_total`; the OFF cell confirmed the switch suppresses reclaim and resulted in no Host restore. Both have matching source identity and no-L3 evidence. Raw request/metrics/log evidence remains in `on/` and `off/`.

## Runner/probe corrections and caveat
- Initial ON probe execution completed requests but exited during report construction because `by_tag` was declared after `ttft_summary` used it. Fixed `runs/l2_probe.py`; the completed evidence was preserved and the runner then completed as `DONE` with exit 0.
- Prometheus counter samples carry rank/cache labels. Fixed runner parsing to sum matching samples, and made the optional log digest grep non-fatal when absent. A verified rerun reports ON delta 5,118 and completes `DONE`.
- OFF correctly produces a restore miss, so the original probe's mandatory restore-correctness exit condition was inapplicable. Added `L2_REQUIRE_RESTORE=0` mode: it still requires the device reference and greedy output, and passes only when post-pressure restore is absent. OFF rerun completed `DONE` with counter delta 0.
- During resumed cells, environment teardown logged expected SIGTERM/detokenizer shutdown diagnostics; runner reached `DONE` and returned 0. No service, listener, or lock owner remained afterward; GPU was idle at 1 MiB.

This A/B establishes pressure efficacy for the diagnostic configuration, not a performance comparison or a universal performance benefit. Proceed to lifecycle audit and matched L1/L2 cells; leave optimization default policy subject to those results and do not generalize beyond the tested path.
