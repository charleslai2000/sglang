# Upstream Maintenance Discipline

The migration baseline is frozen to official SGLang v1.0.0 at
`168f85b3a1d85935da845cef2dd7fdd777329db1`. Do not merge/rebase the work branch
onto `upstream/main` or retarget this Goal to another release. A future baseline
change requires a new explicitly scoped Goal.

When solving a demonstrated defect on this baseline, an upstream fix may be
cherry-picked, minimally backported, or adapted after checking interface drift.
The candidate must explain a current, concrete failure; do not import unrelated
changes merely to keep up with upstream. Prefer the smallest independent fix,
with regression coverage and the authorized acceptance gate. Record the source
commit and PR when borrowing code; distinguish it from project-owned changes.

Keep transient run data out of commits and preserve durable Goal/Plan/Task and
report records. Push only authorized work on `v1.0-3090-gemma4`; preserve the separation
between the existing Fork `origin` and the SGLang `upstream` remote.
