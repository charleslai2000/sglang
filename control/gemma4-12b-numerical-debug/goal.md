# Gemma4 12B MMLU-Pro 数值偏差定位（T021.1）

## Authority and scope

T021 is complete and remains closed. This is a new follow-on investigation against its frozen release `9cc7b886cb` / `gemma4-12b-3090-l1-v1.0`; the current repository HEAD contains only the T021 report/control closeout after that frozen code. Performance and tier-cache optimisation remain paused. The authorized work is read-only diagnosis first, followed only by a narrowly evidenced correctness fix to the frozen optimization path and its necessary regression tests. Never lower precision or modify the frozen release reference itself; any fix is a proposed post-freeze patch.

Use the official common 840-item MMLU-Pro set. Select 16 representative samples, prioritizing items where llama.cpp A is correct and stock SGLang B is wrong; keep exact source item IDs and generations. Compare A and SGLang on byte-identical token-ID sequences under c1, eager, disabled Radix reuse, and matched FP16 KV where supported. Reuse the T018 independent FP32 Linear Oracle; if discrepancy is material, identify the first divergent layer and verify the implicated operator independently before assigning cause. Then, for optimization path C, replay fixed token sequences under c1/c32 and eager/graph and detect slot/state contamination. Only fix a defect established by this evidence.

After any justified fix, rerun the common 840-item comparison using the original official prompts, decoding, scorer and item intersection (not a full benchmark suite); report paired differences/uncertainty and ensure no relaxed acceptance criterion. Deliver reproducible evidence and commit/push the report, harness and supported code/test changes.

## Exclusions

No performance tuning, tier/cache redesign, benchmark-wide repetition, reduced precision, altered evaluator/scorer, unsupported echo-logprob method, or blanket equivalence claim. No cause is assigned from A-vs-SGLang scores alone because the engines differ.

## Completion

Complete the 16-item same-token numerical comparison and diagnosis; exercise the frozen optimized path at c1/c32 eager/graph with fixed sequences; either establish and repair a concrete defect and rerun paired 840, or document the evidence-supported non-defect/unresolved conclusion. Commit and push the report, reproducible scripts and any narrowly justified fix/tests; update task, plan, and frontier.
