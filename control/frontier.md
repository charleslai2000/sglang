# Frontier

## sglang-v1-migration
- T001 M01 SGLang v1.0.0 migration research — DONE
  - frontier: Read-only report and recommendation are complete; commit `c9db6ed7b4b40e9e94e1fc181c0ecbb483c9a202` is pushed and synced. Await architecture review; no migration implementation or regression workload is authorized by this study.
  - task: control/sglang-v1-migration/tasks/T001-m01-v1-migration-research.md

## sglang-1.0-gemma4-12b-l1-migration
- M02 Gemma4 12B L1 migration — ACTIVE
  - frontier: Independent repo `/home/ubuntu/workspaces/3rdparty/sglang-1.0` at official v1.0.0 full-history baseline; pushed working branch `m02/gemma4-12b-l1`. Full official editable environment installed in `/home/ubuntu/venvs/sglang-v1.0-m02`: torch 2.14.1+cu130, FlashInfer 0.7.4, Humming 0.1.18, TileLang 0.1.12, sglang-kernel 0.4.11; CUDA detects RTX 3090 SM86. Source correction: v1.0 includes Gemma4 causal model/config implementation; pinned GGUF supports GEMMA4 and Transformers loads exact `gemma4_text` config, but v1.0 GGUF map registry lacks the target-specific Gemma4 map/coverage validator present in old repo. Map/model diffs under audit; no model or GPU run yet. Old HiCache worktree and three diagnostic diffs unchanged.
  - task: control/sglang-v1-migration/M02-T001-gemma4-12b-l1-migration.md

## gemma4-12b-correctness-closure
- T021.2 fixed quality suite — DONE; independent 4,200-item MMLU-Pro gate PASS; aligned shared-840 MMLU-Pro and 198-item GPQA replays complete
  - frontier: Original remaining-suite MMLU-Pro/GPQA contrasts are preserved as protocol-confounded historical observations. The two aligned common-chat replays are descriptive; IFEval, MC2 and RULER remain offline-only. No suite-wide equivalence or cross-benchmark non-inferiority claim. Report includes complete protocol, paired CIs, limitations, remote commit, worktree and GPU state.
  - task: control/gemma4-12b-correctness-closure/tasks/T0212-full-logit-closure.md
  - evidence: control/gemma4-12b-correctness-closure/runs/T0212-INDEPENDENT-CONFIRMATION-EXPANSION.md; GPQA artifacts `/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/remaining-suite-r1/gpqa-common-chat/`.

## gemma4-humming-w4a16
- T012 Humming W4A16 GEMM — DONE (weight/correctness PASS; C-8 L1-only +12.71%; three-tier +8.90%; scoped opt-in retained)
  - frontier: CT-loader + Humming post-load gate **PASS**. Unchanged CT loader/`Gemma4.load_weights` put byte-identical packed INT4 words and BF16 group scales on all 253 Text Core WNA16 layers in both arms (253/253 per-parameter SHA256 matches, Marlin arm as reference); checkpoint coverage reconciles exactly (235 exact layers + 18 shared-KV `qkv_proj` layers whose checkpoint carries only `q_proj`, +6,881,280 packed words = the k/v slots, scales at 1:4); no Text Core WNA16 tensor missing; Humming keeps only `weight`/`weight_scale` resident. Converted GEMM vs FP32 reference 2.4–3.7% of output mean (Marlin 1.4–3.6%). Humming arm: 8,608 Humming GEMMs, 2,024 during graph capture (253×8 buckets), 0 Marlin; separate replay check shows `void humming<...>` in a replayed graph. Greedy: 1-token and 32-token graph probes identical, 3/4 128-token decodes identical (511/512 tokens); the single divergence is a position where the model's own prefill path and decode path disagree in both backends. Performance gates then passed on frozen `872bfe1d55`: original C-8 L1-only 653.89 → **736.49 / 737.51** official TPS (**+12.63% / +12.79%, mean +12.71%**, reps 0.14% apart), decode device −15.8%, extend −7.2%, all cells 800/800 with an identical payload multiset, KV capacity 1,488,985 → 1,486,169 (−0.19%, padded repack footprint +20 MB, not binding); production three-tier stack (HiCache L1+L2+extent, `write_back`, `wait_complete`, chunk 4096) 570.65 → **621.42** TPS (**+8.90%**), 800/800 both arms, identical payloads and L1 cached tokens (9,533,440), same-order L2 backup (1.7638M) and extent activity (5,570 vs 5,504), capacity not reduced, SWA identical. Retained behind `SGLANG_CTWNA16_HUMMING` (default off) with Marlin as the untouched default; enabling it in production is a launch-time export. FA2 remains excluded.
  - task: `control/gemma4-humming-w4a16/tasks/T012-humming-w4a16-gemm.md`
  - evidence: `control/gemma4-humming-w4a16/runs/T012-CTLOADER-HUMMING-QUALIFICATION.md`, `control/gemma4-humming-w4a16/runs/T012-C8-AB-AND-TIERS.md`

## gemma4-t013-opt-merge
- T013 Merge acceptance of existing GPU optimisations — DONE (both opt-ins retained; Humming + FA2 wins all three loads)
  - frontier: T011's FA2 Forward-level plan reuse is restored **verbatim** (`bf16_ragged_extend.py`, from the T011 archive) behind the independent default-off switch `SGLANG_FA2_RAGGED_EXTEND`, with a 155-line glue layer in `triton_backend.py` (one plan per prefill Forward on the first statically eligible Full layer, per-layer run, every unsupported case falling back to Triton; decode, SWA, kernels, scheduler, cache policy untouched). Combo A = Humming + Triton, combo B = Humming + FA2, same argv otherwise: **C-8 L1-only 737.55 → 760.17 TPS (+3.07%, two reps each, FA2 reps 0.08% apart)**, **three-tier HiCache 624.85 → 644.21 (+3.10%)**, **T010 long-context 116.51 → 135.22 (+16.06%, extend device −15.4%, TTFT 94.0 → 79.1 s)**. Extend device time falls 5.4/4.9/15.4%; decode device time is unchanged (the path is extend-only). Every cell: 800/800 or 576/576, identical payload multiset, **KV capacity byte-identical** (1,443,628 tokens, SWA 65,536), decode CUDA Graph captured and replayed at the same rate (7,165/7,179; 7,094/7,251; 6,770/6,728), peak GPU mem +26/+120/+98 MiB inside 24,576 MiB. Each FA2 cell reports its own coverage counters (plans 256/192/128/1408, owner conversions, shared-KV reuses, over-budget skips) so the deltas are attributable. Correctness: glue check 9.16e-4 max |Δ| vs Triton with one plan for seven Full layers; real L3 restore round trip in a **fresh process** on a primed extent gives `disposition=RESTORE requested=10304 granted=10304 reason=full` in both arms with identical greedy completions. A first glue draft was inert (the plan flag was consumed by Gemma4's sliding-window layer 0); it was caught by the engagement check, fixed, and the pre-fix cells are archived as superseded. Production recommendation: `SGLANG_CTWNA16_HUMMING=1 SGLANG_FA2_RAGGED_EXTEND=1` with unchanged argv; both switches stay default off, FA2 stays extend-only, and the prefill CUDA graph stays disabled.
  - task: `control/gemma4-t013-opt-merge/tasks/T013-opt-combination-merge.md`
  - evidence: `control/gemma4-t013-opt-merge/runs/T013-MERGE-ACCEPTANCE.md`

