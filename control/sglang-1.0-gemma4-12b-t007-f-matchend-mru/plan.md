# Plan — T007-F

Status: ACTIVE

## Established

- HEAD is frozen T007-E `ee103a441402d66ba1de1e8d94212efb4c22e0b2`; T007-D and E tags still point to their original commits.
- E/F send0–42 Inspector data and production-cadence interval=128 artifacts already exist; no historical matrix rerun is needed.
- Existing R1 analysis selected round 1 for clients whose round 1 had not yet been sent. Correct as-of-send41 classification from the frozen Inspector endpoint sets is E: 2,081 internal tombstone slots + 510 leaf slots; F: 2,336 internal + 255 leaf slots before admission lock. After the current admission lock, E has 1,023 outside slots locked and 1,058+510 unlocked whole-node candidates; F has 1,278 locked and 1,313 unlocked internal candidates. Both have zero split-required slots.
- Full request comparison of original vs interval=128 E/F results is 43/43 identical for prompt hash, Oracle, Full, and joint fields.
- Reproducible correction script is being added at `experiments/t007-f-matchend-mru/reconcile_t007_e.py`.

## Frontier

1. Commit the evidence correction and durable T007-F control records as an early WIP.
2. Inspect exact Rust match/post-process/LRU call order and wire a default-off experiment switch through the existing component and LRU path.
3. Add focused tests and run them; build once and run paired E/F OFF/ON through send42, confirming loaded binary and switch activation.
4. If send42 recovers, run E/F 800-request ON cells and the minimum comparable OFF cells at interval=128; otherwise preserve the falsifying case and finish independent verification/reporting.
5. Produce the two requested `/cache/tmp/sglang-1.0/review-*.txt` files, freeze annotated tag, and verify the remote ref and clean task-scoped diff.

## Evidence boundaries

The frozen E/F traces are serial CPU mechanisms, not production Scheduler concurrency. The MatchEnd heuristic only applies to the explicitly scoped L1 Full+SWA configuration. A hit-rate change alone is insufficient without token-path, valid-window, and capacity-conservation checks.
