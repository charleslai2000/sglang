# T007-L — Concurrent admission and lifecycle compatibility

Status: COMPLETE WITH BOUNDED CPU EVIDENCE

## Objective

At the frozen T007-K endpoint algorithm and unchanged native Unified Memory budget, test whether upstream PrefillAdder/ChainPrefillBudget admission, 2048-token chunked prefill, interleaved decode, checkpoint, retirement, and release remain correct and live under controlled CPU concurrency. Prioritize E/F's last 40 requests after deterministic replay of sends 0–759.

## Authority and boundaries

Baseline `5d25ef3dd33b4514d24213b7e35c2c687be2bf72` / `t007-k-full-prefix-reuse-final`; upstream `168f85b3a1d85935da845cef2dd7fdd777329db1`. CPU only. Reuse K's fixture, Oracle, sparse mmap, Rust inspector, native allocator/TreeCore and endpoint manager. Only experimental driver, observer, targeted K entry-point guard, and control files may change. No production cache/scheduler changes, GPU/service/M06 rerun, altered budget, or new endpoint policy.

## Completion

Prove a small real PrefillAdder admission and overlapping Req lifecycle first. If it closes, run independent E/F high-pressure last-round trials, rebuilding only sends 0–759 when no restorable cache snapshot exists. Report per-request hit correctness, admission/defer/chunk/decode progress, true resident bytes including sink, native joint reclaim, locks, ownership, request rows, clean teardown, and exact execution boundary. Publish only the two review files and freeze/push an annotated tag. CPU controlled-arrival evidence does not establish Poisson/GPU service behavior or production GO.

## Result

Small CPU closure passed. Independent E/F runs each completed sends 760–799 with 40/40 first-business matches Full=joint=Oracle (962,560 / 972,760 tokens). Active peak was 6, with actual PrefillAdder batches, chunk continuation, overlap, and successful native Decode retractions (3 E, 5 F). Joint victims occurred in the final round (142 E; 180 F). Arena plus sink stayed at or below the fixed arena budget; cleanup returned all 40 request rows, endpoint locks/records, and allocator ledgers without errors. See `/cache/tmp/sglang-1.0/review-evidence-<final-commit>.txt`.