## gemma4-rtx3090-throughput-scheduling
- T007/T008/T009 Gemma4 RTX3090 Throughput and HiCache Restore Scheduling — ACTIVE
  - frontier: ≥600 TPS remains unmet at **587.94** official TPS (r6, 90.57% duty, 348.34 s bench), 12.06 (2.05%) short; history 560.58 (frozen baseline) → 570.88 (r3) → 587.94 (r6). r6 is fully valid: 800/800, 0 failed, exact 800-payload multiset, 0 sanity failures / exceptions / OOM, **no pool-invariant failure**, L1=9,533,440 and newly-prefilled=1,013,761 identical to the frozen baseline. r5 is a superseded non-result: it ended with a new leak report over-credited by 7 Full tokens; RCA = the patch's SWA-component Branch-3 Full-only release overlapping the caller's dead-prefix duplicate release (fixed by restoring `return prefix_len`). Window attribution shows the targeted mask-index class fell from 1,025 calls / 14.83 s to 832 / 1.82 s per 120 s (explains the +17 TPS); remaining non-forward time is extend-path inter-kernel bubbles (~17.8 s of a 20.34 s gap total) plus 688 FRONTIER `WAIT_CAPACITY` parkings at ~41% pool occupancy. Next target is therefore extend-path launch reduction or the FRONTIER admission decision, each needing its own measured A/B. An idle-time FRONTIER release was then implemented and **falsified**: it fired 0 times in `…-acceptance-r8` (585.82 TPS / 90.85% duty, identical tier counters, exact payloads), so it was reverted and r8 now serves as the 0.36% reproducibility datapoint. Since the frozen launch pays one scheduler iteration per decode step (`num_continuous_decode_steps=1`, no single-batch overlap, no prefill delayer), ≥600 needs ≈92.4% duty versus the achieved 90.6%; closing it requires an extend-path launch/batch-granularity change with its own A/B. Prefill CUDA graph (breakable, existing implementation) is now measured on the same C-8 workload: **594.23 TPS / 90.69% duty** (r10, 5 buckets, 0.71 GB capture, 800/800, exact payloads, counters identical), up from 587.94; short-window A/B shows extend device −7.7% / +3.7% output tok/s with identical token ids on a replayed 1024-token prefill. Gate still unmet by 0.96%: graph memory is the binding constraint (6 buckets = 0.72 GB OOMs the frozen pool), so reaching 600 needs extend-path fusion or a KV trade that this task forbids. Final convergence round (frozen `8b607f6756`): upstream mechanisms verified fully inherited (shared output buffer, global graph pool, capture/replay borrow scopes); `SGLANG_ENABLE_GRAPH_POOL_BORROW=1` = 593.52 vs 594.23 → no gain; 3584 bucket covers one batch and was not added; graph-on correctness re-validated (160 alternating bucket replays, real L3 restore 19,999 tokens, H2D guard present, not tripped). **Direction closed; best 594.23 TPS, ≥600 not reached.** Evidence: `runs/T009-PREFILL-CUDA-GRAPH-20261126.md` and `runs/T009-C8-R5-R6-20261126.md`. Focused suite on final source: 160 passed / 18 subtests; Unified action/load-back 20 passed / 17 skipped.
  - task: control/gemma4-rtx3090-throughput-scheduling/tasks/T009-eliminate-scheduler-cuda-sync.md


## gemma4-rtx3090-long-context-tiers (T010)
- T010 long-context three-tier cache — ACTIVE
  - frontier: 36.5K-context, 96-session workload (working set 3.5M vs L1+L2 2.32M): three tiers **112.51 TPS / 1310.6 s**, L1-only **78.66 TPS / 1874.5 s** → **+43% TPS / −30% wall**; L1 3.44M, L2 687,524 (valid restores), **L3 0 restores** (522 prefetches → 436 miss, 77 partial granted 5,000/15,511) with 3.26M tokens written to L3 and never read; extend 1107 s of which 510 s is eviction; duty 93.4%. L3 capacity hypothesis **falsified** (64 GiB cell A2: no self-eviction, same result). **Correction:** the `source=l3` counter is a match-time authority artifact — prefetch-restored spans are staged in host memory and counted as `l2`; cell A2 grants sum to ~830K tokens vs `l2`=714,896 with 723 `extent_read`s, so the third tier is *used*. Residual = 6.6M re-prefilled tokens + ~0.5 s/K-token eviction (working set 51% larger than L1+L2). Next: widen what one restore returns (anchor-based), justified as widening, not as repairing a dead tier. Evidence: `control/gemma4-rtx3090-throughput-scheduling/runs/T010-LONG-CONTEXT-TIERS-20261126.md`.
  - task: control/gemma4-rtx3090-throughput-scheduling/tasks/T010-long-context-three-tier.md


## gemma4-g1-e5m2-postbos-numerical-closure
- T004-bos-e5m2-and-numerical-closure Gemma4 E5M2数值专项 — DONE
  - frontier: 用户确认接受约0.91pp GSM8K损失并关闭数值专项；既有E5M2/eager/Decode Graph证据保留，不再扩充数值对照。
  - task: control/gemma4-w4a16-3090-performance-capacity/tasks/T004-bos-e5m2-and-numerical-closure.md


## Deferred Gemma4 qualifications
- T001-deterministic-tier-lifecycle — DEFERRED
  - frontier: 保留既有压力/生命周期结果；不再要求 139264-token 压力认证、独立逐层级/Frontier 认证或作为 T006 前置条件。仅当真实服务负载暴露与其直接相关的具体错误时恢复。
  - task: control/gemma4-g1-hicache-tier-lifecycle-20261119/tasks/T001-deterministic-tier-lifecycle.md
- T005-e5m2-production-readiness — DEFERRED
  - frontier: 保留既有 E5M2 图形/并发/HiCache 历史证据；不再执行独立认证矩阵或将旧资格门作为 T006 前置条件。当前必要的真实负载 cache correctness 归入 T006。
  - task: control/gemma4-w4a16-3090-performance-capacity/tasks/T005-e5m2-production-readiness.md

