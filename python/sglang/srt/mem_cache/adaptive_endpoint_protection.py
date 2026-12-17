"""Experimental cache-local Full/SWA endpoint protection.

This opt-in helper uses only a real accepted prefix match to associate a
request with a prior endpoint. It deliberately does not inspect request IDs,
fixture labels, or future request data.
"""

from __future__ import annotations

import logging
from array import array
from typing import Any, Optional

from sglang.srt.mem_cache.radix_cache import RadixKey
from sglang.srt.mem_cache.unified_cache.component_type import ComponentType

logger = logging.getLogger(__name__)


class AdaptiveEndpointProtection:
    """Protect selected Full prefixes and exact trailing SWA windows."""

    def __init__(self, cache):
        if not cache.evicts_by_joint_lru:
            raise ValueError("endpoint protection requires native joint_lru")
        if cache._tree_core_backend != "rust":
            raise ValueError("endpoint protection requires the Rust TreeCore backend")
        if not cache.is_swa_enabled or cache.sliding_window_size is None:
            raise ValueError("endpoint protection requires exactly one SWA window")
        if cache.enable_session_radix_cache:
            raise ValueError("endpoint protection does not support session radix cache")
        self.cache = cache
        self.window = int(cache.sliding_window_size)
        windows = tuple(cache.window_slots())
        if len(windows) != 1:
            raise ValueError("endpoint protection requires exactly one SWA component")
        self.swa_component = windows[0]
        self.records: dict[int, dict[str, Any]] = {}
        self._next_id = 1
        allocator = cache.token_to_kv_pool_allocator
        storage = allocator.storage
        sized = storage.sized
        fixed = tuple((item.name, int(item.bytes)) for item in sized.fixed)
        logger.warning(
            "Experimental endpoint protection KV sizing: arena=%d budget=%d "
            "fixed=%s request_table_shape=%s sink=%d",
            int(allocator.arena.total_bytes),
            int(sized.budget_bytes),
            fixed,
            tuple(cache.req_to_token_pool.req_to_token.shape),
            int(storage.plan.sink_bytes()),
        )

    @staticmethod
    def _node_id(node) -> Optional[int]:
        if node is None:
            return None
        if isinstance(node, int):
            return int(node)
        value = getattr(node, "id", None)
        if value is None:
            value = getattr(node, "node_id", None)
        return None if value is None else int(value)

    def capture_match(self, req, result) -> None:
        """Save match facts temporarily; scheduler publishes only after admission."""
        req._endpoint_match_candidate = {
            "full": int(result.full_kv_hit_length),
            "joint": int(result.device_prefix_len),
            "node_id": self._node_id(result.last_device_node),
            "extra_key": req.extra_key,
            "cache_salt": req.cache_salt,
        }

    def admitted(self, req) -> None:
        candidate = getattr(req, "_endpoint_match_candidate", None)
        if candidate is not None:
            req._endpoint_admitted_match = candidate
            logger.info(
                "Experimental endpoint accepted match rid=%s full=%d joint=%d "
                "node=%s",
                req.rid,
                candidate["full"],
                candidate["joint"],
                candidate["node_id"],
            )
        req._endpoint_match_candidate = None

    def admission_rejected(self, req, reason: str) -> None:
        """Record and discard a real match that PrefillAdder did not admit."""
        candidate = getattr(req, "_endpoint_match_candidate", None)
        if candidate is not None:
            logger.info(
                "Experimental endpoint match rejected rid=%s full=%d joint=%d "
                "node=%s reason=%s",
                req.rid,
                candidate["full"],
                candidate["joint"],
                candidate["node_id"],
                reason,
            )
        req._endpoint_match_candidate = None

    def _key(self, tokens, end, extra_key, cache_salt) -> RadixKey:
        return RadixKey(
            array("q", tokens[:end]),
            extra_key=extra_key,
            is_bigram=bool(getattr(self.cache.tree_core, "is_eagle", False)),
            cache_salt=cache_salt,
        )

    def prompt_checkpoint(self, req) -> None:
        node_id = self._node_id(req.last_node)
        prompt = tuple(int(x) for x in req.origin_input_ids)
        if node_id is None or len(prompt) == 0:
            return
        path = self._path_info(node_id)
        if not path or path[-1].path_end < len(prompt):
            raise RuntimeError("prompt checkpoint is not covered by the inserted path")
        if len(prompt) not in {int(node.path_end) for node in path}:
            # Retraction can make a resumed prefill checkpoint extend beyond the
            # original prompt. Split at P's real token boundary before recording
            # the endpoint; the helper only walks the already-inserted tree path.
            self.cache.touch_prefix(
                self._key(prompt, len(prompt), req.extra_key, req.cache_salt)
            )
            path = self._path_info(node_id)
        prompt_nodes = [node for node in path if int(node.path_end) == len(prompt)]
        if len(prompt_nodes) != 1:
            raise RuntimeError("native prompt boundary did not resolve to one node")
        req._endpoint_prompt_node = {
            "node_id": int(prompt_nodes[0].node_id),
            "tokens": prompt,
            "extra_key": req.extra_key,
            "cache_salt": req.cache_salt,
        }

    def _path_info(self, node_id):
        return self.cache.tree_core.collect_path_info([node_id])[0]

    def _ensure_boundary(self, node_id, tokens, end, extra_key, cache_salt) -> None:
        boundary = max(0, end - self.window)
        path = self._path_info(node_id)
        if not path or path[-1].path_end != end:
            raise RuntimeError(
                "endpoint node does not end at the committed token length"
            )
        boundaries = {int(node.path_end) for node in path}
        if boundary == 0 or boundary in boundaries:
            return
        self.cache.touch_prefix(self._key(tokens, boundary, extra_key, cache_salt))
        path = self._path_info(node_id)
        if not path or path[-1].path_end != end or boundary not in {
            int(node.path_end) for node in path
        }:
            raise RuntimeError("native touch_prefix did not create SWA window boundary")

    def _lock_endpoint(self, endpoint, kind):
        tokens = endpoint["tokens"]
        extra_key, cache_salt = endpoint["extra_key"], endpoint["cache_salt"]
        end = len(tokens)
        node_id = endpoint["node_id"]
        self._ensure_boundary(node_id, tokens, end, extra_key, cache_salt)
        full_lock = self.cache.lock(
            node_id, skip_lock_components=(self.swa_component,)
        )
        if (
            full_lock is None
            or full_lock.receipt.node_id != node_id
            or self.swa_component not in full_lock.receipt.skipped_lock_components
            or ComponentType.FULL in full_lock.receipt.skipped_lock_components
        ):
            if full_lock is not None:
                self.cache.unlock(full_lock)
            raise RuntimeError(f"failed to acquire {kind} Full endpoint lock")
        try:
            swa_lock = self.cache.lock(
                node_id, skip_lock_components=(ComponentType.FULL,)
            )
            # Full device locks scan to root without a UUID; SWA receipts carry
            # the exact window boundary UUID (None means the path reached root).
            if (
                swa_lock is None
                or swa_lock.receipt.node_id != node_id
                or ComponentType.FULL not in swa_lock.receipt.skipped_lock_components
                or self.swa_component in swa_lock.receipt.skipped_lock_components
                or self.swa_component
                not in swa_lock.receipt.component_lock_uuids
            ):
                raise RuntimeError(f"failed to acquire {kind} SWA endpoint lock")
        except BaseException:
            if "swa_lock" in locals() and swa_lock is not None:
                self.cache.unlock(swa_lock)
            self.cache.unlock(full_lock)
            raise
        return {
            "kind": kind,
            "tokens": tokens,
            "extra_key": extra_key,
            "cache_salt": cache_salt,
            "node_id": node_id,
            "full_lock": full_lock,
            "swa_lock": swa_lock,
            "window": (max(0, end - self.window), end),
        }

    def _unlock_endpoint(self, endpoint) -> None:
        self.cache.unlock(endpoint["swa_lock"])
        self.cache.unlock(endpoint["full_lock"])

    def _matching_records(self, match) -> list[tuple[int, str]]:
        if (
            match is None
            or match["joint"] <= 0
            or match["joint"] != match["full"]
            or match["node_id"] is None
        ):
            return []
        hit = match["joint"]
        found = []
        for record_id, record in self.records.items():
            for kind in ("P", "D"):
                endpoint = record["endpoints"][kind]
                if (
                    len(endpoint["tokens"]) != hit
                    or endpoint["extra_key"] != match["extra_key"]
                    or record["cache_salt"] != match["cache_salt"]
                    or endpoint["node_id"] != match["node_id"]
                ):
                    continue
                found.append((record_id, kind))
        return found

    def finished(self, req, committed_tokens: int) -> None:
        """Handoff after final checkpoint and before the request row is freed."""
        match = getattr(req, "_endpoint_admitted_match", None)
        if match is None:
            return
        records_before = tuple(
            (
                record_id,
                tuple(
                    (kind, endpoint["node_id"], len(endpoint["tokens"]))
                    for kind, endpoint in record["endpoints"].items()
                ),
            )
            for record_id, record in self.records.items()
        )
        logger.info(
            "Experimental endpoint association rid=%s match=(full=%d,joint=%d,node=%s) "
            "records=%s",
            req.rid,
            match["full"],
            match["joint"],
            match["node_id"],
            records_before,
        )
        matches = self._matching_records(match)
        if len(matches) == 1:
            previous_id, selected_kind = matches[0]
            selected = (selected_kind,)
        else:
            previous_id, selected = None, ("P", "D")

        prompt = tuple(int(x) for x in req.origin_input_ids)
        completed = tuple(
            int(x) for x in req.full_untruncated_fill_ids[:committed_tokens]
        )
        if not prompt or len(completed) < len(prompt):
            raise RuntimeError(
                "finished request has invalid committed endpoint lengths"
            )
        prompt_node = getattr(req, "_endpoint_prompt_node", None)
        if prompt_node is None and committed_tokens == len(prompt):
            prompt_node = {
                "node_id": self._node_id(req.last_node),
                "tokens": prompt,
                "extra_key": req.extra_key,
                "cache_salt": req.cache_salt,
            }
        if prompt_node is None or self._node_id(req.last_node) is None:
            logger.error(
                "Experimental endpoint finished missing node context rid=%s "
                "committed_tokens=%d prompt_tokens=%d prompt_checkpoint=%s "
                "last_node=%s admitted_match=%s finished=%s finish_reason_type=%s "
                "prefix_len=%s extend_end=%s skip_insert=%s owned_kv_len=%s",
                req.rid,
                committed_tokens,
                len(prompt),
                prompt_node is not None,
                self._node_id(req.last_node),
                match,
                bool(req.finished()),
                type(getattr(req, "finished_reason", None)).__name__,
                getattr(req, "prefix_len", None),
                getattr(req, "extend_end", None),
                getattr(req, "skip_radix_cache_insert", None),
                getattr(req, "owned_kv_len", lambda: None)(),
            )
            raise RuntimeError(
                "finished request lost its prompt or committed endpoint node"
            )
        endpoints = {
            "P": prompt_node,
            "D": {
                "node_id": self._node_id(req.last_node),
                "tokens": completed,
                "extra_key": req.extra_key,
                "cache_salt": req.cache_salt,
            },
        }
        acquired = []
        try:
            for kind in selected:
                acquired.append(
                    self._lock_endpoint(endpoints[kind], kind)
                )
        except BaseException:
            for endpoint in reversed(acquired):
                self._unlock_endpoint(endpoint)
            raise

        old = self.records.get(previous_id) if previous_id is not None else None
        record_id = previous_id if old is not None else self._next_id
        if old is None:
            self._next_id += 1
        self.records[record_id] = {
            "endpoints": endpoints,
            "extra_key": req.extra_key,
            "cache_salt": req.cache_salt,
            "protected": acquired,
        }
        if old is not None:
            for endpoint in old["protected"]:
                self._unlock_endpoint(endpoint)
        req._endpoint_prompt_node = None
        req._endpoint_admitted_match = None
        lock_summaries = tuple(
            (
                endpoint["kind"],
                endpoint["node_id"],
                endpoint["window"],
                tuple(endpoint["full_lock"].receipt.skipped_lock_components),
                tuple(endpoint["swa_lock"].receipt.component_lock_uuids.items()),
            )
            for endpoint in acquired
        )
        logger.info(
            "Experimental endpoint protection handoff rid=%s selected=%s "
            "matched=%s records=%d full_protected=%d swa_protected=%d locks=%s",
            req.rid,
            selected,
            matches,
            len(self.records),
            self.cache.tree_core.component_protected_size(ComponentType.FULL),
            self.cache.tree_core.component_protected_size(self.swa_component),
            lock_summaries,
        )

    @staticmethod
    def clear_request(req) -> None:
        req._endpoint_match_candidate = None
        req._endpoint_admitted_match = None
        req._endpoint_prompt_node = None

    def reset(self) -> None:
        released = sum(len(record["protected"]) for record in self.records.values())
        for record in self.records.values():
            for endpoint in record["protected"]:
                self._unlock_endpoint(endpoint)
        self.records.clear()
        logger.info(
            "Experimental endpoint protection reset released_locks=%d "
            "remaining_records=%d full_protected=%d swa_protected=%d",
            released,
            len(self.records),
            self.cache.tree_core.component_protected_size(ComponentType.FULL),
            self.cache.tree_core.component_protected_size(self.swa_component),
        )
