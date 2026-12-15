# T007-B CPU capacity reproduction

Status: ACTIVE; initial WIP scaffold.

The experiment uses `_swa_cache` with a 1-token page, 1,023-token SWA window,
independent Full/SWA logical pool capacities, 40 request rows, and 32,768-token
request contexts. Backing KV tensors use a one-dimensional physical head to keep
the CPU fixture small. Production cache operations and Rust TreeCore remain in
use.

The earlier `/data/tmp/T007` lifecycle test is retained as the starting point;
its two passing tests are not acceptance evidence for T007-B. The implementation
and final evidence will be kept in this directory. No GPU or production runtime
policy changes are part of this experiment.
