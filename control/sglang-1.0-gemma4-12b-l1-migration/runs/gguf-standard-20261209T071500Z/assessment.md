# Standard prompt parity — 2026-12-09

- Checkpoint: official Gemma4 12B Q4_0 GGUF, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- Reference: llama.cpp same GGUF, same chat-template-derived prompt token IDs, `/completion` with `cache_prompt=false`, greedy (`temperature=0`, `top_k=1`), GPU layers 99. SGLang: eager, Humming enabled, BF16 KV, `max_total_tokens=65536`, static fraction .96, SWA pool 40,960, max requests 1, Radix disabled.
- SGLang log confirms Full BF16 KV `#tokens: 65536` (1.00 GB combined K+V) and SWA `#tokens: 40960` (12.50 GB combined K+V). This was an eager **BF16 correctness** run, not FP8 capacity acceptance; it establishes the requested configuration for standard prompts only. No diagnostic tensor dump or memory snapshots enabled.
- Prompt IDs and generated IDs were recorded in `prompts.json`, `llama-results.json`, `paired-results.json`.

| Prompt | Prompt tokens | Generated tokens (llama.cpp / SGLang) | Exact token-ID parity |
|---|---:|---:|---|
| 1 — arithmetic | 28 | 3 / 3 | PASS |
| 2 — France capital | 27 | 32 / 32 | PASS |
| 3 — sunlight | 23 | 29 / 29 | PASS |

All three output token sequences are exactly equal. This establishes greedy output parity between the two implementations for these three fixed short prompts; it is not a broader quality suite or logits-level equivalence claim. Run completed at 2026-12-09 06:06:20 UTC; owned services stopped, ports 30381/30382 closed, GPU returned to 1 MiB / 0%.
