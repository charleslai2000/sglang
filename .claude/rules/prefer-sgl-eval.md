---
paths:
  - "test/**/*.py"
  - "benchmark/**/*.py"
---

# Prefer the SGLang evaluation harness

For supported model quality/evaluation comparisons, prefer the repository's
`sgl-eval` harness and its pinned dataset/scoring protocol rather than ad hoc
custom scoring. If the task requires a frozen legacy scorer, preserve its exact
protocol and identify the deviation explicitly; do not silently mix results.
