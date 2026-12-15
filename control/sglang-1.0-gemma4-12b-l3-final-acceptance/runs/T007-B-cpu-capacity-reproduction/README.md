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
outputs are not preserved; it uses the benchmark's deterministic per-client
simulated outputs and labels that limitation in its artifacts. No GPU or
production runtime policy changes are part of this experiment.
