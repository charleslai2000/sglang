# T001 — Native concurrent prefill and decode pressure

Status: COMPLETE
Work area: `experiments/`

## Objective

Validate frozen K endpoint locks and prefix reuse with native upstream concurrent admission, chunked prefill and overlapping decode under CPU-only controlled execution.

## Inputs

T007-K final Runner/fixture/Oracle, native Rust inspector and sparse KVArena; upstream Scheduler, PrefillAdder, ChainPrefillBudget, ChainAllocator, Req checkpoint/release and window retirement.

## Completion

Pass a small real concurrent lifecycle closure before running E/F sends 760–799. Preserve prior cache protection by replaying sends 0–759 only if no restorable native snapshot exists. Record exact matches, admissions/defer reasons, active and batch counts, chunk/decode progress, capacity, reclaims, ownership, protection and cleanup. Publish concise code/evidence reviews and freeze/tag.

## Result

Small native closure passed on CPU: two Req lifecycles overlapped; PrefillAdder formed batch sizes 1 and 2, continued a long input through 2048-token chunks, and one new prefill ran while an existing request decoded. Both requests completed; request rows, endpoint protection, allocator accounting, and current owner mappings returned clean.

Formal last-round results: E/F each completed 40/40 requests with every first-business match equal to the independent Oracle in Full and joint. Active peak was 6. Native Decode retractions: 3 E / 5 F, all restored fit and requeued work progressed. Final-round joint victim counts: 142 E / 180 F. Arena plus sink peak equaled the 15,911,919,616 B arena in both cells. All request rows and endpoint-protection state were returned with no allocator or mapping-owner errors. Full detailed counts and raw evidence hashes are in `/cache/tmp/sglang-1.0/review-evidence-<final-commit>.txt`.

## Remaining

Complete; see the final review files and tagged commit.

## T007-L-R1 offline Prefill audit

Read only the frozen formal JSONs from L commit `45b2f2ba46d6c124dcbb4ecd07aada199b620a7e`; no cache/workload was rerun. Reproducible interval accounting: `experiments/t007-l-concurrent-admission/audit_prefill_recomputation.py`.

| Cell | Actual Prefill | Ideal | Extra | Recomputed Oracle history | Repeated new Prompt | Re-prefilled Decode output |
|---|---:|---:|---:|---:|---:|---:|
| E | 55,535 | 51,200 | 4,335 (8.4668%) | 0 | 3,840 | 495 |
| F | 45,619 | 41,000 | 4,619 (11.2659%) | 0 | 4,100 | 519 |

All 40 first-business matches retain the frozen Full/joint hits (E 24,064; F 24,319). No cached Oracle-history token was Prefilled again. E's cited `495` is specifically Decode-output re-prefill; it omits three repeated 1,280-token new-Prompt suffixes (3,840), so it is not total Prefill overhead. F's `4,619` is total overhead: four repeated 1,025-token Prompt suffixes (4,100) plus 519 Decode tokens.

| Cell / RID / send | Decode already forwarded | Initial Prefill intervals | Re-admission start | Re-admission Prefill intervals |
|---|---:|---|---:|---|
| E c05 / 765 | 162 | [24064,25344) | 24064 | [24064,25506) |
| E c25 / 785 | 195 | [24064,25344) | 24064 | [24064,25539) |
| E c30 / 790 | 138 | [24064,25344) | 24064 | [24064,25482) |
| F c05 / 765 | 174 | [24319,25338), [25338,25344) | 24319 | [24319,25518) |
| F c16 / 776 | 62 | [24319,25344) | 24319 | [24319,25406) |
| F c21 / 781 | 56 | [24319,25344) | 24319 | [24319,25400) |
| F c25 / 785 | 158 | [24319,25344) | 25344 | [25344,25502) |
| F c30 / 790 | 69 | [24319,25344) | 24319 | [24319,25413) |

Evidence SHA256: E `fd533244720ebade8e3f89e068b4436f99d16e3b8b859794ba5b2523ea25a7aa`; F `81dad7761154eb2c73e8eea405c9a2ef0cd09d287b426c1577ac36532c09aabd`. Paths: `/data/tmp/T007/T007-L-20261217/E-full-attempt7/full-E.json` and `/data/tmp/T007/T007-L-20261217/F-full/full-F.json`.

Evidence-language correction: `NO_TOKEN` is the observed PrefillAdder admission rejection result; the JSON does not establish that each rejection was caused specifically by exhausting the chunk token budget. Do not make that causal attribution. `overlap_ticks` (E 119, F 124) increments once per active Req in the decode loop, not once per scheduler cycle. Transient cross-client lock-handoff peak remains UNKNOWN because L did not persist the per-handoff peak field.
