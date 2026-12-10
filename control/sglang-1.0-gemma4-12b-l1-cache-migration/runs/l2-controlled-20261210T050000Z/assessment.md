# Controlled L2 restore and write-through duplicate reclaim — 2026-12-10

## Baseline (`2b742d7732` source code was **not** active for this run)

- Temporary diagnostics only: device Full 16,384 rows, SWA 12,288 rows, `--hicache-ratio 2`, target 4,096 tokens, four independent 4,096-token fillers, one generated token/request. The frozen M02 production SWA pool remains 40,960; runner checks its exact diagnostic arguments and does not edit production configuration.
- Startup logs: realized device pools Full 16,384/SWA 12,288; Host Full 32,769 tokens (0.27 GB) and SWA 24,577 tokens (4.03 GB). L3 storage backend is null. Host memory `MemAvailable` was 15,924,276 kB before and 15,920,628 kB after allocation (system-wide snapshots; not process attribution). The runlist including decode outputs is 20,485, below each Host capacity.
- After four fillers, the target's first subsequent request reported `cached_tokens=4096`, `{device:1, host:4095}`. The per-request response therefore establishes Host-origin restoration without an intervening target diagnostic.
- Device-reference and restored continuation: 64 scored logprobs and top-5 distributions equal; greedy one-token outputs equal; 0 differing positions, max absolute logprob difference 0.0. `correctness.pass=true`. Repeated restore also matched.
- This run established native v1 L2 restore with L3 disabled **before** the write-through duplicate-reclaim code change.

Raw evidence is in `l2.json`, server startup in `cell/server.log`, memory snapshots, pool summary and cleanup status in this directory. No per-pool transfer volume or in-memory tree residency snapshots are emitted by the current service API; this run does not claim those quantities.
