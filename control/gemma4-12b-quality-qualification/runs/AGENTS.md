# Run artefacts

Raw output for T021 lives outside the repo:
`/data/sglang-hicache/gemma4-12b/runs/t021/<arm>/...`

Scripts here are the reproducible harness. Each script records the tree identity,
env, argv and item set it used. GPU work takes
`/tmp/f1-r16b-gpu-exclusive.lock`; only one arm may hold the GPU at a time.
