# Plan — T007-G

Status: DONE

## Established

- Baseline HEAD is `993aab1ef4857303618badc44f8266fa1b7876f1`.
- The shared torch-sys generated source is restored to SHA256 `029a25dbc9429277ba03c1b516ee4ce78671e8c620597beaf602647fccb13208`.
- Frozen T007-F ON E/F JSON and Inspector binary are available under `/data/tmp/T007/T007-F-20261216/`; Inspector SHA256 is `67ad2f3f39ce36b86fa42aeb7468d09b5eb2660e94629206ba74ca67fca90f3d`.
- Frozen ON rows first report Full shortfalls at E send697 and F send698; the existing rows do not identify direct victims in those sends.
- T007-F is complete and has been removed from the active frontier.
- T007-G focused serial replays directly link the E send697 255-slot Full victim to c16 round16's simulated forwarded output; at send698 the Full LRU walk evicts c19's unlocked previous Finished path, including a 1,023-slot Full+SWA leaf and a 255-slot Full+SWA output leaf. E/F first lose joint reuse at send699; subsequent E requests show Full hits can persist while SWA path hits remain zero.
- E/F Full=1,123,829, SWA=52,480 800-request runs preserve Full and joint hit exactly equal to Oracle for all 20 rounds. They have zero Full capacity shortfalls; SWA shortfalls/reclaims continue without losing required joint prefixes. This CPU-only pair uses 17,804,730,368 logical KV bytes, 1,887,436,800 above the original budget.
- Exact endpoint working sets peak at 1,023,953 Full tokens and 51,120 dual-window SWA tokens; the conservative instantaneous bounds are 1,049,553 and 52,144. The Full counterfactual fits those bounds; the original 893,429 Full pool does not fit late-round Full residency.
- All new replays validate all request identities against frozen T007-D and assert allocator/tree ledger/protected/request ownership after every release. Physical slot dedup and ledger reconciliation are recorded at the critical scenes.
- The shared torch-sys generated source is restored and verified at its original SHA. No production cache code, default, capacity policy, or scheduler was changed.

## Result and evidence

See `/cache/tmp/sglang-1.0/review-code-<final-commit>.txt` for the complete task net diff and call chain, and `/cache/tmp/sglang-1.0/review-evidence-<final-commit>.txt` for compact results, causal evidence, hashes, and limitations.
