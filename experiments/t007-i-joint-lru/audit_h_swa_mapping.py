#!/usr/bin/env python3
"""Replay T007-H E through send559 and trace SWA row IDs across device packs."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

os.environ["CUDA_VISIBLE_DEVICES"] = ""
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
H_PATH = ROOT / "experiments/t007-h-unified-memory/run_t007_h.py"
spec = importlib.util.spec_from_file_location("t007_h_mapping_driver", H_PATH)
h = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = h
spec.loader.exec_module(h)


def node_values(core, node_id, component):
    value = core.get_component_device_value(node_id, component)
    return [] if value is None else [int(x) for x in value.tolist()]


def digest(values):
    return hashlib.sha256(",".join(map(str, values)).encode()).hexdigest()[:16]


def sha256_file(path: Path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def snapshot_refs(core, full_ct, swa_ct):
    refs_by_row: dict[int, list[dict]] = defaultdict(list)
    nodes = []
    for node in core.get_all_node_ids():
        node = int(node)
        if node == int(core.root_node_handle()):
            continue
        full = node_values(core, node, full_ct)
        swa = node_values(core, node, swa_ct)
        nodes.append({
            "node_id": node,
            "full_count": len(full),
            "full_sha256": digest(full),
            "swa_count": len(swa),
            "swa_sha256": digest(swa),
            "pairable_by_offset": len(full) == len(swa),
        })
        for offset, row in enumerate(swa):
            refs_by_row[row].append({
                "node_id": node,
                "offset": offset,
                "owner_virtual_id": full[offset] if len(full) == len(swa) else None,
            })
    return refs_by_row, nodes


def snapshot_ref_owner_counts(core, full_ct, swa_ct):
    """Compact TreeCore SWA row -> Full owner-id occurrence counts at a pack boundary."""
    pairs: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    unpairable_rows: dict[int, int] = defaultdict(int)
    for node_id in core.get_all_node_ids():
        if int(node_id) == int(core.root_node_handle()):
            continue
        full = node_values(core, node_id, full_ct)
        swa = node_values(core, node_id, swa_ct)
        if len(full) != len(swa):
            for row in swa:
                unpairable_rows[row] += 1
            continue
        for owner_id, row in zip(full, swa):
            pairs[row][owner_id] += 1
    return pairs, unpairable_rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--through-send", type=int, default=559)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.through_send < 0:
        raise ValueError("send position must be nonnegative")
    args.out.parent.mkdir(parents=True, exist_ok=True)

    raw, order = h.d.build_fixture()
    fixture = h.d.prepare_history_fixture(
        raw, continuous_history=False, checkpoint_on_finish=True
    )
    limit = args.through_send + 1
    fixture = fixture[:limit]
    frozen_path = Path("/data/tmp/T007/T007-D-20261216/cells/fixed-52480/fixed-52480.json")
    frozen = json.loads(frozen_path.read_text())["requests"][:limit]
    identity = lambda rows: [
        (row["send_position"], row["client"], row["round"], row["prompt_sha"])
        for row in rows
    ]
    if identity(fixture) != identity(frozen):
        raise AssertionError("focused replay request identities differ from frozen E fixture")

    cache, allocator, runtime = h.build_native_cache()
    core = cache.tree_core
    binary = Path(core._bindings.__file__).resolve()
    binary_sha256 = hashlib.sha256(binary.read_bytes()).hexdigest()
    frozen_h = json.loads(
        Path("/data/tmp/T007/T007-H-20261216/E-final/E-unified-memory.json").read_text()
    )
    expected_binary_sha256 = frozen_h["runtime"]["rust_binary_sha256"]
    if binary_sha256 != expected_binary_sha256:
        raise AssertionError(
            f"focused H replay Inspector differs from frozen H: {binary_sha256} != {expected_binary_sha256}"
        )
    swa_band = allocator.swa_attn_allocator
    full_band = allocator.full_attn_allocator
    swa_ct = h.d.ComponentType.SWA
    full_ct = h.ComponentType.FULL
    original_pack = swa_band.pack_on_device
    pack_events = []
    match_consumer_checks = []
    active_send = {"position": None}
    pack_log_path = args.out.parent / "device-pack-transitions.jsonl"
    pack_log = pack_log_path.open("w")

    original_prefix_indices = cache.prefix_device_indices

    def checked_prefix_indices(req):
        # This is the exact owner-id vector written to the request row after a
        # production match. Attention read tables translate these virtual IDs;
        # they do not consume TreeCore's SWA metadata tensor.
        owner_ids = original_prefix_indices(req).to(torch.int64)
        count = min(len(owner_ids), h.WINDOW)
        tail = owner_ids[-count:] if count else owner_ids
        storage_rows = allocator.storage.window_ids(
            swa_band.sub_pool_name, tail
        ).to(torch.int64)
        read_map = allocator.id_spaces()[swa_band.sub_pool_name].read_v2p
        runtime_rows = tail if read_map is None else read_map[tail]
        p2v = swa_band.ids.physical_to_virtual.to(torch.int64)
        full_rows = full_band.ids.translate(owner_ids)
        full_p2v = full_band.ids.physical_to_virtual.to(torch.int64)
        inverse_ok = (
            bool(torch.equal(p2v[storage_rows], tail)) if count else True
        )
        full_inverse_ok = (
            bool(torch.equal(full_p2v[full_rows], owner_ids))
            if len(owner_ids)
            else True
        )
        row = {
            "send_position": active_send["position"],
            "joint_owner_prefix_tokens": len(owner_ids),
            "window_owner_ids_checked": count,
            "full_owner_rows_all_mapped": bool((full_rows > 0).all().item()) if len(owner_ids) else True,
            "full_p2v_inverse_matches_owner": full_inverse_ok,
            "storage_current_rows_all_mapped": bool((storage_rows > 0).all().item()) if count else True,
            "runtime_read_rows_all_mapped": bool((runtime_rows > 0).all().item()) if count else True,
            "runtime_read_rows_equal_storage_current_rows": bool(torch.equal(runtime_rows, storage_rows)),
            "current_swa_p2v_inverse_matches_owner": inverse_ok,
            "owner_virtual_ids_sha256": hashlib.sha256(owner_ids.cpu().numpy().tobytes()).hexdigest(),
            "current_swa_read_rows_sha256": hashlib.sha256(storage_rows.cpu().numpy().tobytes()).hexdigest(),
        }
        row["matched_prefix_read_mapping_valid"] = all(
            row[k]
            for k in (
                "full_owner_rows_all_mapped",
                "full_p2v_inverse_matches_owner",
                "storage_current_rows_all_mapped",
                "runtime_read_rows_all_mapped",
                "runtime_read_rows_equal_storage_current_rows",
                "current_swa_p2v_inverse_matches_owner",
            )
        )
        match_consumer_checks.append(row)
        return owner_ids

    cache.prefix_device_indices = checked_prefix_indices

    def track_swa_pack():
        ref_owner_counts, unpairable_rows = snapshot_ref_owner_counts(
            core, full_ct, swa_ct
        )
        p2v = swa_band.ids.physical_to_virtual.to(torch.int64)
        v2p = swa_band.ids.virtual_to_physical.to(torch.int64)
        transition_rows = []
        pair_count = 0
        for tree_row, owners in ref_owner_counts.items():
            row_owner = int(p2v[tree_row].item()) if 0 <= tree_row < p2v.numel() else 0
            for owner_id, occurrences in owners.items():
                pair_count += 1
                current_row = int(v2p[owner_id].item()) if 0 <= owner_id < v2p.numel() else 0
                transition_rows.append({
                    "tree_row": tree_row,
                    "owner_virtual_id": owner_id,
                    "occurrences": occurrences,
                    "pre_pack_tree_row_p2v_owner": row_owner,
                    "pre_pack_owner_v2p_row": current_row,
                    "pre_pack_mapping_matches": row_owner == owner_id and current_row == tree_row,
                })
        for tree_row, occurrences in unpairable_rows.items():
            row_owner = int(p2v[tree_row].item()) if 0 <= tree_row < p2v.numel() else 0
            transition_rows.append({
                "tree_row": tree_row,
                "owner_virtual_id": None,
                "occurrences": occurrences,
                "pre_pack_tree_row_p2v_owner": row_owner,
                "pre_pack_owner_v2p_row": int(v2p[row_owner].item()) if 0 < row_owner < v2p.numel() else 0,
                "pre_pack_mapping_matches": None,
            })
        result = original_pack()
        p2v_after = swa_band.ids.physical_to_virtual.to(torch.int64)
        v2p_after = swa_band.ids.virtual_to_physical.to(torch.int64)
        mapping_changes = moved_occurrences = 0
        changed_rows = []
        for row in transition_rows:
            tree_row = row["tree_row"]
            owner_id = row["owner_virtual_id"]
            post_row = (
                int(v2p_after[owner_id].item())
                if owner_id is not None and 0 <= owner_id < v2p_after.numel()
                else None
            )
            post_tree_owner = int(p2v_after[tree_row].item()) if tree_row < p2v_after.numel() else 0
            row["post_pack_owner_v2p_row"] = post_row
            row["post_pack_tree_row_p2v_owner"] = post_tree_owner
            row["tree_row_retained_by_pack"] = True
            if owner_id is not None and post_row != row["pre_pack_owner_v2p_row"]:
                mapping_changes += 1
            if owner_id is not None and (post_row != tree_row or post_tree_owner != owner_id):
                moved_occurrences += row["occurrences"]
            if (
                row["pre_pack_mapping_matches"] is not True
                or (owner_id is not None and (post_row != tree_row or post_tree_owner != owner_id))
                or (owner_id is None and post_tree_owner != row["pre_pack_tree_row_p2v_owner"])
            ):
                changed_rows.append(row)
        event = {
            "send_position": active_send["position"],
            "band": swa_band.sub_pool_name,
            "grow_up": bool(swa_band.grow_direction == "up"),
            "tree_ref_mapping_change_count": mapping_changes,
            "tree_ref_moved_occurrences": moved_occurrences,
            "tree_row_count": len(ref_owner_counts) + len(unpairable_rows),
            "tree_owner_pairs_seen": pair_count,
            "device_pack_count_after": getattr(swa_band, "_stats_n_device_packs", 0),
            "transition_rows": changed_rows,
        }
        pack_log.write(json.dumps(event, separators=(",", ":")) + "\n")
        pack_log.flush()
        pack_events.append({key: value for key, value in event.items() if key != "transition_rows"})
        return result

    swa_band.pack_on_device = track_swa_pack
    rows = []
    previous = {}
    focused = None
    try:
        for item in fixture:
            active_send["position"] = item["send_position"]
            prior = previous.get(item["client"])
            row = h.run_request_interval128(
                cache,
                allocator,
                item,
                [],
                prior_node_id=None if prior is None else prior["finish_node_id"],
                prior_prompt_node_id=None if prior is None else prior["prompt_node_id"],
                checkpoint_on_finish=True,
            )
            if row["full_hit_tokens"] > row["oracle_tokens"] or row["joint_prefix_tokens"] > row["oracle_tokens"]:
                raise AssertionError("focused replay produced a hit above the offline Oracle")
            errors = allocator.verify_byte_accounting()
            h.assert_release_guard(
                errors,
                row["lock_returned_after_release"] and row["decode_owned_tokens_after_release"] == 0,
                cache.req_to_token_pool.available_size(),
            )
            previous[item["client"]] = {
                "finish_node_id": row["finish_node_id"],
                "prompt_node_id": row["prompt_node_id"],
            }
            rows.append({
                "send_position": item["send_position"],
                "client": item["client"],
                "round": item["round"],
                "prompt_sha": item["prompt_sha"],
                "oracle_tokens": row["oracle_tokens"],
                "full_hit_tokens": row["full_hit_tokens"],
                "joint_hit_tokens": row["joint_prefix_tokens"],
                "released": row["lock_returned_after_release"] and row["decode_owned_tokens_after_release"] == 0,
            })
            if item["send_position"] == args.through_send:
                refs_by_row, node_rows = snapshot_refs(core, full_ct, swa_ct)
                owner_pairs = []
                unpaired_refs = []
                current_stale_refs = []
                for node in core.get_all_node_ids():
                    node = int(node)
                    if node == int(core.root_node_handle()):
                        continue
                    full = node_values(core, node, full_ct)
                    swa = node_values(core, node, swa_ct)
                    if len(full) != len(swa):
                        unpaired_refs.extend({"node_id": node, "tree_row": p} for p in swa)
                        continue
                    for offset, (owner_id, tree_row) in enumerate(zip(full, swa)):
                        owner_pairs.append((node, offset, owner_id, tree_row))
                full_v2p = full_band.ids.virtual_to_physical.to(torch.int64)
                swa_v2p = swa_band.ids.virtual_to_physical.to(torch.int64)
                swa_p2v = swa_band.ids.physical_to_virtual.to(torch.int64)
                read_map = allocator.id_spaces()[swa_band.sub_pool_name].read_v2p
                for node, offset, owner_id, tree_row in owner_pairs:
                    current_row = int(swa_v2p[owner_id].item()) if 0 <= owner_id < swa_v2p.numel() else 0
                    old_owner = int(swa_p2v[tree_row].item()) if 0 <= tree_row < swa_p2v.numel() else 0
                    if tree_row != current_row or old_owner != owner_id:
                        current_stale_refs.append({
                            "node_id": node,
                            "offset": offset,
                            "owner_virtual_id": owner_id,
                            "owner_physical_full_id": int(full_v2p[owner_id].item()) if 0 <= owner_id < full_v2p.numel() else 0,
                            "tree_swa_physical_row": tree_row,
                            "current_swa_v2p_row": current_row,
                            "tree_row_current_p2v_owner": old_owner,
                            "tree_row_is_mapped": old_owner > 0,
                            "runtime_read_table_row": int(read_map[owner_id].item()) if read_map is not None and 0 <= owner_id < read_map.numel() else None,
                            "current_read_mapping_matches_storage_window_ids": current_row == int(allocator.storage.window_ids(swa_band.sub_pool_name, torch.tensor([owner_id], dtype=torch.int64))[0].item()),
                        })
                stale_by_pair = defaultdict(list)
                for ref in current_stale_refs:
                    stale_by_pair[(ref["tree_swa_physical_row"], ref["owner_virtual_id"])].append(ref)
                pack_links = defaultdict(list)
                with pack_log_path.open() as transitions:
                    for line in transitions:
                        event = json.loads(line)
                        for moved in event["transition_rows"]:
                            key = (moved["tree_row"], moved["owner_virtual_id"])
                            if key not in stale_by_pair:
                                continue
                            pack_links[key].append({
                                "send_position": event["send_position"],
                                "old_tree_row": moved["tree_row"],
                                "owner_virtual_id": moved["owner_virtual_id"],
                                "pre_pack_mapping_matches": moved["pre_pack_mapping_matches"],
                                "pre_pack_tree_row_p2v_owner": moved["pre_pack_tree_row_p2v_owner"],
                                "pre_pack_owner_v2p_row": moved["pre_pack_owner_v2p_row"],
                                "post_pack_tree_row_p2v_owner": moved["post_pack_tree_row_p2v_owner"],
                                "post_pack_owner_v2p_row": moved["post_pack_owner_v2p_row"],
                                "tree_row_retained_by_pack": moved["tree_row_retained_by_pack"],
                                "occurrences_at_pack": moved["occurrences"],
                            })
                for ref in current_stale_refs:
                    links = pack_links.get(
                        (ref["tree_swa_physical_row"], ref["owner_virtual_id"]), []
                    )
                    if links:
                        ref["causal_device_pack"] = links
                focused = {
                    "send_position": item["send_position"],
                    "hit": {k: row[k] for k in ("oracle_tokens", "full_hit_tokens", "prefix_len_after_req_init", "prefix_len_after_insert", "prompt_len") if k in row},
                    "tree_reference_counts": {
                        "swa_refs": sum(len(v) for v in refs_by_row.values()),
                        "swa_unique_rows": len(refs_by_row),
                        "full_swa_pairable_nodes": sum(x["pairable_by_offset"] for x in node_rows),
                        "unpaired_swa_refs": len(unpaired_refs),
                        "stale_swa_refs_against_current_mapping": len(current_stale_refs),
                        "unique_stale_tree_rows": len({x["tree_swa_physical_row"] for x in current_stale_refs}),
                        "stale_tree_rows_unmapped_now": sum(not x["tree_row_is_mapped"] for x in current_stale_refs),
                        "unique_stale_tree_rows_unmapped_now": len({
                            x["tree_swa_physical_row"]
                            for x in current_stale_refs
                            if not x["tree_row_is_mapped"]
                        }),
                        "stale_rows_with_direct_pack_evidence": sum("causal_device_pack" in x for x in current_stale_refs),
                        "current_owner_rows_match_runtime_read_table": all(
                            x["current_swa_v2p_row"] == x["runtime_read_table_row"] for x in current_stale_refs
                        ),
                    },
                    "stale_reference_details": current_stale_refs,
                    "unpaired_reference_details": unpaired_refs,
                    "allocator_mapping": {
                        "swa_allocated": swa_band.allocated_count(),
                        "swa_map_valid_count": int((swa_p2v > 0).sum().item()),
                        "swa_v2p_count": int((swa_v2p > 0).sum().item()),
                        "full_allocated": full_band.allocated_count(),
                        "full_map_valid_count": int((full_band.ids.physical_to_virtual > 0).sum().item()),
                        "full_v2p_count": int((full_v2p > 0).sum().item()),
                    },
                }
        if focused is None:
            raise AssertionError(f"focused send {args.through_send} not reached")
        core.sanity_check([], [])
    finally:
        swa_band.pack_on_device = original_pack
        cache.prefix_device_indices = original_prefix_indices
        pack_log.close()

    frozen_send = next(
        row
        for row in frozen_h["requests"]
        if row["send_position"] == args.through_send
    )
    frozen_swa = frozen_send["mapping_reconciliation"]["swa"]
    frozen_swa_counts = {
        "tree_value_refs": frozen_swa["tree_value_refs"],
        "tree_unique_component_ids": frozen_swa["tree_unique_component_ids"],
        "tree_unmapped_value_refs": frozen_swa["tree_unmapped_value_refs"],
        "tree_unique_unmapped_component_ids": frozen_swa[
            "tree_unique_unmapped_component_ids"
        ],
    }
    replay_swa_counts = {
        "tree_value_refs": focused["tree_reference_counts"]["swa_refs"],
        "tree_unique_component_ids": focused["tree_reference_counts"]["swa_unique_rows"],
        "tree_unmapped_value_refs": focused["tree_reference_counts"][
            "stale_tree_rows_unmapped_now"
        ],
        "tree_unique_unmapped_component_ids": focused["tree_reference_counts"][
            "unique_stale_tree_rows_unmapped_now"
        ],
    }

    result = {
        "source_baseline": "db930079c46c154c83c5a13b2e777c41e34f2486",
        "source_driver": str(H_PATH),
        "fixture": "E fixed history",
        "request_count": len(rows),
        "identities_match_frozen_prefix": identity(rows) == identity(frozen),
        "runtime": runtime,
        "rust_binary": str(binary),
        "rust_binary_sha256": binary_sha256,
        "matches_frozen_h_inspector": binary_sha256 == expected_binary_sha256,
        "frozen_h_send559_swa_counts": frozen_swa_counts,
        "replay_send559_swa_counts": replay_swa_counts,
        "replay_swa_counts_match_frozen_h": replay_swa_counts == frozen_swa_counts,
        "focused_scene": focused,
        "swa_device_pack_calls": len(pack_events),
        "swa_device_pack_tree_ref_mapping_changes": sum(e["tree_ref_mapping_change_count"] for e in pack_events),
        "swa_device_pack_events_with_tree_refs_on_sources": sum(e["tree_ref_moved_occurrences"] > 0 for e in pack_events),
        "swa_device_pack_tree_source_refs": sum(e["tree_ref_moved_occurrences"] for e in pack_events),
        "device_pack_transition_log": str(pack_log_path),
        "device_pack_transition_log_sha256": sha256_file(pack_log_path),
        "device_pack_transition_log_bytes": pack_log_path.stat().st_size,
        "actual_match_read_map_checks": match_consumer_checks,
        "swa_device_pack_events": pack_events,
        "request_rows": rows,
        "allocator_accounting_errors": allocator.verify_byte_accounting(),
    }
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("swa_device_pack_events", "request_rows")}, indent=2))


if __name__ == "__main__":
    main()
