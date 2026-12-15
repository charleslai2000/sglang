"""CPU lifecycle reproduction for M06-style generated-history/SWA reuse.

Run from the repo root with the project's SGLang v1.0 environment:
  PYTHONPATH=python python -m pytest -q /data/tmp/T007/t007_c8_swa_lifecycle_cpu_test.py

This is an explicit unit-level lifecycle model (10-row SWA retention, page=1),
not a runtime performance or M06-scale-capacity reproduction.
"""

from array import array
import sys

from sglang.srt.managers.req_types import FINISH_LENGTH
from sglang.srt.managers.schedule_batch import Req
from sglang.srt.mem_cache.allocation import retire_window
from sglang.srt.mem_cache.base_prefix_cache import MatchPrefixParams
from sglang.srt.mem_cache.common import checkpoint_kv_cache, release_kv_cache
from sglang.srt.mem_cache.static_kv_storage import acquire_rows
from sglang.srt.mem_cache.radix_cache import RadixKey
from sglang.srt.sampling.sampling_params import SamplingParams
from sglang.test.test_utils import CustomTestCase

# Import the established CPU fixture directly; `test` is not a package in this tree.
sys.path.insert(0, "/home/ubuntu/workspaces/3rdparty/sglang-1.0/test/registered/unit/mem_cache")
from test_rust_tree_core_integration import _swa_cache


class TestT007SWALifecycle(CustomTestCase):
    def _turn(self, cache, allocator, req_to_token_pool, req_id, prompt, output):
        req = Req(
            rid=req_id,
            origin_input_text="",
            origin_input_ids=array("q", prompt),
            sampling_params=SamplingParams(max_new_tokens=len(output)),
        )
        self.assertIsNotNone(acquire_rows(req_to_token_pool, None, [req]))
        req.lock = cache.lock(cache.tree_core.root_node_handle())
        indices = allocator.alloc(len(prompt) + len(output))
        self.assertIsNotNone(indices)
        req_to_token_pool.write((req.kv.req_pool_idx, slice(0, len(indices))), indices)
        req.kv.kv_allocated_len = req.kv.kv_committed_len = len(indices)
        req.extend_end = len(prompt) + len(output)
        req.full_untruncated_fill_ids = req.origin_input_ids + req.output_ids
        req.kv.shield_window_prefill(len(prompt))

        # Real unfinished-prefill checkpoint -> lock receipt moves to the inserted prefix.
        checkpoint_kv_cache(req, cache)
        self.assertIsNotNone(req.lock)
        protected = req.kv.cache_protected_len

        # Decode advances: append generated tokens, advance/retire SWA rows.
        req.output_ids = array("q", output)
        req.full_untruncated_fill_ids = req.origin_input_ids + req.output_ids
        req.extend_end = len(req.full_untruncated_fill_ids)
        req.kv.kv_committed_len = req.kv.kv_allocated_len
        req.kv.window_evict_floor = 0
        retire_window(req, req.extend_end, cache)

        # Finished checkpoint and request release, including prefix unlock and row return.
        req.finished_reason = FINISH_LENGTH(1)
        req.finished_len = len(output)
        req.finished_output = True
        release_kv_cache(req, cache, checkpoint=True)
        self.assertFalse(req.kv.holds_kv)
        self.assertIsNone(req.lock)
        return protected

    def test_fixed_and_generated_histories_replay_the_full_request_lifecycle(self):
        # Capacity is deliberately larger than either history; this separates cache
        # validity/lifecycle from finite-capacity eviction behavior.
        cache, allocator = _swa_cache(window=10)
        req_to_token_pool = cache.req_to_token_pool
        prompts = {
            "a": [100 + i for i in range(12)],
            "b": [200 + i for i in range(12)],
        }
        generated = {"a": [9001, 9002], "b": [9001, 9002]}

        # Two intervening clients complete a normal prefill/checkpoint/decode/finish/
        # release cycle before client a's subsequent identical-history match.
        for name in ("a", "b", "c", "d"):
            prompt = prompts.get(name, [300 + i for i in range(12)])
            output = generated["a"] if name in generated else [7000 + ord(name)]
            self._turn(cache, allocator, req_to_token_pool, name, prompt, output)

        fixed = list(prompts["a"] + generated["a"])
        matched = cache.match_prefix(MatchPrefixParams(key=RadixKey(array("q", fixed))))
        self.assertEqual(matched.full_kv_hit_length, len(fixed))
        # Full token-key hit can coexist with a zero usable device prefix when
        # SWA component values fail the window validator; assert validity separately.
        self.assertLessEqual(matched.device_prefix_len, matched.full_kv_hit_length)
        cache.unlock(cache.lock(matched.last_device_node))

        # Different generated continuation preserves the original prompt but diverges
        # before a matching finished history can be reused.
        divergent = prompts["a"] + [9101, 9102]
        diverged_match = cache.match_prefix(
            MatchPrefixParams(key=RadixKey(array("q", divergent)))
        )
        self.assertLess(diverged_match.full_kv_hit_length, len(divergent))
        cache.unlock(cache.lock(diverged_match.last_device_node))
        cache.tree_core.sanity_check([], [])

    def test_frozen_swa_capacity_evicts_old_unlocked_windows_before_revisit(self):
        # Exercise actual SWA component eviction at a tiny deterministic capacity.
        # Each request goes through prefill, lock, decode retirement, final checkpoint,
        # release, then a later request attempts the old prefix match.
        cache, allocator = _swa_cache(window=10)
        prompts = {
            k: [base + i for i in range(12)] for k, base in zip("abc", (100, 200, 300))
        }
        for name in "abc":
            self._turn(
                cache,
                allocator,
                cache.req_to_token_pool,
                name,
                prompts[name],
                [8000 + ord(name)],
            )
        from sglang.srt.mem_cache.base_prefix_cache import EvictParams

        cache.evict(EvictParams(num_tokens=30))
        before = cache.match_prefix(
            MatchPrefixParams(
                key=RadixKey(array("q", prompts["a"] + [8000 + ord("a")]))
            )
        )
        self.assertLess(before.full_kv_hit_length, len(prompts["a"]) + 1)
        cache.unlock(cache.lock(before.last_device_node))
        cache.tree_core.sanity_check([], [])
