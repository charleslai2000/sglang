# T007-M plan

Status: ACTIVE. Current decisive frontier: validate actual Unified Memory
sizing below the byte ceiling, then exercise default-off endpoint protection
through the GPU Scheduler and real model outputs.

## Established

- Baseline is `b6b9830fd62a5d10b336759f5d83a78b63519234`; worktree has unrelated
  owner edits that remain untouched.
- Native `RustUnifiedTreeCore` + `joint_lru` loaded on the M06 model path.
- With M06's `max_total_tokens=1,146,880`, ratio `.036454`, and `.96` memory
  fraction, startup sized the arena to 15,994,761,216 B, 77,467,648 B above
  this Goal's ceiling. This run is diagnostic and not qualifying evidence.
- Cold then identical request returned identical generated text; second request
  matched 5/6 prompt tokens. Output token IDs were stable; reported token
  logprobs varied and no frozen tolerance was located yet.
- First process and lock were stopped/reaped; GPU is idle.

## Next

1. Correct Unified sizing inputs to the actual M06 Full target and measured
   Full/SWA capacity ratio; verify arena bytes from startup output.
2. Finish targeted source/runtime checks for the opt-in endpoint manager.
3. Run cold/repeat and real-output E/F short chains; only then run the bounded
   pressure sequence and capture joint reclaim/retraction evidence.

## Remaining

- GPU budget-compliant sizing and adaptation runtime validation.
- Scheduler/model correctness, pressure, ownership, flush/cleanup evidence.
- Two review files, final commit/tag/push and concise closeout.
