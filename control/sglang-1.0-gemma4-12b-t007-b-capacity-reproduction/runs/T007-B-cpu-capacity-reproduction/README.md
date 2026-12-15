# T007-B CPU capacity reproduction

Status: ACTIVE; the initial scaffold was expanded after the exact single-client
oracle and 800-record fixture hash check passed.

The experiment uses `_swa_cache` with a 1-token page, 1,023-token SWA window,
independent Full/SWA logical pool capacities, 40 request rows, and 32,768-token
request contexts. The request table has 41 physical rows because row zero is
reserved for padded batches, leaving 40 usable rows. Backing KV tensors use a
one-dimensional physical head to keep the CPU fixture small. Production cache
operations and Rust TreeCore remain in use.

`run_t007_b.py` reconstructs the 40×20 prompts with the existing M06 benchmark
generator, verifies each hash against the retained L1 send log, then runs all
four capacity conditions serially through production match, allocation,
checkpoint, decode retirement, release and unlock paths. Historical fixed
outputs are not preserved. It keeps the M06 fixed-history RNG stream on the
client side for prompt hash reproduction, and uses an independent deterministic
stream for simulated server generations cached by the lifecycle. These are
neither the same as each other nor actual Gemma4 response tokens. No GPU or
production runtime policy changes are part of this experiment.

The expanded control capacities are Full=12,000,000 and SWA=12,000,000 tokens.
An initial 2,000,000/1,000,000 control was shown to be too small and is retained
only as a diagnostic run; do not treat it as one of the four final conditions.
