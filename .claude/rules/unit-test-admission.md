---
paths:
  - "test/**/*.py"
---

# Unit Test Admission Criteria

Every test case must answer: "what future diff would turn this case red?" If the only answer is "editing the test itself", delete it.

A new unit test must be one of:

1. **Bug regression.** Guards an actual bug (CI failure, issue, incident). Verify it fails before the fix and passes after. Describe black-box behavior in the docstring. For concurrency bugs, reproduce the exact interleaving deterministically; probabilistic stress without a buggy-code reproducer has no guard value.
2. **Derived property.** Pins down a conclusion requiring reasoning: boundary/alignment math, invariants, protocol semantics, FIFO fairness, idempotency, or round-trip behavior.
3. **Critical-path bookkeeping.** Defends completeness/lifecycle/serialization conventions easy to break by forgetting to sync, such as registry completeness.

Do not add happy-path tautologies, mirror tests, or probabilistic stress that cannot reproduce the claimed failure. A case that looks like a mirror may still be necessary if deleting it leaves a silent failure path no other test covers. Keep checks for external-spec literals and completeness/negative-branch contracts; remove assertions that echo isolated implementation output without an independent guard value.

For each case ask: "Which bug escapes if I delete this test?" If there is no concrete answer, delete it. Prefer one strong test per distinct failure mode.

Test mechanics (placement, CI registration, fixtures) are covered by
[`write-sglang-test`](../../.agents/skills/write-sglang-test/SKILL.md).
