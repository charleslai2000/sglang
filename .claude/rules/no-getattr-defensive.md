---
paths:
  - "**/*.py"
---

# Avoid defensive `getattr` / `hasattr`

Over-defensive `getattr(obj, "field", default)` and `hasattr(obj, "field")` hide
errors and defeat strict type checking. If a field is guaranteed, access it
directly. Prefer `isinstance` to narrow union types, or initialize optional
fields to `None` and check for `None` explicitly.

```python
revision = server_args.revision
```

Do not silently provide defaults for required fields; a missing or renamed field
should fail visibly.
