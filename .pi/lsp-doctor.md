# LSP Doctor Report

- Generated: 2026-10-18T05:44:51.560Z
- Workspace: /home/ubuntu/workspaces/3rdparty/sglang-hicache
- Global config: /home/ubuntu/.pi/agent/settings.json
- Project config: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi/settings.json
- LSP enabled: true
- LSP hook mode: agent_end
- Python provider: pyright
- Formatter enabled: true
- Formatter hook mode: write
- Analyzer enabled: true
- Analyzer hook mode: agent_end

## Configured server overrides

- clangd: {"command":"/usr/bin/clangd-18","args":["--background-index","--compile-commands-dir=/data/sglang-hicache/cache/compile-db","--index-file=/data/sglang-hicache/cache/clangd/index.idx"],"rootMarkers":[".git"]}
- markdown: {"command":"/home/ubuntu/.cargo/bin/markdown-oxide","args":[]}
- pyright: {"command":"/home/ubuntu/.local/node-v22.23.2-linux-x64/bin/pyright-langserver","args":["--stdio"],"rootMarkers":[".pi/pyrightconfig.json","pyproject.toml","setup.py","requirements.txt","pyrightconfig.json",".git"]}
- rust-analyzer: {"command":"/home/ubuntu/.cargo/bin/rust-analyzer","args":[],"env":{"RUSTUP_TOOLCHAIN":"1.92-x86_64-unknown-linux-gnu"}}

## Configured formatter overrides

- None

## Configured analyzer overrides

- None

## File checks

### .pre-commit-config.yaml

- Candidate servers: yaml-ls
- Candidate formatters: biome, prettier
- Candidate analyzers: semgrep
- Active/initialized servers: none
- LSP status: responded
- Diagnostics: 0
- Diagnostic preview: none
- Analyzer status: unavailable

### AGENTS.md

- Candidate servers: markdown
- Candidate formatters: rumdl, prettier
- Candidate analyzers: semgrep, markdownlint, lychee, slopgrep, zippy
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache
- LSP status: responded
- Diagnostics: 0
- Diagnostic preview: none
- Analyzer status: unavailable

### CODE_OF_CONDUCT.md

- Candidate servers: markdown
- Candidate formatters: rumdl, prettier
- Candidate analyzers: semgrep, markdownlint, lychee, slopgrep, zippy
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache
- LSP status: responded
- Diagnostics: 0
- Diagnostic preview: none
- Analyzer status: unavailable

### README.md

- Candidate servers: markdown
- Candidate formatters: rumdl, prettier
- Candidate analyzers: semgrep, markdownlint, lychee, slopgrep, zippy
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache
- LSP status: responded
- Diagnostics: 2
- Diagnostic preview:
  - INFO [93:176] Unresolved Reference used 2 times
  - INFO [95:133] Unresolved Reference used 2 times
- Analyzer status: unavailable

### test/README.md

- Candidate servers: markdown
- Candidate formatters: rumdl, prettier
- Candidate analyzers: semgrep, markdownlint, lychee, slopgrep, zippy
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache
- LSP status: responded
- Diagnostics: 5
- Diagnostic preview:
  - INFO [5:95] Unresolved Reference used 2 times
  - INFO [6:129] Unresolved Reference used 2 times
  - INFO [10:333] Unresolved Reference used 2 times
  - INFO [81:83] Unresolved Reference
  - INFO [95:9] Unresolved Reference used 2 times
- Analyzer status: unavailable

### test/registered/README.md

- Candidate servers: markdown
- Candidate formatters: rumdl, prettier
- Candidate analyzers: semgrep, markdownlint, lychee, slopgrep, zippy
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache
- LSP status: responded
- Diagnostics: 2
- Diagnostic preview:
  - INFO [11:75] Unresolved Reference used 2 times
  - INFO [23:5] Unresolved Reference used 2 times
- Analyzer status: unavailable

### test/registered/xpu/test_breakable_cuda_graph.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 6
- Diagnostic preview:
  - ERROR [14:6] Import "sglang.srt.utils" could not be resolved
  - ERROR [15:6] Import "sglang.test.ci.ci_register" could not be resolved
  - ERROR [16:6] Import "sglang.test.test_utils" could not be resolved
  - ERROR [49:14] Import "sglang.srt.model_executor.runner_backend_utils.breakable_cuda_graph.breakable_cuda_graph" could not be resolved
  - ERROR [213:14] Import "sglang.srt.model_executor.runner_backend_utils.breakable_cuda_graph.breakable_cuda_graph" could not be resolved
- Analyzer status: unavailable

