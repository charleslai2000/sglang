# Pi project configuration

See [`AGENTS.md`](AGENTS.md) for rules on what belongs in `.pi/`. This directory
contains project-scoped Pi settings and tooling notes for the SGLang v1.0.0
migration worktree on `v1.0-3090-gemma4`.

- `settings.json`: LSP servers. clangd paths are scoped to this repository's
  `.pi/compile-db` and `.pi/clangd`; create the compile database locally if
  semantic C++/CUDA support is needed.
- `pyrightconfig.json`: project include paths and the isolated
  `/home/ubuntu/venvs/sglang-v1.0-m02` environment.
- `lsp-acceptance-2026-10-17.md` and `lsp-doctor.md`: migrated historical
  reports from `sglang-hicache`, not validation of this repository. Re-run
  checks against this checkout before treating any status as current.

The historical `sglang-hicache` worktree is kept separate. No old
workspace-specific compile database, clangd index, source state, or environment
path is reused here.
