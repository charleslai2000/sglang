---
paths:
  - "**/*.py"
---

# Use `msgspec.Struct`, not `@dataclass`

Define data containers as `msgspec.Struct`. Do not add new
`dataclasses.dataclass` or `attrs` containers; they weaken strict type checking
and do not translate cleanly to multi-language support.

```python
import msgspec

class LoadSnapshot(msgspec.Struct):
    dp_rank: int = 0
    tokens: list[int] = []
```

Methods and class constructors belong on the Struct when needed. This applies to
new code; existing dataclasses are grandfathered and may be migrated while the
file is already being edited, not in drive-by sweeps.