## gemma4-w4a16-g1-baseline-restoration
- T003-g1-gsm8k-baseline-restoration Gemma4 W4A16 BF16-KV GSM8K正确率基线恢复 — ACTIVE
  - frontier: Gemma BOS(2)漏加修复后，全量同checkpoint/backend/scorer BF16-KV GSM8K为1,079/1,319 (81.804%)，较原始高183题；逐题审计通过。全量vLLM对照为1,068/1,319，SGLang/vLLM token IDs一致950/1,319 (72.0%)；低分根因恢复PASS，跨引擎数值/逐token一致性NOT ACCEPTED，369题生成有差异且未取完整对齐logits。E5M2及N512/513/514独立守卫不变。
  - task: control/gemma4-w4a16-3090-performance-capacity/tasks/T003-g1-gsm8k-baseline-restoration.md

## queued-prefetch-host-ready
- T002-falcon-rhba1-acceptance Falcon T004 pipeline time, high-pressure efficiency and correctness — ACTIVE
  - frontier: Commit `3d90660dc28bc538e42b038654e8dc14bf43c96b` freezes one valid high-pressure L0 ON/OFF pair, complete A/B/C/D ledger and control status; pushed to origin at the same SHA. Four measured RIDs per arm hit 2,048 FULL KV + MAMBA pages; A decodes 1,024 outputs. B/C/D produce one token each; Prefill batching differs (ON shared batch-3; OFF batch-1 plus batch-2), so no net performance claim. Busy Union is not GPU-exclusive time; timestamped Host-ready and H2D→dependent-kernel edge remain NOT_CAPTURED/NOT_VERIFIED. Next: obtain/freeze authorized same-revision Falcon no-cache oracle/tolerance, run long multi-round FULL+MAMBA correctness, and additional sufficiently matched long-output performance repetitions if still authorized. **T005 carry-over requiring T004 integration:** worker can crash on optional `prefetch_issue_mono_ns=None`; None-preserving guard and regression handoff in `runs/T004-FALCON-20261016/T004-WORKER-OPTIONAL-TIMESTAMP-HANDOFF-20261020.md`. Integrate guard with existing dirty telemetry consumer and regression before production use; it is not committed/pushed or production PASS. Preserve 52 tracked dirty paths and 5,241 untracked entries; GPU lock required. Physical-media attribution, correctness acceptance and performance benefit remain open.
  - task: queued-prefetch-host-ready/tasks/T002-falcon-rhba1-acceptance.md

## falcon-rtx3090-t005 (performance research closed: MEASURED / NO_OPTIMIZATION_ACCEPTED)
- Frozen c8/c32 RTX3090 clean and online hardware measurements completed: c8 435.65±1.97 tok/s, c32 732.93±2.72 with active batch≤16, Mamba 83 slots, KV 45,736 tokens. Ratio7 REJECT; Lazy not adopted; 985.1 tok/s unmet. Online Scheduler NVTX step/kernel union differs from T002 complete-forward CUDA Event and is not full Decode Graph duration or an absolute performance ceiling. No further T005 profiling/tuning. Evidence/control commits pushed: `9da9238a3111aec525e4341acc19081cb24a85d1`, `49f8fa9c4d0d3c6735746ca3931d4973945c9678`, `86cd57fa20c9e626b6de2e8fc1e76786c70580ec`; origin verified. Worker correction is handed to T004 at `queued-prefetch-host-ready/runs/T004-FALCON-20261016/T004-WORKER-OPTIONAL-TIMESTAMP-HANDOFF-20261020.md`, remains dirty/uncommitted and is not production PASS. T004 owns integration with its existing telemetry consumer and regression.

## falcon-h1-3090-online-hicache
- T001-online-forward-and-hicache-loss Falcon 在线GPU损失与HiCache有效恢复 — ACTIVE
  - frontier: c8/c16 Decode Graph-to-step与窗口指标已写入A–E。R15 node 26首次barrier早于Host ACK，记录无detach、队列空；这不能证明ACK后detach路径失败。dirty MAMBA/tree-core leaf-membership patch仍是候选且定向test受sgl_kernel依赖阻塞。核查eviction/ownership后复用R7C/R11验证当前主线L2→L3；不进行GPU操作，待资源协调。
  - task: control/falcon-h1-3090-online-hicache/tasks/T001-online-forward-and-hicache-loss.md

## falcon-h1-3090-hicache
- T001-mainline-gpu-ncu-and-c16-stall 当前主线 GPU/NCU 计量与 c16 stall 收敛 — ACTIVE
  - frontier: NCU/TPS矩阵和报告已取得；报告明确Prefill Attention、精确graph node ID、当前主线逐request scheduler timeline及阶段kernel wall-time贡献仍UNKNOWN。Task记录捕获源HEAD `6f612b0…`，当前HEAD已推进至 `592a9ef…`，旧工作树/stage已不在；继续做source ownership/证据闭合和是否可接受结果的裁定，禁止从当前dirty tree重构历史commit。GPU闲置。
  - task: control/falcon-h1-3090-hicache/tasks/T001-mainline-gpu-ncu-and-c16-stall.md
- T002-mainline-hicache-restore 当前主线 HiCache 恢复与分层计量 — READY
  - frontier: 审核复用R7C identity/correctness驱动，在当前主线证明FULL+MAMBA Host-source H→D；后续独立L3 read-back，未过保持NOT_QUALIFIED。
  - task: control/falcon-h1-3090-hicache/tasks/T002-mainline-hicache-restore.md

## falcon-h1-3090-hicache-cache
- T001-l2-l3-recovery-and-accounting 分层恢复与账本 — ACTIVE
  - frontier: 冷进程 Storage→Host→GPU PASS (`T003-L3R-20261015T0900Z/RESULTS.md`)。同进程受控容量实测KV Host usable=2,417/MAMBA=14；目标node26/hash正常Device detach FULL1,791+MAMBA1，随后MAMBA Host LRU detach，释放FULL Host1,792+MAMBA1。Storage恢复RID `8abb6cc8509a468fb6ef9dabc896cc86` 输出[10553]，命中Storage1,791+Device1+Host0；H2D op4同步完成359,411,712B/34.98ms。末尾1 Device token是终端sentinel/祖先，不是合法Host-only leaf；停止追加压力，不能宣称Storage全量1792。ComponentType回归定向19 passed/2 skipped；dirty文件含无关改动，未提交。剩余：冻结长/多轮logits与MAMBA-state正确性、完整分层账本、正常容量A/B、选择性提交；无性能收益结论。
  - task: control/falcon-h1-3090-hicache-cache/tasks/T001-l2-l3-recovery-and-accounting.md
- T002-gpu-per-step-timeline GPU Per-Step Timeline 与 GA102 metrics — ACTIVE
  - frontier: FPM计数器/iteration身份修复及回归已通过18 tests；Scheduler动态NVTX step range已实现，但Nsight capture按完整message匹配，动态range前缀不触发。找出fixed outer range capture或已验证等价方法后先短验同库含NVTX+CUDA+Metrics，再连续采c8/c16；GPU已清理、两个systemd服务继续disabled，不重采NCU/TPS。
  - task: control/falcon-h1-3090-hicache-cache/T002-gpu-per-step-timeline/tasks/T001-per-step-gpu-metrics-and-join.md

