# Q6_K dispatch verification status

The restored dispatch in `gguf.py` selects the fused Q6_K path only for CUDA BF16 activations, uint8 packed weights, vocab rows >=131072 and batches 16..64. Therefore M=1 is intentionally native MMVQ; M=16 and M=32 are fused candidates. If the fused helper returns `None`, the fallback dequantizes 8192 rows at a time using the SGLang bundled Q6_K output layout helper, then performs BF16 GEMM.

This run produced no Q6_K fused dispatch evidence: the standard short prompts used greedy decode M=1, and the LM-head head path was not observed through a kernel trace. M=16/M=32 numerical/oracle and dispatch tests remain unverified. Do not count this as Q6_K acceptance.
