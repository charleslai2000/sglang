# Disk reclamation (2026-12-11)

The VM is owner-authorized; reclaimed only regenerable raw L3/KV data and
partial downloads. Reports, verdicts, server/client logs, request metrics and
syscall evidence were kept.

## Deleted

1. `/data/sglang-hicache/gemma4/runs/**/l3-extent` — 21 old T009/T010 raw
   Extent namespaces (Nov 26-27), ~247 GiB allocated. Server logs and
   `request-metrics/` remain.
2. M04 raw KV namespaces under
   `control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/`:
   `extent-warm-replay-*/storage`, `fast-file-warm-replay-*/storage`,
   `paired-performance-*/extent/storage`, `paired-performance-*/fast_file/storage`,
   `extent-recovery-*/extent-l3-store`, and the native-baseline
   `official-l3-store` trees. ~9 GiB. M04 closeout reports, verdicts, IO traces,
   manifests, client/server logs remain.
3. `/data/sglang-hicache/gemma4-12b/runs/**/l3-extent` — old T017/T019 raw L3
   namespaces, ~13 GiB. Run logs and reports remain.
4. `/data/models/.quarantine` — 2.1 GiB of partial `.gguf.partial` /
   `.safetensors.partial` downloads from 2026-09-16.

## Not deleted

- M05 accepted/raw run logs and JSON; M05 storage had already been removed.
- M02 accepted reports/metrics and runtime tensors; M03 Rust sources/target.
- Model weights under `/data/models` and `/data/sglang-hicache/gemma4*/model`.
- Other tasks' active artifacts and all Git worktrees.

## Result

`/` free space: 6.2 GiB -> about 263 GiB.
No GPU/port/process/lock was involved; no service was running.
