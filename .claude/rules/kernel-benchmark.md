---
paths:
  - "python/sglang/kernels/**/*.py"
  - "python/sglang/jit_kernel/**/*.py"
  - "sgl-kernel/**/*.py"
  - "test/**/*kernel*"
  - "benchmark/**/*kernel*"
---

# Kernel benchmark discipline

For kernel performance claims, benchmark the candidate against the existing
implementation under matched inputs, device, compilation state, and measurement
method. Separate compilation/warmup from steady-state timing, report correctness
and the measured shape/dtype/layout, and retain a reproducible command or
artifact. Do not infer end-to-end service gains from isolated kernel timing.
