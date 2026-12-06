# Repository execution rules

## Long-running commands and workload orchestration

- Never run a potentially long-running command synchronously in the foreground when it may block on model loading, CUDA graph capture, GPU work, HTTP requests, service shutdown, `wait`, or a child process. Start it with the background execution tool and continue useful work while it runs.
- Do not turn a background task into a foreground wait by polling in a shell loop, waiting on its PID, or repeatedly sleeping/checking until completion. Use a single non-blocking status check or inspect the task's log/artifacts; return to other work if it is still active. This forbids agent-side wait loops, not bounded service-readiness checks or deadline-limited process cleanup inside a workload wrapper; wrappers must still reap their own children.
- Every long-running workload must have an explicit, bounded timeout and a durable output directory. Record its command, start time, process/task identity, and expected completion condition before launch. Use timeout escalation only to clean up that workload's own process tree.
- Service wrappers must finish when their declared client action/acceptance condition is complete, then stop and reap the service, monitors, and children and release the GPU lock. Never leave a wrapper waiting indefinitely for a server that is intentionally kept alive. A persistent service is allowed only when explicitly required for a finite, named sequence of client actions; that sequence must have a deadline and guaranteed cleanup.
- Before starting another workload, inspect the previous task's status, process tree, service port, GPU use, output artifacts, and lock ownership. Do not start duplicate work while an earlier run is active.
- For a failed or unexpectedly slow workload, inspect its latest log and process state promptly. Stop only the confirmed process tree owned by that run, preserve its artifacts, and continue with a corrected bounded invocation; do not leave an idle GPU service or lock held while diagnosing offline.

## Work Areas

* `control/` — manage Goals, Plans, Tasks, current frontier, and cross-session integration; do not perform substantial professional work here. Follow `control/AGENTS.md`.
* `.pi/` — project-scoped Pi configuration and tooling notes; do not use it as the durable Goal/Plan/Task store.
* `design/` — develop and maintain architecture, proposals, and confirmed design decisions.
* `review/` — independently review an explicitly assigned claim, deliverable, or stage; review is not a mandatory workflow step.
* `experiments/` — create new empirical evidence through controlled experiments, benchmarks, reproductions, or prototypes.
* `ops/` — manage runtime environments, services, deployment, infrastructure, operational procedures, and material operational records.
* `research/` — investigate and synthesize existing evidence and external sources; create an experiment when new measurements are required.

Ordinary implementation, debugging, and direct verification remain repo-root work unless a more specific directory instruction applies.

## Execution continuity and resource authority

- Continue authorized investigation, implementation, builds, tests, repair, and re-verification until the active Goal's completion conditions are met, or a concrete blocker prevents all meaningful authorized progress. A blocked operation does not block independent work.
- Do not stop because of estimated effort, token/context budget, session time, or an intermediate result. Preserve source, test artifacts, and continuation state if an external interruption occurs.
- For any workload, honor the bounded-run/output/cleanup requirements above. Before GPU work, read the active Goal and operational instructions, discover and acquire the designated exclusive GPU lock, and inspect current processes, ports, GPU use, and prior workload state. Do not invent a lock path or start a duplicate workload.
- Apply CPU/GPU authorization exactly as stated by the active Goal and applicable project instructions. The active M02 Goal authorizes its RTX 3090 work and exclusive workstation CPU use; do not request authorization again. A resource conflict blocks only the affected operation; continue independent work.
- Report evidence and result status accurately; never represent inherited notes, file existence, a plan, or a pushed commit as proof that its acceptance claims passed.
