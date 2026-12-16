# Plan — T007-I

Status: ACTIVE

## Established

- H showed native shared bytes with ordinary LRU, but failed exact prefix reuse: E 48.42%, F 6.35% joint/Oracle.
- The H observer counted SWA TreeCore values as physical row IDs. `UnifiedKVStorage.window_ids` indeed publishes physical row IDs; Band device packing can rebind physical mappings. `flush_moves` excludes device-pack moves.
- Joint LRU uses one Rust heap of Full leaves and SWA entries only when allocator compaction can run; otherwise `UnifiedRadixCache` falls back to component reclaim. Direct victim telemetry must wrap `next_joint_eviction_victim`.
- Experiment-only joint_lru runner, exact identity/accounting guards, native victim/reclaim telemetry, and strict summary are implemented and pushed through `056d50ee6c`.
- H send559 focused replay reproduced the frozen 4,171 unmapped SWA refs / 2,040 unique IDs with the frozen Inspector binary. All 8,787 stale references have direct device-pack evidence; all 560 request read-map audits (525 joint matches) were valid through owner-ID mappings.
- The 512 MiB native preflight activated `joint_lru`, proved shared admission behavior, passed the exact E/F two-round Oracle (E 1024, F 1279 on send40), and verified the frozen Inspector identity. The 8-request smoke observed six native joint walks and 23 returned victims with no component fallback.

## Active work

1. Finish the original-budget E/F 800-request cold runs and strict round-by-round analysis, including real victim-to-next-match miss causality.
2. Freeze two review files with hashes and close the control Goal/frontier.
