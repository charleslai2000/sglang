# T007-G — Full pressure and continuous joint misses

Status: ACTIVE

## Objective

Use the frozen T007-F ON CPU mechanism and E/F fixture to identify the direct eviction chain behind continuous joint prefix misses under Full pressure, then isolate Full capacity by replaying E/F with Full=1,123,829 and SWA=52,480.

## Authority and boundaries

Baseline: `993aab1ef4857303618badc44f8266fa1b7876f1`. Preserve T007-F algorithm, default switch state, tags, and frozen results. CPU mechanism experiment only. No production eviction-policy changes, GPU, L2/L3, or capacity sweep. The high-Full counterfactual is over the original fixed byte budget and makes no deployment inference.

## Completion

Restore and verify the original shared torch-sys registry source; directly attribute or mark UNKNOWN each miss cause; add request-release conservation checks and key-scene physical-slot reconciliation; identify send699's causal chain and subsequent behavior; complete 800-request high-Full E/F cells; calculate per-round deduplicated Full/SWA working sets and instantaneous allocation with frozen FP8 geometry; provide two compact review files, a frozen commit/tag, and verified remote synchronization.
