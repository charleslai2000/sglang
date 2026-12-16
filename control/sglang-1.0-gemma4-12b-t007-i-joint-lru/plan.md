# Plan — T007-I

Status: ACTIVE

## Established

- H showed native shared bytes with ordinary LRU, but failed exact prefix reuse: E 48.42%, F 6.35% joint/Oracle.
- The H observer counted SWA TreeCore values as physical row IDs. `UnifiedKVStorage.window_ids` indeed publishes physical row IDs; Band device packing can rebind physical mappings. `flush_moves` excludes device-pack moves.
- Joint LRU uses one Rust heap of Full leaves and SWA entries only when allocator compaction can run; otherwise `UnifiedRadixCache` falls back to component reclaim. Direct victim telemetry must wrap `next_joint_eviction_victim`.
- Experiment-only joint_lru runner, exact identity/accounting guards, native victim/reclaim telemetry, and strict summary are implemented and pushed through `de5d45b4f1`.
- H send559 focused replay is running with the frozen Inspector binary; it compares every matched owner-ID read mapping and captures SWA `pack_on_device` remaps.

## Active work

1. Finish the active H send559 mapping replay and connect stale TreeCore row references to actual device-pack events and the runtime ID-space consumer.
2. Run native shared-capacity, two-round Oracle and small-pool actual-victim preflight.
3. Run independent E/F 800-request cold runs at the original byte budget, then produce strict round-by-round summary and miss causality.
4. Freeze two review files with hashes and close the control Goal/frontier.
