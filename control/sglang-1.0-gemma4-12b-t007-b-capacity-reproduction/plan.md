# Plan — T007-B real-capacity C-8 reproduction

Status: ACTIVE — correcting the expanded control capacities after the first
control cell exposed Full/SWA eviction.

## Established
- Baseline is `8615b742d19760796fa2e989a3d9facbcbf9ac55`.
- WIP implementation is pushed through `57db46ac57`; parameterized `_swa_cache`
  keeps logical Full/SWA capacities while using one-dimensional CPU KV tensors.
- The exact two-client oracle passed earlier: branch A Full/joint=1,279 and
  branch B=1,024, accounting for the last generated token lacking KV until a
  later forward. The fixed-history prompt hash reconstruction passed all 800
  records before the cache-generation stream was separated.
- The parameterized fixture verified page=1, slot window/retention=1,023,
  Full=1,123,829, SWA=40,960, 40 usable request rows (plus the reserved row 0),
  and 32,768 context.
- M06 `fixed_history_tokens` drives the client prompt history but does not
  describe response token IDs held in the server cache. The current driver
  keeps these streams separate. Its prompt-side stream reproduces M06 hashes;
  its deterministic cached output stream is a simulation, not actual Gemma4
  generations.
- Latest fixed-history hash test passed 1/1 after stream separation. The exact
  oracle and configuration tests need one final combined run after code freeze.
- Initial diagnostic A at 2,000,000 Full / 1,000,000 SWA completed all 800
  requests but evicted 12,750 Full and 24,010 SWA tokens; final availability was
  794,997 / 817. This is direct evidence those capacities were not sufficient.
  Its artifact is retained at
  `/data/tmp/T007/T007-B-capacity-matrix-20261215T1940Z/A-full-and-swa-sufficient.json`
  and is excluded from the final four-cell comparison.

## Active frontier
- The initial run was stopped after A showed the “sufficient” capacities were
  too small; its supervisor and Python process were reaped. GPU returned to
  1 MiB/0%, port 31690 and GPU lock are clear.
- Corrected matrix is prepared under
  `/data/tmp/T007/T007-B-capacity-matrix-20261215T1945Z/`.
- Conditions: A Full/SWA 12,000,000/12,000,000; B 12,000,000/40,960; C
  1,123,829/12,000,000; D 1,123,829/40,960. A/B/C separately gate zero
  evictions in each declared sufficient pool.
- Next: inspect terminal output/artifacts once; repair any lifecycle mismatch
  while preserving measured failures, rerun remaining incomplete cells only
  when no duplicate process is active, then produce final four-cell report,
  full diff and independent annotated tag.
