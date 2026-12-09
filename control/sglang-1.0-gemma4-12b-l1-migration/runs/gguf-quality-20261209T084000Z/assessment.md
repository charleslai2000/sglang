# Frozen T021.2 first-32 prompt run on official GGUF — invalid protocol attempt

- Fixture: `../w4a16-20261208/t0212-32-frozen.json`, SHA256 `587c6a355062229429806697f979dfc0c0847959bed0f7919b45fd31fe38240d`.
- Active route: official Q4_0 GGUF with Humming, BF16 KV, eager decode, default Radix cache. Server reached startup; Full=65,536, SWA=40,960; all 32 `/generate` requests returned HTTP 200. Service shutdown completed; GPU 1 MiB/0%, lock free, port 30584 closed.
- **Do not use this as a T021.2 quality score.** The improvised runner diverged from the frozen evaluation protocol: it capped completions at 128 tokens rather than the established 1,024-token limit and omitted stop strings `Question:` / `<eos>`. All 32 responses ended with `finish_reason=length`, none completed a final answer; an initial letter extraction is meaningless. The recorded 4/32 from the naive letter parser is discarded.
- Runner `../w4a16-20261208/run-gguf-quality-32.sh` has been corrected to the historical 1,024-token greedy protocol, stop strings, and final-answer parser for the next attempt. Do not infer a model regression from this attempt.
