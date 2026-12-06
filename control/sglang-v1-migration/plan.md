# M01 Plan

Status: complete; awaiting architectural disposition. This goal remains frozen after the research package; any implementation is a new authorized goal.

## Established result
- Target v1.0.0 tag resolves to `168f85b3a1d85935da845cef2dd7fdd777329db1`.
- Research source snapshot is `5738f015184285d9f1cf94dcda55d404bf1cbf35`; documentation-only closeout commit `ead95d6e64` is pushed and synced to origin. Opt and E4B refs and ancestry are recorded in the report.
- Recommendation: functional port by subsystem to v1.0.0, not wholesale merge or blind replay. Extent storage and radix factories are usable extension boundaries; KV dtype and Gemma Full/SWA per-layer dispatch are not demonstrated as complete OOT plugin seams in v1.0.
- Hardware/dependency evidence distinguishes installed SM86 runtime from release-pinned cu13 packages; SM70 is a separate unqualified target.
- No migration, test, installation, GPU run, or new worktree was performed. GPU is idle and project lock free.
- Existing T021.2/T020 L1 results are preserved as historical regression references, not rerun.

## Decisive frontier
M01 report is committed/pushed and ready for architecture review. Do not execute proposed migration sequencing until a new implementation goal is explicitly authorized.
