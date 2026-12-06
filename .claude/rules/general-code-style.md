---
paths:
  - "**/*.py"
---

# General Code Style

- Prefer pure functions and immutable values; mutate only when necessary.
- Compute values derived from immutable constructor/configuration inputs once at the appropriate initialization boundary.
- Keep functions focused (roughly <100 LOC) and files cohesive (roughly <2k LOC); split when a meaningful boundary exists.
- Keep orchestration readable as pseudocode and move detail into named helpers.
- Avoid mixins; use explicit composition or functions.
- Prefer protected methods by default; expose only actual caller-facing APIs.
- Prefer keyword arguments for calls with two or more parameters.
- Pass only the values a callee needs, not a large mutable owner object; where a large object is necessary, treat it read-only and return results for its owner to assign.