## falcon-h1-3090-r17-metrics
- T001 Scheduler NCU 与 Prefill/Decode GPU 计量 — READY
  - frontier: 隔离`/tmp/sglang-r17`仅为历史来源；执行当前工作树时遵循新目标`falcon-h1-3090-hicache`的授权，不把历史NCU数据当当前主线结果。
  - task: control/falcon-h1-3090-r17-metrics/tasks/T001-scheduler-ncu-and-gpu-phase-metrics.md
- T002 HiCache L1/L2/L3 恢复时延与备份账本 — READY
  - frontier: 复用R7C/R11，仅在隔离R17目标授权内继续；当前主线cache恢复授权与证据由`falcon-h1-3090-hicache/T002`管理。
  - task: control/falcon-h1-3090-r17-metrics/tasks/T002-l2-l3-restore-and-byte-accounting.md
- T003 代表性并发与分层性能对照 — DEFERRED
  - frontier: 复用历史合格点；仅当当前目标定义的对应cache正确性门通过后开展新比较。
  - task: control/falcon-h1-3090-r17-metrics/tasks/T003-representative-cache-performance-matrix.md
  - unblock/reopen: GPU phase/counter seam与L1/L2正确性通过；Disk仅在L3读回与恢复PASS后开启。

**FROZEN 2026-11-25**: T007 performance acceptance passed (median ~550 TPS, 77-78% duty, 800/800, zero sanity failures, real L3 restore re-validated). Configuration and code frozen at `c24c421daf`; no further optimisation, no new experiments, no repeated correctness certification. Complete phase diff for architecture review in `runs/G5-L3-PERFORMANCE-CODE-REVIEW.md` §6.

## T010-GPU-HARDWARE-PROFILING — 2026-11-27 (source freeze `a76206a5fb`)

Hardware-resource profiling of Gemma4 E4B on the RTX 3090 at production config, delivered as
`control/gemma4-rtx3090-throughput-scheduling/runs/T010-GPU-HARDWARE-PROFILING-20261127.md`.
T010's tier result is preserved; anchor restore, eviction work and L3 sizing are frozen.

Measured: 7 forward shapes (extend 1024/1280/4096, 32K chunked prefill, decode b8/b16/b32) in one
Nsight Systems capture with GPU sampling metrics, plus the existing C-8 120 s window and the A/B/C
load records. Class results: short extend 86.4% SMs Active / 46.1% Tensor / 58.0% DRAM read,
90.5% duty; 32K extend 96.6% / 42.4% / 41.5%, 99.8% duty; decode 61.9% / 11.4% / 46.7% read with
only 1.3% DRAM write. Operator budget (C-8): attention 47.0%, Marlin GEMM 42.2%, norms 2.7%,
activation 1.2%, RoPE 0.4%.

**Tooling limitation, recorded not worked around:** Nsight Compute cannot serialise kernels inside
this scheduler process (every filter on `Marlin`/`_fwd_kernel` fails with
`Failed to profile … in process <scheduler>`; NVTX include matches nothing even in a minimal repro),
so per-kernel pipeline mix, achieved occupancy, stall reasons, hardware L1/L2 hit rates and
per-kernel DRAM bytes are explicitly NOT COLLECTED in the report.

## T014-GPU-HARDWARE-PROFILING — 2026-11-28 (source freeze `ed6cec9299`)

Hardware profiling of the two served arm combinations on the unchanged commit, delivered as
`control/gemma4-t014-hwprof/runs/T014-HW-PROFILING.md`. Measurement only: no serving-path change,
no new telemetry, no throughput re-certification.

Method: NCU **CUPTI ApplicationReplay** (the mode T010 could not use inside the scheduler) on a
standalone driver that runs the production ModelRunner/pools/quantisation/attention/graph for one
Forward, 16 cells (6 shapes × 2 arms + 4 instruction-pipe supplements + 1 FA2-attributed prefix
cell), plus two bounded 45 s nsys + NVML windows of the real C-8 three-tier service. KV capacity
pinned to 1 300 000 full-pool + 65 536 SWA tokens in every cell (`clamped=False`).

Headline findings: prefill GEMM is tensor-pipe bound (Marlin 82.6 % SM / 83.5 % tensor, DRAM read
78.8 % of peak, L2 hit 16.5 %) and Humming removes the DRAM bottleneck (87.9 % / 89.0 %, 12.6 %
DRAM read, 82.7 % L2); decode GEMM is latency/DRAM bound (A 21.2 % SM with 20.0 % `barrier` stalls
from split-K, B 34.6 % with 1.4 % `math_pipe_throttle`); service-window kernel time is 37.9 %
W4A16 GEMM, 26.8 % Full-layer extend attention (5.0 ms/launch), 21.8 % decode attention, 0.5 % SWA
attention; FA2 replaced only 198 of 1 781 Full-layer extend launches (128 MiB transient-prefix
ceiling) at 3.1 ms/launch vs 5.0 ms. Whole-GPU DRAM/SM-issue percentages are recorded as NOT
COLLECTED because nsys GPU metrics need root on this driver.

## T015-FA2-BOUNDED-RAGGED-SUBBATCH — 2026-11-28 (baseline `c1feed4d21`)

FA2 coverage was limited by the per-forward 128 MiB transient-prefix ceiling, not by per-request
size: over-budget rejections were 58–84 % of all FA2 skips and the rejected forwards needed up to
2.8× the budget. A run-scoped diagnostic over 132 real rejected three-tier forwards showed every
single request inside 32 768 tokens (max 24 576) and 2–3 groups per forward, so the batch is now
partitioned into consecutive bounded groups (`bf16_ragged_extend.py`: `max_group_tokens`,
`_partition_groups`, `BF16RaggedGroupPlan`, `gather_group_prefix`, `run_layer_subbatched`;
`triton_backend.py` dispatch). The causal extend stays whole-batch, each group runs its own
forward-level prefix plan reusing one transient pair sequentially, and each group's state is
merged with the extend state of its own contiguous Q rows. A request above the cap keeps the
Triton fallback; the single-group path is byte-identical to the accepted T013 code.

Evidence: bitwise-equal output versus the ungrouped reference for 2, 2, 2 and 4 groups (max abs
diff 0.0); driver net benefit on previously rejected forwards 615.45 → 549.95 ms (−10.6 %); service
cells with identical payload multisets and byte-identical KV capacity (1 443 628 + 65 536) —
C-8 744.10 → 784.03/792.17 TPS (+5.4/+6.5 %, was +3.07 % in T013), three-tier 632.84 → 657.38
(+3.9 %), long-context 116.62 → 138.40 (+18.7 %); `skip_over_budget` now 0 in every FA2 cell
(108–122 sub-batch forwards, 228–344 groups); extent restore round trip still
`disposition=RESTORE requested=10304 granted=10304 reason=full` on both arms with identical greedy
text. Peak VRAM +24 MiB (C-8) / +18 MiB (three-tier) versus Triton, inside the unchanged budget.
Report `control/gemma4-t015-fa2-subbatch/runs/T015-FA2-SUBBATCH.md`.

