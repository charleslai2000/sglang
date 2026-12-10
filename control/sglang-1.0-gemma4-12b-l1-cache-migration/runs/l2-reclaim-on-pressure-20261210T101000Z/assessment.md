# Reclaim-pressure probe attempt — 2026-12-10

The bounded wrapper launched the Gemma4 service with diagnostic device pools Full/SWA=16,384/12,288, Host pools=32,769/24,577, and an 8x4,096 filler pressure request sequence. Startup and Host allocation succeeded; the allocator mlock request for the 3.75 GiB SWA pinned region failed with `errno 12`, although the buffer remained pinned. Before sending requests, the wrapper's deliberate Host-workset guard rejected the run: target + generation + fillers = **36,873 tokens**, greater than SWA Host capacity **24,577** (`POOL_OR_WORKSET_GUARD_FAILED`). No probe ran and no result is inferred.

The wrapper stopped/reaped its owned service, port 30596 is closed, GPU returned to 1 MiB/0%, and the exclusive lock is released. Artifacts are preserved here. This attempt shows that simply adding fillers exceeds SWA Host capacity and is not a valid reclaim comparison; do not use it as pressure evidence.
