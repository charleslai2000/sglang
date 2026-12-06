---
paths:
  - "python/sglang/srt/**/*.py"
---

# Mutate ScheduleBatch fields out of place

Never mutate a `ScheduleBatch` direct field in place. Build a replacement value
and rebind the field instead:

```python
self.reqs = self.reqs + other.reqs
self.seq_lens = self.seq_lens + 1
lens = self.extend_lens[:]
lens[i] -= encoder_len
self.extend_lens = lens
```

This preserves snapshots held by overlap scheduling and ensures derived values
are recomputed when fields are rebound. Intended mutation of penalizer buffers,
CUDA graph static buffers, `ForwardBatch` fields, and attention-backend metadata
is outside this rule.