## E4B-STAGE-ARCHIVE — 2026-11-28 (tag `gemma4-e4b-3090-optimized-v1.0`)

The Gemma4 E4B / 3090 stage is frozen at commit `483fa08483` (annotated tag object
`2415f3c9`): L1-only 788.10 TPS (mean of 784.03 and 792.17), three-tier 657.38 TPS,
long-context 138.40 TPS, Full KV 1,443,628 + SWA 65,536, components Humming W4A16 +
FA2 sub-batch. Deployment needs three exports — `SGLANG_CTWNA16_HUMMING=1`,
`SGLANG_FA2_RAGGED_EXTEND=1`, `SGLANG_T011_BF16_PREFIX_BUDGET_MB=128` (the default
32 MB would cap sub-batches at 8,192 tokens). Authoritative configuration:
`control/gemma4-e4b-3090-archive/DEPLOYMENT.md`. The main line moves to the 12B QAT
Q4_0 GGUF below.

## T016-12B-QAT-Q4-GGUF — 2026-11-28 (from `483fa08483`)

Second checkpoint on the same fork: `google/gemma-4-12B-it-qat-q4_0-gguf`, text core
only, one 3090. Targets and the measured configuration, correctness chain (FP32
dequantisation oracle, byte-level tensor identity, shared first token 236778 with the
reference forward, chat answers), pool sizing to Full 1,146,880 / SWA 40,960 with
FP8 E5M2 KV, decode CUDA graph b32, the HiCache tier status and the Q4_0↔Humming
W4A16 equivalence are in `control/gemma4-12b-qat-gguf-compact/runs/T016-12B-QAT-Q4-GGUF.md`.

## T017-HUMMING-ACCELERATION — 2026-11-29 (from `b4150f8ce4`)

The Q4_0 GEMM that took 87.0 % of GPU time now runs on Humming W4A16 for all 192
Q4_0 linears of the 12B GGUF, converted after the GGUF shard materialisation and
behind `SGLANG_GGUF_HUMMING` (default on; `=0` restores the native kernel). The
conversion is weight-exact — 10.9e9 values bit-identical, 340.6e6 group scales
unchanged — and per operator it is closer to an fp32 oracle (3.7e-3 vs 1.6e-2);
the residual end-to-end difference is the native kernel's fp16 per-block
accumulation, measured and reported rather than smoothed over. At the target pools
c1 36.28 → 64.52, c8 58.14 → 237.81, c16 60.37 → 171.58, c32 51.30 → 222.28,
three-tier 61.94 → 246.49, long 17.04 → 88.81 TPS, zero failures. Cost: +0.46 GB
resident, so Full resolves to 1,088,671 with SWA 40,993 — reported, no pool was
shrunk silently. The same work instrumented the HiCache host-backup path (opt-in
`SGLANG_HICACHE_LEDGER`) and located the L3 restore failure: `_execute_kv_backup`
drops the backup for lack of host slots while device pools still hold thousands of
evictable tokens, and separately the extent manifest is never written on the
harness's SIGTERM shutdown, so a cold start has no key index. Details, numbers and
the two fix directions: `control/gemma4-12b-qat-gguf-compact/runs/T017-HUMMING-ACCELERATION.md`.

## T018-COMPUTE-OPTIMIZATION — 2026-11-29 (from `aac93c04eb`)

Correctness closed against an independent FP32 oracle instead of against the other
kernel: all 328 Q4_0 tensors (10.9e9 values) dequantise bitwise through the served
Humming payload, all 340.6e6 fp16 scales are bf16-exact, and on one frozen
1,600-token sequence the native `mul_mat_q4_0` path sits 2.4× further from the FP32
oracle than Humming (mean |Δlogprob| 0.443 vs 0.184, argmax 88.4 % vs 94.7 %). The
deviation is local — first argmax split at position 9–12 in every length, worst in
the first 32 positions, and only the native kernel grows with context. Weight
storage turned out to be a non-issue: the conversion is memory-neutral (+4,096 B
`locks` per layer, zero tile padding, 0.5625 B/value in both spellings), so there is
nothing to compact; the residual ~0.24 GB is Humming's device code, outside the
PyTorch allocator, and the pinned Full=1,146,880 is met by the native path while
Humming resolves 1.11–1.13 M. Telemetry, the tied LM head cost and the c16-below-c8
explanation are in `control/gemma4-12b-qat-gguf-compact/runs/T018-COMPUTE-OPTIMIZATION.md`.

## T018.1-SWA-DECODE — 2026-11-29 (from `abeae55c14`)

