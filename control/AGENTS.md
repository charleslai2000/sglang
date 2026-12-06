# Control Discipline

`control/` owns durable Goal, Plan, Task, and Frontier state.

```text
control/
├── AGENTS.md
├── frontier.md
└── <goal-id>/
    ├── goal.md
    ├── plan.md
    └── tasks/
        └── TNNN-<slug>.md
```

1. One control session may manage multiple Goals. Use stable, never-reused Goal and Task IDs.
2. `goal.md` defines authorized outcome, scope, constraints, exclusions, and completion; it is not a progress log. Materially different outcomes/authority require a new Goal. Do not reopen completed Goals for ordinary follow-on work.
3. `plan.md` is current state: established results, decisive frontier, active/blocking Tasks, and next action. Remove obsolete assumptions and plans.
4. Each Task represents one coherent professional problem and states `Status: READY | ACTIVE | DONE | BLOCKED`, Work area, Objective, Inputs, Completion, Result, and Remaining. It is both instruction and handoff; update the same file, not a duplicate report.
5. Do not split reconnaissance, implementation, normal verification, and reporting into procedural Tasks absent a real professional boundary. Create Tasks only when needed to advance a Goal.
6. Substantial design, implementation, experiments, research, review, and operations belong in their applicable work areas. Control owns boundaries, integration, and frontier.
7. `DONE` requires stated Completion. `BLOCKED` records the concrete impediment. Integrate completed conclusions into `plan.md`.
8. `frontier.md` is the authoritative cross-Goal view of only active or intentionally deferred work. Delete done, cancelled, superseded, obsolete, and inactive entries. Each entry has Goal, Task/title/status, frontier, task path, and unblock/reopen condition where applicable. Update it in the same transition as the decisive frontier.
9. Before acting on a Goal, read its `goal.md`, `plan.md`, relevant Tasks, and frontier entry. Do not rely on conversational memory alone.
10. Stop managing a Goal only when complete, genuinely blocked, or a material user decision is required.

## Resource and continuity rules

- Continue authorized investigation, implementation, build, tests, repair, and re-verification through the Goal's completion conditions; an intermediate result or a blocker on one operation does not stop independent authorized work.
- Respect the root `AGENTS.md` long-running-workload rules. For GPU work, inspect and acquire the project-designated exclusive lock before launching; do not duplicate active workloads. CPU-only work follows the authority stated by the Goal and root instructions.
- Keep durable records concise and preserve actual results, unresolved issues, and recovery information in their project-defined locations.
