# Pi Project Directory Rules

This file governs use of `.pi/` in this repository. It supplements, and does not override, root `AGENTS.md` or `control/AGENTS.md`.

## Scope and placement

1. `.pi/` contains Pi project settings, LSP/tool configuration, and concise documentation about those settings. It is not a Goal/Plan/Task store and not a location for implementation, experiments, operations, or durable work reports.
2. Put active Goal, Plan, Task, and cross-session frontier state under `control/`, following `control/AGENTS.md`. Keep substantial work in its applicable repo work area or root as specified by root `AGENTS.md`.
3. Keep `.pi/` notes limited to Pi setup, configuration rationale, validation of Pi tooling, and migration provenance. Link to the authoritative control/work-area record instead of duplicating status/history.
4. Treat historical LSP reports as snapshot evidence, not current project validation. Do not claim current server initialization, diagnostics, formatting, or analyzer behavior without checking this checkout.

## Configuration safety

5. Project settings must be scoped to this repository. Do not point clangd databases, indexes, generated configuration, or tooling paths into another worktree unless a specific Goal authorizes deliberate shared use.
6. Use the project venv declared in `.pi/pyrightconfig.json`; do not redirect analysis to a shared/old repository environment without an explicit reason and record.
7. Do not put secrets, credentials, tokens, private keys, or sensitive runtime state in tracked `.pi/` files. Use the approved secret manager or ignored local configuration.
8. Before changing settings, inspect existing values and preserve unrelated configuration. Validate JSON and path existence/intent after edits; configuration syntax alone does not prove the tool works.
9. Do not create local caches, indexes, or generated artifacts in tracked settings locations. Keep generated indexes in designated ignored paths.

## Work discipline

10. Follow root `AGENTS.md` for long-running commands, GPU locks, process ownership, output durability, and cleanup. `.pi/` configuration does not grant workload authority.
11. Do not use Pi configuration changes to bypass Goal scope, tests, resource locks, or repository safety rules.
12. Preserve worktree changes. Do not overwrite another session's `.pi/` settings or diagnostics without checking ownership and current status.
