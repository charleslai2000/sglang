# Plan — T007-I

Status: ACTIVE

## Established

- H showed native shared bytes with ordinary LRU, but failed exact prefix reuse: E 48.42%, F 6.35% joint/Oracle.
- The H observer counted SWA TreeCore values as physical row IDs. `UnifiedKVStorage.window_ids` indeed publishes physical row IDs; Band device packing can rebind physical mappings. `flush_moves` excludes device-pack moves.
- Joint LRU uses one Rust heap of Full leaves and SWA entries only when allocator compaction can run; otherwise `UnifiedRadixCache` falls back to component reclaim. Direct victim telemetry must wrap `next_joint_eviction_victim`.

## Active work

1. Add minimal T007-H runner variant for joint_lru and exact selected-victim telemetry; keep the production driver and policy untouched.
2. Reconcile H send559 SWA IDs against paired owner IDs, actual SWA v2p/p2v before and after device packs, and the current runtime ID-space consumer. Use a targeted deterministic replay only if frozen data does not contain the needed transition.
3. Run native path and two-round Oracle preflight, then independent E/F 800-request cold runs and strict summary.
4. Freeze two review files with hashes and close the control Goal/frontier.
