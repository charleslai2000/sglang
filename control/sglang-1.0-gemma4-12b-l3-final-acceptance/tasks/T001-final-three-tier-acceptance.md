# M06 T001 — Final three-tier HiCache acceptance

Status: ACTIVE (2026-12-12)

## Work area

`/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`;
GPU lock `/tmp/f1-r16b-gpu-exclusive.lock`.

## Objective

Run and report the six-cell L1 / L1+L2 / L1+L2+Extent matrix on the frozen
Gemma4 12B Q4_0 production path, using the T019.2 workload fixture and v1.0
native metrics, without changing frozen compute/capacity/reclaim policy.

## Inputs

- M04/M05 closeout `55ec8e7064`.
- T019.2 fixture: C-8 40x20 1,024/256; long 96x5 5,000/256; seed 42, Poisson 8,
  max parallel 64, ShareGPT.
- Extent backend with `max_size`, `min_free_space`, `file_size`; 32 GiB logical,
  8 GiB host budget, `write_back`, `wait_complete`.
- Native metrics: `cached_tokens_total`, `prefetched_tokens_total`,
  `load_back_tokens_total`, `hicache_backup_tokens_total`,
  `hicache_backup_bytes_total`, `storage_prefetch_*`, `forward_execution_seconds_total`.
- Extent `[P3] evt=extent_write/extent_recycle` logs and manifest.

## Completion

See `../goal.md` completion 1–6. A cell is not accepted if any request fails,
the service OOMs/hangs, the measured host capacity differs between L2 and L3,
or the background drain is cut short by teardown.

## Result

Pending.

## Remaining

Pending.
