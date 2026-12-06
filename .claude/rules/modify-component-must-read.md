# Must-Read Skills Before Modifying Components

Before modifying these components, read the listed skill first:

- **Speculative decoding** (`python/sglang/srt/speculative/`, related attention backends, scheduler accumulators, IPC fields, observability metrics, or CLI flags) → [`speculative-naming`](../../.agents/skills/speculative-naming/SKILL.md).
- **`Scheduler` / `TokenizerManager` / `ModelRunner` constructors** (`python/sglang/srt/managers/scheduler.py`, `python/sglang/srt/managers/tokenizer_manager.py`, `python/sglang/srt/model_executor/model_runner.py`) or **any frozen core file** → [`large-class-style`](../../.agents/skills/large-class-style/SKILL.md).
- **Environment variables** (adding/renaming/reviewing `SGLANG_*`, migrating `SGL_*`, or editing `python/sglang/srt/environ.py`) → [`env-var-conventions`](../../.agents/skills/env-var-conventions/SKILL.md).
- **Scripted runtime** → [`scripted-runtime-notes`](../../.agents/skills/scripted-runtime-notes/SKILL.md).
- **Kernel API/registry/test/benchmark placement or optimization** → [`kernel-organization`](../../.agents/skills/kernel-organization/SKILL.md), plus the relevant add-kernel skill.
- **New or modified SGLang tests** → [`write-sglang-test`](../../.agents/skills/write-sglang-test/SKILL.md).