Asked whether Gemma4 12B SWA decode should move to FlashInfer's non-tensor-core
paged decode. Measured the real split first: with CUDA events around each decode
attention call, the 40 SWA layers cost 11.49 / 11.94 / 12.29 ms per step at
b8 / b16 / b32 against 2.67 / 2.92 / 4.23 ms for the 8 Full layers — 50 % of the
c8 ITL, 18 % at b16, 14 % at b32. Isolated at the production geometry the
FlashInfer wrapper is 1.92× / 1.34× / 0.98× faster than the Triton kernel, so the
candidate was wired in (one plan per step out of graph, capture-stable buffers,
existing SWA pool indices, no D2H, no copy). In-model the same 40 layers only drop
to 9.93 / 10.00 / 12.07 ms, and in the production service at the target pools c8
lands at 233.98 TPS against the 237.81 baseline (−1.6 %, with TTFT moving +2.3 % in
a decode-only change, i.e. inside the cell's own noise). Closed, default off
(`SGLANG_GEMMA4_SWA_FLASHINFER_DECODE`); the SWA decode step is 40 layers of
DRAM-resident FP8 KV, not one hot kernel, and the kernel-level win does not survive
the surrounding step. Two real defects were found and fixed on the way (SWA vs Full
KV head geometry, and bucket-sized vs live-batch planning on replay). Evidence:
`control/gemma4-12b-qat-gguf-compact/runs/T018.1-SWA-DECODE.md`.

## T018.2-CHUNKED-LM-HEAD — 2026-11-29 (from `af56f6bc70`)

The tied head is the checkpoint's `token_embd.weight`: Q6_K (not Q4_0), 262,144 ×
3,840, 825,753,600 B, tied to `lm_head` and served through `ggml_mul_mat_a8` with
int8-quantised activations. That kernel streams 825 MB in 13.06 ms at b32 — 63 GB/s,
i.e. latency bound, not bandwidth bound. Streaming the same bytes through
`ggml_dequantize` and a bf16 tensor-core GEMM instead reaches 6.13 ms (target was
< 8 ms), with 8,192-row chunks so the batch shares one sequentially reused ~60 MiB
temporary buffer; the checkpoint stays the only resident copy and no KV capacity was
traded (pool byte-identical in the graph). Under the production decode graph the b32
step drops 34.90 → 28.32 ms (−18.9 %), service c32 goes 222.28 → 243.63 TPS (+9.6 %),
and on the real head input the new arithmetic is 2.2× closer to an FP32 oracle than
the int8 MMQ kernel (max |Δ| 0.44 vs 0.98 on a 30.0 peak). At b16 the incumbent is
already bandwidth saturated (1.04×; step 22.13 → 21.97 ms), and the c16 service cell's
larger swing is the documented c16 cache variance — TTFT and hit rate move with it
while the head is ineligible during prefill. Default on for decode batches 16–64
(`SGLANG_GGUF_CHUNKED_LMHEAD`, `…_MIN_M`, `…_MAX_M`, `…_CHUNK`); small batches, other
linears, prefill, attention, Humming and the tier cache are untouched. Evidence:
`control/gemma4-12b-qat-gguf-compact/runs/T018.2-CHUNKED-LM-HEAD.md`.

## T018.3-PREFILL-FA2 — 2026-11-29 (from `9736f8cef3`)

Accounting first, from the existing cell records plus the DeviceTimer counters: at c32
the 134.53 s bench window is 102.06 s of extend (75.9 %) and 31.62 s of decode
(23.5 %) with 0.63 % GPU idle, so 243.63 TPS is a prefill-throughput number — 3 692
prompt tokens/s, of which only 0.178 of the tokens came from cache. Decode runs at
29.4 of 32 requests on the measured 28.32 ms b32 step, i.e. batching is not the loss.
FA2 (`SGLANG_FA2_RAGGED_EXTEND`) is off by default, so coverage was 0. Reusing the
T015 bounded sub-batch unchanged and raising the transient budget from 32 to 128 MiB
puts this geometry — 1 KV head x 512 dim x 2 tensors x 2 B = 2 048 B per prefix token
— at exactly 65 536 prefix tokens per group; every eligible forward then plans
(`skip_over_budget = 0` on both c8 and c32) and extend drops 11.1 % at c8, 4.5 % at
c16, 4.3 % at c32, giving +5.6 % / +3.0 % / +3.3 % TPS with decode seconds unchanged
in every pair. The grouping path itself is verified bitwise at 16/1/512 (4 x 36 864
tokens -> 4 groups, identical output) and is not needed by these loads, whose largest
forward prefix is 23 302 tokens. One real constraint: at the frozen .96 pools the
128 MiB transient is a fatal CUDA OOM unless
`PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`; a 64 MiB free-memory floor now
turns that into the documented Triton fallback (verified in service: no OOM, control
TPS). Deployment exports: `SGLANG_FA2_RAGGED_EXTEND=1`,
`SGLANG_T011_BF16_PREFIX_BUDGET_MB=128`, `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`.
Evidence: `control/gemma4-12b-qat-gguf-compact/runs/T018.3-PREFILL-FA2.md`.

## T019.1-L1-CACHE-REUSE — 2026-11-30 (from `a08a8afd60`)

The fixed 32×4 c32 load could reuse 58.70 % of its prompt tokens and reused 16.92 % at
SWA=40,960; a controlled SWA sweep on the same load (40,960 → 81,920 tokens) gives
249.33 / 280.71 / 338.02 / 366.05 / 412.96 / **446.07** TPS and 16.92 / 19.84 / 37.98 /
44.30 / 53.40 / **58.70 %** hits — the token-trie oracle exactly, with extend 98.94 →
44.48 s and decode flat, at the cost of Full 1,119,135 → 300,595 tokens. That setting is
**not** a deployment default: the complete 40-client × 20-round C-8 cell then runs at
55.62 TPS (800/800, 6.56 % hits vs 90.39 % oracle, 9.12 M Full tokens evicted) and the hot
32×20 c32 cell at 59.89 TPS (640/640, 14.59 %). The complete C-8 cell at 40,960 is 50.60 TPS
(800/800, 1.10 %, SWA pool exhausted at 98 free tokens, 226.9 k Full evictions). Both long
cells therefore fail on opposite sides of the same 22.6 GB budget; with SWA at 163,840 B per
cached token against Full's 8,192 B, 40 clients × (live window + tail) already need 13.4 GB
of SWA before weights and Full. PR #26907's eviction-suffix retention is absent and #27210's
arbitrary-endpoint lock split is absent (whole-node lock increment before the window check);
neither was ported because capacity alone closes the short-c32 gap and neither changes the
memory trade. Production stays at 40,960. Evidence:
`control/gemma4-12b-qat-gguf-compact/runs/T019.1-L1-CACHE-REUSE.md`.

## T019.2-HYBRID-RESIDENCY — 2026-11-30 (from `e9cffd6131`)

Hybrid KV residency and recovery at the frozen SWA 40,960. **#34653's out-of-window slot
freeing is already present and default-on** in the fork (env default True, insert path
`unified_radix_cache.py:3586`, decode eviction every 128 steps, early SWA lock release),
so item 1 is an audit with no port. **Host SWA backup failure fixed**: a node that has both
its device window and a host copy is never inserted into the host LRU
(`_attach_swa_host_value` only adds `value is None` nodes), so the host SWA pool filled with
163,840 B/token duplicates of live windows and D→H backups were dropped as
`host_capacity_after_reclaim` with `host_evicted = 0`; new `swa_host_duplicates` index +
`SWAComponent._reclaim_host_duplicates` frees only the redundant host layer (never the
device window, never a host-only copy, never an in-flight/locked value, bottom-up under
write_through). A real-service probe now records **0 drops** versus T017's 15.
**Extent manifest on normal exit fixed**: the index only existed after a 1 GiB WAL
checkpoint that real cells never reached, and `release_host_resources()` never closed the
backend; a 30 s time-based WAL checkpoint plus `HiCacheController.close_storage_backend()`
now publish it — probe manifest 1,481,276 B / 7,432 entries, parsed after restart.
The provisional write-back hash-anchor gate now reaches L3. The r3l coverage gap was a teardown
drain race, fixed by a coverage-driven bounded drain (manifest predicate from `l3_coverage.py`,
10 s WAL checkpoint, 900 s cap); r3m/r3n/r3p then drained completely (10,306/10,306 Full,
1,024/1,024 final SWA) and cold-restored. **Restore is accepted; the residual logprob gap is a
mixed chunk-shape numerics artefact, not a cache defect.** A no-storage-backend L2 probe
(`l2_probe.py`/`run-l2.sh`) reproduced the gap bitwise identically to the Extent arm, exonerating
L3; the stored pages are byte-identical across three prime processes; an env-gated read-only dump
(`SGLANG_DIAG_DUMP_PAGES`) shows the D→H copy and the H→D load byte-exact for both components, and
a completion-time dump (`run-l2-reqkv-m2`/`m3`) shows the device-resident and restored-context
1-token recomputes write **bitwise identical** Full K/V (slots 10,397 vs 15,657, and 10,398 vs
15,658), so the restored context is bitwise equivalent to the device context. Every like-for-like
comparison is exact (`d1` N=1 and `c1` N≥8 → `max|Δ| = 0.0`); only the N=0 arms differ
(1.65…3.06), because the device cell binds the prime's 64-token-chunk KV while the restored cell
binds the recompute's 1-token-extend KV, and under `fp8_e5m2` that crosses one quantisation bin on
~80 % of Full-V elements. Acceptance evidence for items 1–4 is complete.

**Item 5 ran.** Six paired cells at the frozen argv (SWA 40,960, Full 1,146,880, HiCache 8 GiB,
write_back, chunked prefill 2,048), sequential with a per-cell lock and a fresh extent dir, only the
tier varying; all completed with zero failures. C-8 40×20 (800/800): l1 46.83, l2 50.15 (+7.1 %),
l3 63.85 TPS (**+36.4 %**), hit 3.5→7.4→42.5 %, extend forward 4,120→3,828→2,585 s. Long context
(96 clients × 31.3K, 480/480): l1 36.05, l2 38.22 (+6.0 %), l3 33.01 (**−8.4 %**) — L3's forward time
equals L2's (3,177.5 vs 3,175.8 s) but 14,453 extent writes (95.76 GB; the 122.9 GB figure is the
device→host copy volume) buy only 86,536 prefetched tokens at a working set ~1.75× L1+L2, so wall
clock rises 508 s and duty falls to 85.3 %. T010's
96×6/36.5K shape does not fit the 12B 32,767 context, so the adapter keeps its 96-client working set
at 5 rounds. Closing the long-context L3 gap needs a durable-token backup gate or a slower-backup
policy, both outside the frozen production configuration. Evidence: `control/gemma4-12b-qat-gguf-compact/runs/T019.2-HYBRID-RESIDENCY.md`.

