# Plan — T007-I

Status: COMPLETE WITH LIMITATIONS — EXPERIMENT FAIL

## Result

- Original KV budget: 15,917,293,568 B = 15,911,919,616 B KVArena + 5,373,952 B fixed request table. Per-entry geometry: Full 8,192 B/token; SWA 163,840 B/token. The same native KVArena/ChainAllocator used a dynamic shared arena; initial sizing targets were not hard partitions.
- Native path was active for all 4,951 E and 4,959 F pressured reclaim events. `compaction_can_run` stayed available; component fallback count was zero. Rust `next_joint_eviction_victim` yielded 25,532 E and 25,541 F actual victims.
- E: exact 800 identities, Oracle 9,533,447; Full 116,860; joint 84,785; joint/Oracle 0.889%, joint/input 0.804%. Only 99/800 requests exactly matched Oracle. H joint/Oracle was 48.42%.
- F: exact 800 identities, Oracle 9,727,247; Full 121,903; joint 120,567; joint/Oracle 1.239%, joint/input 1.143%. Only 100/800 requests exactly matched Oracle. H joint/Oracle was 6.35%.
- E first pressure was send72. The direct first miss was send99/client19/round2: after client19's send59 release, send98's joint walk for client18 stripped 2,303 SWA units and removed 1,278 Full units on the unlocked prior path; send99 matched 1,281/2,304 Full tokens and zero joint tokens.
- F first pressure was send72 and first miss send73/client33/round1: send72 stripped 1,307 SWA units and removed 1,278 Full units on the unlocked path from send33; send73 matched 1/1,279 Full tokens and zero joint tokens.
- Each cell stayed within arena bytes, had 800/800 lock/request releases, zero allocator accounting errors, reconciled sampled TreeCore ledgers and mapping tables, and passed all 800 matched-prefix owner-ID read-map checks. No hit exceeded the independent Oracle. The target therefore records a valid negative result, not a route blocker.
- H send559 reproduced 4,171 currently unmapped SWA references (2,040 unique IDs); all 8,787 stale-row references were connected to device `pack_on_device` remaps. TreeCore's stored SWA physical-row markers remain stale after a pack, while the tested L1 match/read path fetches Full owner IDs and applies the current `read_mapping`; all 560 replay checks (525 with a joint hit) passed. Other consumers such as HiCache were not exercised.
- The E/F result JSONs, focused H audit and transition stream are preserved under `/data/tmp/T007/T007-I-20261216/`. Review files are in `/cache/tmp/sglang-1.0/`.

## Frontier

No authorized T007-I work remains. Do not infer GPU/service behavior or production readiness from these CPU serial mechanism runs.
