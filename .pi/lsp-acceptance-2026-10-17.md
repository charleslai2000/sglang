# Pi LSP repository acceptance — 2026-10-17

This supplemental report records real calls made via the active Pi `functions.lsp` tool. It does not modify production source or project configuration. Existing dirty worktree was preserved.

## Results

| Area | Status | Evidence / limitation |
|---|---|---|
| Tool Schema / invocation | PASS | Minimal `documentSymbol` request on `README.md` succeeded. Earlier failures were due to caller-supplied irrelevant generic fields; current correct operation-specific arguments work. No extension fix needed. |
| Markdown symbols | PASS | README symbols returned: News, About, Getting Started, Benchmark and Performance, Adoption and Sponsorship, Contact Us, Acknowledgment. |
| Markdown diagnostics | PARTIAL | Two INFO unresolved-reference diagnostics at README lines 93, 95. Definition/references for a real link or heading not yet tested. |
| Python symbols | PASS | `python/sglang/srt/models/deepseek_v2.py` returned detailed symbols. |
| Python semantic navigation | PASS | Definition for `hidden_size` resolved to parameter line 264; references found 10 occurrences across 4 files; hover returned `(parameter) hidden_size: int`. |
| Python diagnostics/environment | PARTIAL | Real diagnostics contain unresolved torch/aiter imports and many real type errors. Actual venv/interpreter/sys.path/importability still not verified. |
| Rust symbols/diagnostics | PARTIAL | `rust/sglang-server/src/lib.rs` returned symbols and zero diagnostics. Definition/references and comparison to cargo check not done; backend provenance not independently checked. |
| C++ | PARTIAL | `Eval.cpp` and `List.cpp` symbols/diagnostics work only via explicitly labeled `Fallback provider: tree-sitter`; semantic clangd not established. Definition/references/hover on Eval.cpp returned no result. |
| CUDA | FAIL | `.cu` and `.cuh` probes report unsupported/no active LSP server; diagnostics: `No LSP for .cu`. |
| Formatter/analyzer | NOT RUN | No safe temp file/hook event test performed this turn. |

## Actual Pi calls and concise responses

```json
{"operation":"documentSymbol","filePath":"README.md"}
```
Response: seven README sections (listed above).

```json
{"operation":"diagnostics","filePath":"README.md"}
```
Response: `INFO [93:176] Unresolved Reference used 2 times`; `INFO [95:133] Unresolved Reference used 2 times`.

```json
{"operation":"documentSymbol","filePath":"python/sglang/srt/models/deepseek_v2.py"}
{"operation":"goToDefinition","filePath":"python/sglang/srt/models/deepseek_v2.py","line":263,"character":29}
{"operation":"findReferences","filePath":"python/sglang/srt/models/deepseek_v2.py","line":263,"character":29}
{"operation":"hover","filePath":"python/sglang/srt/models/deepseek_v2.py","line":263,"character":29}
```
Responses: symbol hierarchy; definition at line 264; 10 references in 4 files; `(parameter) hidden_size: int`.

```json
{"operation":"documentSymbol","filePath":"rust/sglang-server/src/lib.rs"}
{"operation":"diagnostics","filePath":"rust/sglang-server/src/lib.rs"}
```
Responses: symbols including `Server`/`start`/methods; `No diagnostics.`

```json
{"operation":"documentSymbol","filePath":"python/sglang/srt/utils/cupti_range/Eval.cpp"}
{"operation":"diagnostics","filePath":"python/sglang/srt/utils/cupti_range/Eval.cpp"}
```
Responses explicitly labeled `Fallback provider: tree-sitter`, with symbols and no diagnostics. This is syntax fallback, not clangd semantic validation.

```json
{"operation":"documentSymbol","filePath":"python/sglang/kernels/ops/diffusion/ext/hunyuan3d_rasterizer/rasterizer_gpu.cu"}
{"operation":"diagnostics","filePath":"python/sglang/kernels/ops/diffusion/ext/hunyuan3d_rasterizer/rasterizer_gpu.cu"}
{"operation":"documentSymbol","filePath":"python/sglang/kernels/aot/csrc/quantization/gguf/vecdotq.cuh"}
```
Responses: operation unsupported/no LSP for `.cu` / `.cuh`.

## Configuration/evidence noted (not fully re-audited)

Earlier static inspection found `/data/sglang-hicache/cache/compile-db/compile_commands.json` with four CUPTI `.cpp` entries and `cuda-probes.json` containing two `.cu` probe commands with `--cuda-gpu-arch=sm_86`. This session did not establish that active clangd reads these commands. Actual Python environment/importability, Rust Cargo check, Markdown links navigation, formatter/analyzer execution, and C++/CUDA semantic backend initialization remain follow-up checks.

No extension/source/config changes were made. The active Pi LSP wrapper did support the minimal operation-specific call, so the claimed schema mismatch was not reproduced with correct usage.
