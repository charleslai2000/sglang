# T007-K — Full 20-round reuse with frozen T007-J endpoint protection

Status: COMPLETE

## Objective

At the frozen T007-J algorithm and original native Unified Memory budget, run E/F for 40 clients × 20 rounds and determine whether every Full and joint hit equals the independent Oracle.

## Authority and boundaries

Baseline `f9d7b0a858b25350cdcfdbaddac192538e130d00`, tag `t007-j-adaptive-endpoint-protection-final`; upstream SGLang v1.0.0 `168f85b3a1d85935da845cef2dd7fdd777329db1`. CPU only. Reuse J's runner, sparse mmap, native allocator/TreeCore, fixture, lifecycle and Oracle. Permit only experimental runner/observer changes and control records. No production behavior, algorithm, capacity, GPU, serving, Scheduler, L2/L3, or M06 changes.

## Completion

Verify minimal P→D and D→P real-request mode switches, then run E and F for up to 800 frozen requests each. Report all twenty rounds, real capacity/reclaim evidence, correctness and cleanup, publish the two review files, and freeze/push an independent commit and annotated tag. CPU serial fixture evidence does not grant production GO.
