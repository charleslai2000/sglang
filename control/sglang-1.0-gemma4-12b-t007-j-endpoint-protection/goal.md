# T007-J — Adaptive endpoint protection under native Unified Memory

Status: ACTIVE

## Objective

Using the frozen T007-I baseline and official SGLang v1.0.0 CPU mechanisms, test whether exact online endpoint association, native Radix splitting, and receipt-based Full/SWA endpoint locks can prevent T007-I's early E/F reuse losses at the original KV byte budget.

## Authority and boundaries

Baseline `041c15e7080a15c8f454229c91590558c8ccb31c`, tag `t007-i-native-joint-lru-final`; upstream `168f85b3a1d85935da845cef2dd7fdd777329db1`. Reuse T007-I's native KVArena/ChainAllocator/UnifiedRadixCache/Inspector, T007-D lifecycle and fixture/Oracle. CPU only; no production cache changes, scheduler changes, shared dependency changes, GPU/service/L2/L3, M06 rerun, or 800-request matrix. A must pass before E/F are run for 120 requests each.

## Completion

Separately adjudicate online endpoint choice, native split accuracy, receipt/ownership/shared-path conservation, E/F short-run Oracle reuse under real capacity pressure, and whether upstream APIs suffice. Preserve counterexamples, publish the two required review files, freeze and push an independent commit and annotated tag. This is short CPU mechanism evidence only, not production GO.
