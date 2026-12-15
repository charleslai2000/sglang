# Plan — T007-B real-capacity C-8 reproduction

Status: ACTIVE — CPU capacity matrix running.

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

## Active frontier
- Four serial CPU cells are running under `/data/tmp/T007/T007-B-capacity-matrix-20261215T1940Z/`.
- Supervisor PID 492269, Python PID 492271, bounded at 7,200 seconds with 60
  seconds cleanup; CUDA hidden and GPU observed at 1 MiB/0%.
- Conditions: A Full/SWA 2,000,000/1,000,000; B 2,000,000/40,960; C
  1,123,829/1,000,000; D 1,123,829/40,960.
- Next: inspect terminal output/artifacts once; repair any lifecycle mismatch
  while preserving measured failures, rerun remaining incomplete cells only
  when no duplicate process is active, then produce final four-cell report,
  full diff and independent annotated tag.
