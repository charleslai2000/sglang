# Plan — T007-F

Status: COMPLETE WITH LIMITATIONS

## Completed

- Reconciled the frozen E/F original and interval=128 captures offline. All 43 requests in each condition match on prompt hash, Oracle, Full and joint hits. Recomputed send41 as-of endpoint windows from physical SWA slots and node/lock state; v3 explicitly unions both R0 Prompt and Finished windows.
- Implemented the single default-off Rust TreeCore MatchEnd rule, exposed its actual trigger result through Python, and retained the same Inspector binary for OFF/ON (`67ad2f3f...ca90f3d`). Added threshold, exact-boundary, token-vs-chunk, OFF and LRU behavior tests.
- Replayed E/F OFF/ON to send42. ON changed only SWA MatchEnd refreshing where the predicate held and recovered the expected `1024` E / `1279` F joint hits. Recorded actual send41 capacity events and victims, including F OFF's 255-token Full leaf cascade.
- Completed paired E/F 800-request serial CPU runs with the interval=128 retirement model. All 800 prompt identities match frozen T007-D fixtures and Rust joint prefixes equal the Req-initialized prefix. Per-round ratios and Full/SWA reclamation are summarized in the review evidence.
- Rust suite: 980 passed, 0 failed, 1 ignored. Review code/evidence files are in `/cache/tmp/sglang-1.0/`.

## Result limits

The ON candidate substantially improves joint reuse through rounds 0–16, then hits true independent Full capacity pressure around send697/698 and joint reuse drops. That Full shortfall starts 6–7 requests earlier than OFF. The serial CPU driver does not establish production Scheduler concurrency behavior. This is CPU mechanism evidence only; it does not grant production GO.