### test/registered/xpu/test_deepseek_ocr.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 6
- Diagnostic preview:
  - ERROR [14:6] Import "sglang.srt.managers.schedule_batch" could not be resolved
  - ERROR [15:6] Import "sglang.srt.models.deepseek_ocr" could not be resolved
  - ERROR [16:6] Import "sglang.srt.utils" could not be resolved
  - ERROR [17:6] Import "sglang.srt.utils.hf_transformers" could not be resolved
  - ERROR [18:6] Import "sglang.test.ci.ci_register" could not be resolved
- Analyzer status: unavailable

### test/registered/xpu/test_deepseek_ocr_2_olmbench.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 3
- Diagnostic preview:
  - ERROR [21:6] Import "sglang.srt.utils" could not be resolved
  - ERROR [22:6] Import "sglang.test.ci.ci_register" could not be resolved
  - ERROR [23:6] Import "sglang.test.test_utils" could not be resolved
- Analyzer status: unavailable

### test/run_suite.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 2
- Diagnostic preview:
  - ERROR [10:6] Import "sglang.test.ci.ci_register" could not be resolved
  - ERROR [16:6] Import "sglang.test.ci.ci_utils" could not be resolved
- Analyzer status: unavailable

### test/srt/models/test_inkling_per_expert_sync.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 1
- Diagnostic preview:
  - ERROR [22:8] Import "sglang.srt.models.inkling" could not be resolved
- Analyzer status: unavailable

### tools/expert_pack/__init__.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 0
- Diagnostic preview: none
- Analyzer status: unavailable

### tools/expert_pack/build.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 0
- Diagnostic preview: none
- Analyzer status: unavailable

### tools/expert_pack/format.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 21
- Diagnostic preview:
  - ERROR [264:55] "object" is not iterable
  "__iter__" method not defined
  - ERROR [265:22] Argument of type "object" cannot be assigned to parameter "layer" of type "int" in function "__init__"
  "object" is not assignable to "int"
  - ERROR [265:22] Argument of type "object" cannot be assigned to parameter "expert" of type "int" in function "__init__"
  "object" is not assignable to "int"
  - ERROR [265:22] Argument of type "object" cannot be assigned to parameter "role" of type "str" in function "__init__"
  "object" is not assignable to "str"
  - ERROR [265:22] Argument of type "object" cannot be assigned to parameter "dtype_id" of type "int" in function "__init__"
  "object" is not assignable to "int"
- Analyzer status: unavailable

### tools/expert_pack/kimi_ggml.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 0
- Diagnostic preview: none
- Analyzer status: unavailable

### tools/expert_pack/prepare_deepseek_pack.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 6
- Diagnostic preview:
  - ERROR [165:24] Argument of type "object" cannot be assigned to parameter "args" of type "StrPath" in function "__new__"
  Type "object" is not assignable to type "StrPath"
    "object" is not assignable to "str"
    "object" is incompatible with protocol "PathLike[str]"
      "__fspath__" is not present
  - ERROR [165:24] Argument of type "object" cannot be assigned to parameter "args" of type "StrPath" in function "__init__"
  Type "object" is not assignable to type "StrPath"
    "object" is not assignable to "str"
    "object" is incompatible with protocol "PathLike[str]"
      "__fspath__" is not present
  - ERROR [166:21] Argument of type "object" cannot be assigned to parameter "args" of type "StrPath" in function "__new__"
  Type "object" is not assignable to type "StrPath"
    "object" is not assignable to "str"
    "object" is incompatible with protocol "PathLike[str]"
      "__fspath__" is not present
  - ERROR [166:21] Argument of type "object" cannot be assigned to parameter "args" of type "StrPath" in function "__init__"
  Type "object" is not assignable to type "StrPath"
    "object" is not assignable to "str"
    "object" is incompatible with protocol "PathLike[str]"
      "__fspath__" is not present
  - ERROR [167:23] Argument of type "object" cannot be assigned to parameter "args" of type "StrPath" in function "__new__"
  Type "object" is not assignable to type "StrPath"
    "object" is not assignable to "str"
    "object" is incompatible with protocol "PathLike[str]"
      "__fspath__" is not present
- Analyzer status: unavailable

### tools/expert_pack/prepare_kimi_manifest.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 0
- Diagnostic preview: none
- Analyzer status: unavailable

### tools/expert_pack/prepare_kimi_pack.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 0
- Diagnostic preview: none
- Analyzer status: unavailable

### tools/expert_pack/validate.py

- Candidate servers: pyright
- Candidate formatters: ruff, uv
- Candidate analyzers: semgrep, ruff-check, sloppylint
- Active/initialized servers: /home/ubuntu/workspaces/3rdparty/sglang-hicache/.pi
- LSP status: responded
- Diagnostics: 0
- Diagnostic preview: none
- Analyzer status: unavailable
