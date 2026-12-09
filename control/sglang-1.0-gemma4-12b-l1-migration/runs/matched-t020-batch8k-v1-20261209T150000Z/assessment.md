# Matched T020 batch b32 / input 8,192 / output 128

- Active v1.0 worktree HEAD `fba6044442`; official GGUF, Humming + CTA2, fused Q6_K head, FP8 E5M2, Full=294,912, SWA=51,200, chunk=512, fraction .94, Triton attention, decode graph full bs32, prefill graph disabled, L1 only. 32 distinct random 8K prompts (0% cache hit), 128 outputs.
- Official batch result: latency 101.6187 s, output throughput **1,325.19 tok/s** (steady 1,305.73), input throughput 2,660.61 tok/s; no early stops. Historical T020 b32/8K was 1,052.5 tok/s. Configuration differs by active CTA2/fused Q6_K head and the absent FA2 ragged extend route, so no causal gain claim.
- Nsys: 127 decode steps/105,784 kernels; audit 40 SWA and 8 Full layer attention launches per step; trace period 24.025 ms/step, kernel sum 24.046. Humming 9.467 ms, SWA attention 7.402, Full attention 2.964, fused head 2.199, reduce .420 ms/step. Actual scheduler decode used CUDA Graph. The long random prompt prefill completed successfully with the 512-token chunk.
- Wrapper exited 0; `.nsys-rep` parsed successfully, server/client stopped, GPU idle/lock free. Raw logs, benchmark output and `analysis.json` retained.
