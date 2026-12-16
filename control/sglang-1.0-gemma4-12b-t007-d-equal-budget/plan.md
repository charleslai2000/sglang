# Plan — T007-D

Status: COMPLETE

- Source baseline is T007-C final `d405c8eb3b84a65deae889f64afbf178b491aac1`; T007-C source, artifacts, and tag remain frozen.
- Gemma4 config shows 8 Full and 40 SWA layers. At FP8 (1 byte/element), the production configurator geometry is 8,192 Full B/token and 163,840 SWA B/token. Fixed budget is computed from Full=1,123,829 and SWA=40,960; page-size alignment is 1 token.
- Equal-budget candidate pairs: (Full=919,029, SWA=51,200) and (Full=893,429, SWA=52,480). Run only four new native-finished cells; reuse T007-C A/B artifacts.
- Focused correctness suite: 8 passed, including exact two-round oracle, M06 fixture/hash reconstruction, candidate logical capacities, window/retention, and native finish/release lifecycle.
- Six cells share all 800 prompt hashes, lengths, client/round IDs, and send positions. A/B are reused unchanged from T007-C. Four candidate cells each ran 800 requests with native finished checkpoint and the same exact 15,917,293,568-byte FP8 KV budget.
- Aggregate (Full/joint/oracle union): A 9,533,447/16/9,533,447; B 9,533,447/16/9,727,247; C 7,988,246/1,049/9,533,447; D 7,988,501/1,304/9,727,247; E 7,532,062/2,074/9,533,447; F 7,532,572/2,584/9,727,247. Candidate joint hits rise in the first two rounds but round 4 through 17 are zero; later rounds have at most one token.
- At SWA=51,200, first capacity pressure is send40/client0/round1 and first Oracle miss is send41/client1/round1. At SWA=52,480, these move to send41/client1 and send42/client2. Inspector shows prompt-path SWA values removed before the miss; continuous-history cells also lose the generated node after a one-token decode allocation co-evicts 255 Full/SWA values.
- Full has no shortfall in the original T007-C A/B. At Full=919,029, first Full shortfall is send724/client4/round18 (512-token shortage); at Full=893,429 it moves to send704/client24/round17 (767-token shortage). Full contraction therefore adds earlier pressure while SWA expansion yields only small, short-lived joint-hit gains.
- T007-C remains frozen; `/data/tmp/T007/T007-C-FINAL.md` SHA-256 is `63c206bf0842f0ce61e74253445f82306ed48d543bdf8b40beeacee727cf8d64`.
- Final report: `/data/tmp/T007/T007-D-FINAL.md`; raw CPU cells and validation artifacts: `/data/tmp/T007/T007-D-20261216/`.

## Remaining
- None. T007-D source is pushed, final annotated tag and remote refs are verified, and the complete diff and evidence are in the final report.
