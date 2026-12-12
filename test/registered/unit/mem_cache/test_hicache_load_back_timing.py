"""Tests for HiCache load-back timing and trace identity."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import torch

from sglang.test.ci.ci_register import (
    register_amd_ci,
    register_cuda_ci,
)
from sglang.test.test_utils import CustomTestCase

register_cuda_ci(est_time=12, stage="base-b", runner_config="1-gpu-small")
register_amd_ci(est_time=9, suite="base-b-test-1-gpu-small-amd")


class TestLoadBackTraceIdentity(CustomTestCase):
    def setUp(self):
        from sglang.srt.managers import cache_controller as cc

        self.cc = cc

    def test_trace_load_ack_preserves_operation_identity(self):
        start = MagicMock()
        finish = MagicMock()
        trace_env = self.cc.envs.SGLANG_DEBUG_HICACHE_TRANSFER_TRACE
        op = self.cc.CacheOperation(
            host_indices=torch.tensor([0, 1]),
            device_indices=torch.tensor([2, 3]),
            node_id=17,
        )
        op.trace_rids = ("rid-l3-trace",)
        op.handle = SimpleNamespace(attempt_id=4)
        controller = SimpleNamespace(
            mem_pool_host=SimpleNamespace(size_per_token=8),
            layer_done_counter=SimpleNamespace(
                update_producer=MagicMock(return_value=1),
                events=[
                    None,
                    SimpleNamespace(start_event=start, complete=MagicMock()),
                    None,
                ],
            ),
            load_queue=[op],
            ack_load_queue=[],
            kv_storage=None,
            load_fence_stream=None,
            transfer_layer_id_max=1,
            l2_transfer_engine=SimpleNamespace(
                host_to_device_stream=None,
                submit_host_to_device=MagicMock(
                    return_value=SimpleNamespace(
                        start_event=start,
                        finish_event=finish,
                        timing_enabled=False,
                    )
                ),
            ),
            _move_op_indices=MagicMock(
                return_value=(op.host_indices, op.device_indices, None)
            ),
            _l2_load_transfers=MagicMock(return_value=[]),
            _num_tokens_by_pool=MagicMock(return_value={"kv": 2}),
            _transfer_num_bytes=MagicMock(return_value=16),
        )

        with trace_env.override(True), patch.object(self.cc, "logger"):
            producer_id = self.cc.HiCacheController.start_loading(controller)

        ack = controller.ack_load_queue.pop()
        self.assertEqual(producer_id, 1)
        self.assertEqual(ack.trace_operations, (op,))
        self.assertEqual(ack.trace_operations[0].trace_rids, ("rid-l3-trace",))
        self.assertEqual(ack.trace_operations[0].trace_producer_id, 1)
        self.assertIs(ack.trace_operations[0], op)


@unittest.skipUnless(torch.cuda.is_available(), "CUDA required")
class TestLoadBackDurationMetric(CustomTestCase):
    def setUp(self):
        from sglang.srt.managers import cache_controller as cc
        from sglang.srt.mem_cache import l2_transfer as transfer

        transfer._timing_events_supported.cache_clear()
        self.cc = cc
        self.transfer = transfer

    def _completed_pair(self, payload_floats=1024 * 1024):
        start, finish, timing_enabled = self.transfer.make_timing_event_pair()
        self.assertTrue(timing_enabled)
        stream = torch.cuda.Stream()
        start.record()
        with torch.cuda.stream(stream):
            start.wait(stream)
            torch.empty(payload_floats, device="cuda").fill_(0)
            finish.record()
        torch.cuda.synchronize()
        return start, finish

    def test_timing_fallback_uses_dedicated_events(self):
        events = []

        def create_event(*, enable_timing=False):
            if enable_timing:
                raise TypeError
            event = MagicMock()
            events.append(event)
            return event

        with patch.object(
            self.transfer.device_module, "Event", side_effect=create_event
        ):
            self.transfer._timing_events_supported.cache_clear()
            start, finish, timing_enabled = self.transfer.make_timing_event_pair()

        self.assertFalse(timing_enabled)
        self.assertIs(start, events[0])
        self.assertIs(finish, events[1])
        self.assertIsNot(start, finish)

    def _make_unified_stub(self, ack):
        from sglang.srt.mem_cache.unified_radix_cache import UnifiedRadixCache

        stub = object.__new__(UnifiedRadixCache)
        stub.components = {}
        stub.cache_controller = SimpleNamespace(ack_load_queue=[ack])
        stub.ongoing_load_back = {
            node_id: (object(), None, None) for node_id in ack.node_ids
        }
        stub.buffer_pipeline = None
        stub.tree_core = SimpleNamespace(
            write_back_duplicate_reclaim_digest=0, finish_load_back=MagicMock()
        )
        stub.dec_lock_ref = MagicMock()
        stub.dec_host_lock_ref = MagicMock()
        stub.metrics_collector = MagicMock()
        stub.pp_rank = 0
        stub._all_reduce = MagicMock()
        return stub

    def test_loading_check_observes_duration_and_tokens(self):
        start, finish = self._completed_pair()
        ack = self.cc.HiCacheAck(
            start,
            finish,
            node_ids=[1, 2],
            num_tokens=1024,
            timing_enabled=True,
            num_tokens_by_pool={"kv": 1024},
        )
        stub = self._make_unified_stub(ack)

        stub.loading_check()

        stub.metrics_collector.increment_load_back_num_tokens.assert_called_once_with(
            num_tokens=1024, pool="kv"
        )
        stub.metrics_collector.observe_load_back_duration.assert_called_once()
        (observed,), _ = stub.metrics_collector.observe_load_back_duration.call_args
        self.assertGreater(observed, 0.0)
        self.assertEqual(stub.cache_controller.ack_load_queue, [])
        self.assertEqual(stub.ongoing_load_back, {})

    def test_loading_check_fallback_when_timing_unsupported(self):
        """On backends without enable_timing, count tokens but skip duration."""
        start = torch.cuda.Event()
        finish = torch.cuda.Event()
        start.record()
        finish.record()
        torch.cuda.synchronize()

        ack = self.cc.HiCacheAck(
            start_event=start,
            finish_event=finish,
            node_ids=[7],
            num_tokens=512,
            timing_enabled=False,
            num_tokens_by_pool={"kv": 512},
        )
        stub = self._make_unified_stub(ack)

        stub.loading_check()

        stub.metrics_collector.increment_load_back_num_tokens.assert_called_once_with(
            num_tokens=512, pool="kv"
        )
        stub.metrics_collector.observe_load_back_duration.assert_not_called()
        self.assertEqual(stub.cache_controller.ack_load_queue, [])


if __name__ == "__main__":
    unittest.main()
