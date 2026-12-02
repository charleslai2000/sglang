# Gemma4 12B — model quality qualification (T021)

Freeze the L1 performance tree (`9cc7b886cb`, tag `gemma4-12b-3090-l1-v1.0`) and
qualify the **model quality** of the optimized serving path against two independent
references, on the same official QAT Q4_0 checkpoint.

Pause all performance optimisation for the duration of this Goal. The only code
changes allowed are test/diagnostic plumbing that cannot alter the served numerics.
