# Frontier

## sglang-1.0-gemma4-12b-l3-extent-migration
- T001 L3 Extent Storage migration — COMPLETE WITH LIMITATIONS (2026-12-11); commits `b91f84791e`, `cc8ccd9a08`, `832a2d3773` pushed; M03 remains accepted and duplicate reclaim default-off.
  - frontier: Extent backend registered with grouped Full+SWA transaction; native FastFile baseline and real Gemma4 4K/8K restart recovery PASS. Warm failure root-caused to whole-group invalidation on `DROP_SLOT`; fixed replay preserves surviving members and installs in WAL commit order. Fresh-service replay on a sparse copy restored 4,095/8,191 with output `[236771]`; Extent suite 139 passed/1 skipped including real `os._exit` crash. Warm-cache matched restore: Extent trigger TTFT 1.602/2.889 s vs FastFile 18.923/29.670 s, identical restore volume; Extent read 499.4 MB in 3,434 calls vs FastFile 435.9 MB in 14,332. Physical-media cold I/O and fresh-prime pair remain unmeasured; report `runs/matched-restore-io.md`, RCA `runs/paired-performance-20261211T073000Z/warm-restore-rca.md`. No active GPU run; ports/GPU/lock clean.
  - task: control/sglang-1.0-gemma4-12b-l3-extent-migration/tasks/T001-l3-extent-migration.md