## T019.3-CACHE-REUSE-AND-WRITE-AMPLIFICATION — 2026-12-01 (from `3127dfc3d1`)

Analysis-only review of the T019.2 tier cells — no service started, no benchmark re-run, no capacity or policy
change. Report: `control/gemma4-12b-qat-gguf-compact/runs/T019.3-CACHE-REUSE-AND-WRITE-AMPLIFICATION.md`, generated
by `runs/t0193/{reduce.py,build_report.py}` from `report-data.json`. **Misses are dominated by history L3 never
held**: of the 5,054,202 unserved reusable C-8 tokens, 2,699,514 (53.4 %) belong to requests whose anchor was
host-backed but not L3-durable, so the storage query returned zero pages (`revoked:miss` 4,092 / 6,252) and the
request recomputed; only 12 / 7 recomputes had `final_storage_survivability=l3`. The 122.9 GB quoted for long L3 is
the device→host copy volume (Full 76.32 + SWA 46.60 GB), not extent writes (95.76 GB written, 46.00 GB recycled,
into a 34.36 GB store) — T019.2 §5's wording is corrected in place. Write amplification is 2.4–3.5× at L3 and
2.1–3.7× at the host tier, 80.7 % of C-8 extent bytes are SWA window pages, and C-8's store is written 4.4× its
capacity. SWA tail-window residency is all-or-nothing per session (C-8 L1+L2+L3 326/760, long 29/384 fully
resident; only 87 session-rounds in all six cells lost the window alone). KV correctness of cold restore is
unchanged and exact; the residual gap is fp8 chunk-shape numerics. No fix is chosen — report §7 lists the levers
(durability coverage vs write volume, promotion capacity, SWA page dominance, rewrite suppression).

## T020-12B-L1-PERFORMANCE — 2026-12-01 (from `70347b7922`, new Goal)

L1-only compute baseline for the 12B QAT Q4_0 GGUF deployment; the T019 three-tier line is paused and no
cache mechanism is exercised here (`--enable-hierarchical-cache` absent, `Host: 0 %` cached tokens in every
serving cell). Capacity was treated as a free variable: serving cells pin 131,072 Full tokens instead of
1,146,880 (8.3 GB released) at no measurable cost, while the b32/30K cell needs 964,096 Full tokens plus a
7.4 GB SWA pool and therefore forces chunk 256 — 30K's 1,403 tok/s prefill is that geometry, not the
production one. Report: `control/gemma4-12b-l1-performance/runs/T020-L1-PERFORMANCE.md`.

Official clients only. Decode b32 at 128 output tokens, distinct contexts: **1K 27.20 ms/step (1,186 tok/s),
8K 30.64 (1,053), 16K 34.30 (940), 30K 40.80 (791)**; with one shared prompt 1K 24.80 (1,301, +9.7 %) and 30K
35.96 (897, +13.5 %), i.e. 10–14 % of decode is L2 page-sharing locality. Service c32, 320 requests,
`--request-rate inf`, 100 % device cache hit: **64→256 1,432 tok/s (TPOT 20.93 ms), 1024→256 1,183 tok/s
(TPOT 25.52 ms)**, concurrency 31.94.

Decomposition is native CUDA-graph kernel time with a geometry audit (40 SWA + 8 Full attention launches per
step, launch ratio exactly 5.0, 48 split-K reduces): Humming flat **10.4 ms**, LM head flat **6.3 ms**, SWA
attention flat **7.6 ms** (window-bounded), Full attention **0.60→3.55→6.90→12.44 ms** for 1K→8K→16K→30K,
norm/reduce/rope/act/store ≤1.9 ms. Shares at 30K: Full attention 31.9 %, Humming 26.8 %, SWA attention
19.5 %, LM head 16.2 %, rest 5.6 %. Bandwidth: full attention 605–632 GB/s, SWA 708 GB/s, Humming ~600 GB/s —
attention and GEMM are both near DRAM saturation, while **LM head runs at 131 GB/s (16 % of peak)**, the only
bucket with real headroom. Consequence for the TileLang port decision: the remaining prize is bytes per step
(KV volume or page sharing), not tensor-core math — consistent with T018.1's null result for the non-TC SWA
decode path.

One defect fixed: `bench_serving --model <file>.gguf` made the client expand the whole GGUF checkpoint on the
host (~1 GB/s to 19.9 GB, OOM-killed before the first request at 64 prompts, `rc=137`); `check_chat_template`
now short-circuits `.gguf` with 4 unit tests. No production compute-path defect was proven, so no compute
change was made. V100 `E057`/`E061` handover remains blocked: `gpushare-v100` refuses TCP on 53003 and 22.

## T020.1-12B-L1-CONVERGENCE — 2026-12-01 (from `f01c293703`)

Convergence pass on the L1 baseline, no code change. Report:
`control/gemma4-12b-l1-performance/runs/T020.1-CONVERGENCE.md`.

