# Plan — T007-G

Status: ACTIVE

## Established

- Baseline HEAD is `993aab1ef4857303618badc44f8266fa1b7876f1`.
- The shared torch-sys generated source is restored to SHA256 `029a25dbc9429277ba03c1b516ee4ce78671e8c620597beaf602647fccb13208`.
- Frozen T007-F ON E/F JSON and Inspector binary are available under `/data/tmp/T007/T007-F-20261216/`; Inspector SHA256 is `67ad2f3f39ce36b86fa42aeb7468d09b5eb2660e94629206ba74ca67fca90f3d`.
- Frozen ON rows first report Full shortfalls at E send697 and F send698; the existing rows do not identify direct victims in those sends.
- T007-F is complete and has been removed from the active frontier.

## Active work

1. Build isolated analysis/instrumentation around the frozen Inspector; do not edit the shared torch-sys registry or production eviction logic.
2. Correct causal labels and add post-release ownership/allocator/ledger conservation to new runs.
3. Capture a bounded E/F 695–705 scene with direct Rust/Python eviction events and Inspector path evidence.
4. Run the two 800-request Full=1,123,829 counterfactuals; reconcile per-round usage and offline working-set bytes.
5. Produce the two review files, final commit, independent annotated tag, and verify remote state.
