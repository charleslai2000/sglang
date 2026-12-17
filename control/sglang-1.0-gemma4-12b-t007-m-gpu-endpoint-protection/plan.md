# T007-M plan

Status: ACTIVE. Current decisive frontier: validate actual Unified Memory
sizing below the byte ceiling, then exercise default-off endpoint protection
through the GPU Scheduler and real model outputs.

## Established

- Baseline is `b6b9830fd62a5d10b336759f5d83a78b63519234`; worktree has unrelated
  owner edits that remain untouched.
- Native `RustUnifiedTreeCore` + `joint_lru` loaded on the M06 model path.
- With M06's `max_total_tokens=1,146,880`, ratio `.036454`, and `.96` memory
  fraction, startup sized the arena to 15,994,761,216 B, 77,467,648 B above
  this Goal's ceiling. This run is diagnostic and not qualifying evidence.
- Cold then identical request returned identical generated text; second request
  matched 5/6 prompt tokens. Output token IDs were stable; reported token
  logprobs varied and no frozen tolerance was located yet.
- The first adapter startup loaded the opt-in manager, Rust TreeCore, and
  `joint_lru`. Arena bytes equaled the full ceiling, so no request was sent;
  it was stopped to account for the separately allocated request table.
- Added an adapter startup sizing record for actual arena, fixed terms, request
  table shape, sink, and native sizing budget. The current retry targets 40,926
  SWA rows to reserve the frozen request-table allowance; it remains gated on
  the emitted actual sizing values.
- The corrected sizing run measured arena=15,911,886,848 B, request table=
  4,325,508 B (33×32,769), and allocator budget=15,916,216,320 B, all below
  the 15,917,293,568 B cap. The first real Prefill/Decode then exposed that
  lock-ref inspection is not part of the production Python TreeCore adapter;
  that server crashed at finished-checkpoint before completing the request.
  The native Full device-lock receipt intentionally has no UUID: that component
  locks to the root. The SWA receipt contains its window-boundary UUID. The
  adapter now validates the actual native semantics (anchor, skipped component,
  and SWA UUID), not an Inspector-only method or a nonexistent Full UUID. This
  fix is not yet GPU-verified.
- A subsequent request completed with endpoint handoff; repeating the same
  frozen 1,024-token prompt reached 1,023 cached tokens, but cold/warm greedy
  outputs differed. The smoke stopped before the E/F chains. A matched native
  Unified + joint_lru pair with endpoint protection OFF is being run first, with
  difference count/index and logprob delta persisted, to separate backend
  numeric behavior from endpoint integration.
- The matched ordinary fixed-pool GPU control has the same arena/token geometry
  within the byte cap and the same mismatch: cold and cold-repeat output IDs
  match exactly, but the warm 1,023-token hit differs at output token 0 and all
  256 autoregressive IDs then differ. This is evidence for cache-hit Prefill
  shape/precision behavior common to both allocators, not a Unified-only cause.
  Endpoint-ON output and association logs are the remaining minimal discriminator.
- The last server and GPU lock were stopped/reaped; GPU is idle.

## Next

1. Compare the same frozen cold/warm prompt with endpoint adaptation OFF.
2. Re-run that pair with adaptation ON; explain any output divergence before
   continuing the multi-round chain.
3. Run real-output E/F short chains, then bounded pressure if correctness holds.

## Remaining

- GPU budget-compliant sizing and adaptation request-path validation.
- Scheduler/model correctness, pressure, ownership, flush/cleanup evidence.
- Two review files, final commit/tag/push and concise closeout.