Verified every official number against the client's own raw output (9/9 identity checks) and found that the official
client's 30K decode number (790.57 tok/s) is a lower bound: the trace implies 821.18 and the server's steady-state
counter 820.17, with an in-step bubble of ~0, so the difference is the response path rather than the GPU. Steady-state
c32 on the E4B driver (32 clients, 90 s, rotate/cached): **819.20 / 1,001.24 tok/s**, identical to four significant
digits at chunk 2,048 and 4,096, with 69.5 / 98.2 % device hit rate, 94.8–96.5 % SM duty and 74.4–85.0 % memory
controller. The official c32 pair moves 515.57 → 522.94 tok/s cold (+1.4 %) and 1,182.91 → 1,173.83 hot (−0.8 %), and a
FULL→SWA capacity trade (131,072/40,960 → 81,920/65,536) is neutral while max SWA usage falls 1.00 → 0.62, so the
sliding pool was never the prefill limiter.

Prefill audit: the logits path already prunes to the completing requests — the cold trace shows prefill head kernels at
3 rows (softcap grid 768) and 1 row, 0.34 s of a 157 s cell — so there is no full-sequence logits work to remove and
the full-logprob path was left untouched. Prefill is arithmetic-bound: 327,680 prompt tokens in 59.7 s of Humming GEMM
(~90 % of the card's int8 peak). GPU time on the all-hot c32 cell is humming 40.5 %, LM head 24.2 %, SWA decode 23.0 %
at 96.8 % duty; on the cold cell humming 55.0 %, prefill attention 13.4 %, SWA decode 12.6 %, LM head 10.4 %.

Corrected T020's bandwidth error: NCU counters give the head's dequant kernel 25.81 MB read + **60.18 MB written** per
8,192-row chunk in 114.59 µs, so the LM head's true traffic is **4.82 GB/step at 760 GB/s (90 % of the 841 GB/s copy
roofline)**, not the 131 GB/s / 5–6× headroom claimed earlier (that counted only the packed Q6_K weights). Documented
a reproducible crash in the over-subscribed envelope (32 × (1,024+1,024) sliding slots against a 40,960 pool): retraction
then `cudaErrorIllegalAddress` in `process_batch_result_prefill`; not fixed here because the fix is in the T019.2
admission/retraction core, and the report states the sizing constraint instead.

## T020.2-FUSED-Q6K-HEAD — 2026-12-01 (from `2cd93e56b9`)

The tied Q6_K head is now a single fused dequant-GEMM (TileLang, SM86), replacing "dequantise 8,192-row
chunks into bf16 scratch, then cuBLAS". One CTA owns 64 consecutive vocabulary rows, reads the raw 210-byte
`block_q6_K`, unpacks it in shared memory, evaluates `d * scales * (q6-32)` in fp32, rounds to bf16 exactly where
the old path rounded, and accumulates on tensor cores in fp32 — no expanded weights in global memory, no
requantisation, no int8 activations, no second resident copy. Report:
`control/gemma4-12b-l1-performance/runs/T020.2-FUSED-Q6K-HEAD.md`.

Kernel at the fixed shape M=32/N=262144/K=3840: **2.11 ms vs 6.15 ms** (2.9×, −66 %), 390 GB/s of packed weight
read, i.e. dequant/MMA bound rather than DRAM bound (0.83 GB read = 0.98 ms at the 841 GB/s copy roofline). The
specified tile 32×64×256/4 warps/1 stage was also the fastest of five swept configurations. Accuracy on the real
head and real activations: 2.5e-3 relative vs an fp32 oracle against the deployed path's 3.3e-3, so the new path is
the more accurate one; vs the deployed path 1.5e-3 at logits peak 2.28. CUDA-graph capture/replay is bit-identical.

Service A/B with only `SGLANG_GGUF_FUSED_Q6K_HEAD` differing (same code, pools, chunk and load): b32 1K decode
**1,180.1 → 1,369.7 tok/s (+16.1 %)**, 27.33 → 23.55 ms/step; c32 1024→256 all-hot **1,173.46 → 1,356.25 tok/s
(+15.6 %)**, TPOT 25.69 → 21.81 ms; steady cached **1,001.24 → 1,183.29 tok/s (+18.2 %)**; steady rotate 819.20 →
910.22 (+11.1 %). TTFT and cache hit rates are unchanged, so the gain is pure decode head work. nsys shows the head
falling from 19.3 % (6.34 ms/step) to 7.7 % + 0.3 % softcap (2.33 ms/step) and NVML memory-controller utilisation
falling 84.1 → 75.9 % at higher throughput, which independently confirms the 4.82 GB → 0.83 GB traffic cut. The old
chunked path is retained and `SGLANG_GGUF_FUSED_Q6K_HEAD=0` restores it exactly (verified by the off-arm of every
pair); 4 unit tests cover decode equality, fallback, eligibility and the padded short-batch path.

## T020.3-HUMMING-DECODE — 2026-12-01 (from `bfaf19ee72`)

One bounded pass over Humming's own `TuningConfig` for the six GEMM shapes of the b32 decode step; no new kernel,
no parameter search. Report: `control/gemma4-12b-l1-performance/runs/T020.3-HUMMING-DECODE.md`.

Outcome: **`num_ctas_per_sm=2` for the heuristic bucket `16 < M <= 32` only**, everything else (tile shape, warp
shape, stream-K, stages) as the heuristic chose, and every other bucket byte-identical so prefill and the
compiled-kernel count are untouched. On the real shapes at M=32: gate_up 105.8 → 102.6 µs, down_proj 65.7 → 61.8,
qkv 33.1 → 31.0, o_proj neutral. Service A/B with only `SGLANG_HUMMING_DECODE_TUNING` differing: **b32 1K decode
1,374.8 → 1,401.7 tok/s (+1.95 %)**, **c32 1024→256 1,357.92 → 1,384.05 (+1.92 %)**, steady cached p50 6.600 →
6.516 s, rotate 8.47 → 8.36 s; traced Humming per step **14.030 → 13.356 ms** with every other class unchanged.
Numerics ≤2 bf16 ULP (output rounding of a different CTA split); weights, weight format, KV capacity and kernel
count unchanged; the override is guarded by Humming's own `max_smem_size` ceiling and defaults on
(`SGLANG_HUMMING_DECODE_TUNING=""` restores the heuristic).

Two mechanisms were closed with evidence, not silently dropped: **disabling stream-K is slower on all six shapes
(5–16 %)** — at M=32 the output tile count is 15–120, at or below the 82 SMs, so split-K is precisely what creates
the parallelism — and **`evict_weights_first` does not exist in humming 0.1.12** (no field in `TuningConfig`, no
L2 cache-hint plumbing in `csrc/launcher/*`), so upstream #130's third mechanism could not be evaluated at all.

**1,500 TPS was not reached and is not reachable by configuration**: applying each shape's own best config is worth
≈0.55 ms/step against the 2.2 ms the target needs. The L1 performance line is frozen at b32 1K decode 23.01 ms/step
(1,401.7 tok/s) — Humming 13.36 ms, SWA decode attention 7.72 ms, fused Q6_K head 2.27 ms — because the remaining
wins are a different kernel (M=32-specialised tile, fused projections) or fewer KV bytes per step, not tuning.
