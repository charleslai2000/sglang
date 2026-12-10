# Frontier

## sglang-1.0-gemma4-12b-l3-extent-migration
- T001 L3 Extent Storage migration — ACTIVE; M03 accepted and its three commits pushed; duplicate reclaim remains default-off. No M03 retest authorized or needed.
  - frontier: establish a native L3 recovery baseline using fast_file/page_first_direct or official file if unified-key incompatibility applies; then inspect exact legacy Extent/T019.2/E052 sources, implement the Extent backend and atomic Full/SWA group commit, and validate restart/crash recovery, reclaim and matched backend cells. Frozen M02 compute settings and M03 Rust TreeCore.
  - task: control/sglang-1.0-gemma4-12b-l3-extent-migration/tasks/T001-l3-extent-migration.md
