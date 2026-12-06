---
paths:
  - "**/*.py"
  - "**/*.cu"
  - "**/*.cuh"
  - "**/*.cpp"
  - "**/*.h"
  - "**/*.rs"
---

# Comment Style

Comments and docstrings justify their existence by preserving facts a reader
cannot recover cheaply from code: cross-boundary constraints, units/layout,
source of a hardware or measured constant, workaround retirement conditions,
semantic contracts, or otherwise opaque structure. Do not add prose that merely
restates code, history, review attribution, or an unowned TODO.

For comment-only edits, do not delete one-line comments: their role cannot be
judged without broader context. Condense multi-line restatements/history, while
preserving any non-recoverable constraint. Attach comments to the line they
constrain; when changing that line, update or remove its comment.

Keep comments brief (usually one or two lines), ASCII English, and use only
`TODO(<owner-or-issue>)` for owned planned work. Do not introduce `FIXME`,
`XXX`, or `HACK` tags. API docstrings and Doxygen blocks remain appropriate on
public/user-facing contracts, extension points and exported native APIs; avoid
Args/Returns boilerplate on private helpers.
