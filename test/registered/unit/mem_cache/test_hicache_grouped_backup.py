"""Full+SWA storage backup publishes only a committed transaction.

A group-capable backend (Extent) stages every pool write of one backup and
installs them at ``commit_group``; the controller must therefore publish
nothing until that commit succeeds. These cases drive the real
``HybridCacheController._page_backup_with_stable_layout`` members against real
host pools and a real Extent backend, with no storage threads or GPU work.

The failure modes pinned here:

- a KV batch, a sidecar batch or the group commit failing leaves no visible
  page and publishes zero completed tokens, even though earlier members of the
  same backup were already accepted by the backend;
- a stop event in the middle of the KV span aborts the staged group;
- a backend that does not support transactions keeps its publish-as-you-go
  behavior, and Extent reporting "no group" fails closed instead of silently
  degrading to non-transactional writes.
"""

from sglang.test.ci.ci_register import register_cpu_ci

register_cpu_ci(est_time=15, suite="base-a-test-cpu")

import shutil
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import torch

from sglang.srt.mem_cache.hicache_storage import (
    STORAGE_BATCH_SIZE,
    HiCacheStorageConfig,
    HiCacheStorageExtraInfo,
    PoolName,
    PoolTransfer,
)
from sglang.srt.mem_cache.hybrid_cache.hybrid_cache_controller import (
    HybridCacheController,
    StorageOperation,
)
from sglang.srt.mem_cache.memory_pool import MHATokenToKVPool
from sglang.srt.mem_cache.pool_host.mha import MHATokenToKVPoolHost
from sglang.srt.mem_cache.storage.extent.extent_file_backend import (
    ExtentFileBackend,
)
from sglang.test.test_utils import CustomTestCase

PAGE_SIZE = 1
HEAD_NUM = 2
HEAD_DIM = 4
LAYER_NUM = 1


def _config(storage_dir: str) -> HiCacheStorageConfig:
    return HiCacheStorageConfig(
        tp_rank=0,
        tp_size=1,
        pp_rank=0,
        pp_size=1,
        attn_cp_rank=0,
        attn_cp_size=1,
        is_mla_model=False,
        enable_storage_metrics=False,
        is_page_first_layout=True,
        model_name="grouped-backup",
        logical_page_size=PAGE_SIZE,
        extra_config={
            "storage_dir": storage_dir,
            "extent_size": "16Ki",
            "file_size": "64Ki",
        },
    )


def _make_host_pool(size_tokens: int, layout: str = "page_first"):
    device_pool = MHATokenToKVPool(
        size=size_tokens,
        page_size=PAGE_SIZE,
        dtype=torch.float16,
        head_num=HEAD_NUM,
        head_dim=HEAD_DIM,
        layer_num=LAYER_NUM,
        device="cpu",
        enable_memory_saver=False,
    )
    info = device_pool.get_device_pool_infos()[0].buffer_info
    return MHATokenToKVPoolHost(
        buffer_info=info,
        host_to_device_ratio=2.0,
        host_size=0,
        page_size=PAGE_SIZE,
        layout=layout,
        pin_memory=False,
        device="cpu",
        allocator_type="default",
        device_capacity_tokens=device_pool.size,
        start_layer=device_pool.start_layer,
        end_layer=device_pool.end_layer,
    )


class _Harness(HybridCacheController):
    """The storage-backup members of the hybrid controller, without a runtime.

    ``__init__`` is skipped on purpose: these cases only exercise the backup
    transaction, so threads, process groups and the L2 engine stay out.
    """

    def __init__(self, backend, backend_type="extent", writer=True):
        # No super().__init__: these cases only exercise the backup
        # transaction, so threads, process groups and the L2 engine stay out.
        self.storage_backend = backend
        self.storage_backend_type = backend_type
        self.storage_stop_event = threading.Event()
        self.page_size = PAGE_SIZE
        self.storage_config = SimpleNamespace(is_storage_writer=writer)
        self.page_set_func = self._page_set_zero_copy


class _NoTransactionBackend:
    """A backend without group support: ``open_group`` returns ``None``."""

    def __init__(self, fail_after=None):
        self.writes = []
        self.commits = 0
        self.aborts = 0
        self._fail_after = fail_after

    def open_group(self):
        return None

    def batch_set_v1(self, keys, host_indices, extra_info=None):
        if self._fail_after is not None and len(self.writes) >= self._fail_after:
            return [False] * len(keys)
        self.writes.append(("kv", list(keys)))
        return [True] * len(keys)

    def batch_set_v2(self, transfers, extra_info=None):
        result = {}
        for transfer in transfers:
            keys = transfer.keys or []
            self.writes.append((transfer.name, list(keys)))
            result[transfer.name] = [True] * len(keys)
        return result

    def commit_group(self, group_id):
        self.commits += 1
        return True

    def abort_group(self, group_id):
        self.aborts += 1
        return True


class _ExtentCase(CustomTestCase):
    NUM_PAGES = 4

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="hicache-grouped-backup-")
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.backend = ExtentFileBackend(_config(self.tmpdir))
        self.addCleanup(self.backend.close)
        self.kv_pool = _make_host_pool(self.NUM_PAGES * 4)
        self.swa_pool = _make_host_pool(self.NUM_PAGES * 4)
        self.backend.register_mem_pool_host(self.kv_pool)
        self.backend.register_mem_host_pool_v2(self.swa_pool, PoolName.SWA)
        self.kv_keys = [f"kv-{i}" for i in range(self.NUM_PAGES)]
        self.swa_keys = [f"swa-{i}" for i in range(self.NUM_PAGES)]
        self.kv_indices = torch.arange(self.NUM_PAGES, dtype=torch.int64)
        self.swa_indices = torch.arange(self.NUM_PAGES, dtype=torch.int64)
        for page in range(self.NUM_PAGES):
            self.kv_pool.kv_buffer[0, page] = float(page + 1)
            self.kv_pool.kv_buffer[1, page] = float(page + 100)
            self.swa_pool.kv_buffer[0, page] = float(page + 200)
            self.swa_pool.kv_buffer[1, page] = float(page + 300)

    def _operation(self, *, swa: bool = True):
        transfers = None
        if swa:
            transfers = [
                PoolTransfer(
                    name=PoolName.SWA,
                    host_indices=self.swa_indices,
                    keys=list(self.swa_keys),
                )
            ]
        return StorageOperation(
            self.kv_indices,
            list(range(self.NUM_PAGES)),
            hash_value=list(self.kv_keys),
            pool_transfers=transfers,
        )

    def _exists_pages(self, keys):
        return self.backend.batch_exists_v2(keys, pool_transfers=[]).kv_hit_pages

    def _swa_present(self, key):
        return (
            self.backend._allocator.lookup(
                self.backend._component_key(PoolName.SWA, key)
            )
            is not None
        )

    def test_commit_publishes_full_and_swa_together(self):
        """Before commit nothing is visible; after it both pools are."""
        harness = _Harness(self.backend)
        operation = self._operation()
        staged_view = []
        real_commit = self.backend.commit_group

        def commit_and_probe(group_id):
            staged_view.append(self._exists_pages(self.kv_keys))
            staged_view.append([self._swa_present(k) for k in self.swa_keys])
            staged_view.append(operation.completed_tokens)
            return real_commit(group_id)

        with mock.patch.object(
            self.backend, "commit_group", side_effect=commit_and_probe
        ) as commit:
            harness._page_backup_with_stable_layout(operation)

        self.assertEqual(commit.call_count, 1)
        # Uncommitted members were invisible and nothing was published yet.
        self.assertEqual(staged_view[0], 0)
        self.assertEqual(staged_view[1], [False] * self.NUM_PAGES)
        self.assertEqual(staged_view[2], 0)
        # The commit published the joint frontier.
        self.assertEqual(operation.completed_tokens, self.NUM_PAGES * PAGE_SIZE)
        self.assertEqual(self._exists_pages(self.kv_keys), self.NUM_PAGES)
        self.assertTrue(all(self._swa_present(k) for k in self.swa_keys))
        self.assertEqual(
            operation.pool_storage_result.extra_pool_hit_pages[PoolName.SWA],
            self.NUM_PAGES,
        )
        self.assertEqual(self.backend._staged_groups, {})

    def test_group_id_reaches_both_v1_and_v2_writes(self):
        """The v1 KV batch and the v2 sidecar batch join the same group."""
        harness = _Harness(self.backend)
        operation = self._operation()
        seen = {"kv": [], "swa": []}
        real_set_v1 = self.backend.batch_set_v1
        real_set_v2 = self.backend.batch_set_v2

        def set_v1(keys, host_indices, extra_info=None):
            seen["kv"].append(dict(extra_info.extra_info or {}))
            return real_set_v1(keys, host_indices, extra_info)

        def set_v2(transfers, extra_info=None, group_id=None):
            seen["swa"].append(dict(extra_info.extra_info or {}))
            return real_set_v2(transfers, extra_info=extra_info, group_id=group_id)

        with (
            mock.patch.object(self.backend, "batch_set_v1", side_effect=set_v1),
            mock.patch.object(self.backend, "batch_set_v2", side_effect=set_v2),
        ):
            harness._page_backup_with_stable_layout(operation)

        self.assertTrue(seen["kv"] and seen["swa"])
        group_ids = {entry["group_id"] for entry in seen["kv"] + seen["swa"]}
        self.assertEqual(len(group_ids), 1)
        self.assertIsNotNone(next(iter(group_ids)))
        # The tracing fields the RPCs rely on survive the merge.
        for entry in seen["kv"] + seen["swa"]:
            self.assertIn("group_id", entry)

    def test_kv_failure_aborts_and_publishes_nothing(self):
        """An accepted sidecar plus an accepted first KV batch is not a frontier."""
        harness = _Harness(self.backend)
        total = STORAGE_BATCH_SIZE + 2
        keys = [f"kv-{i}" for i in range(total)]
        operation = StorageOperation(
            torch.arange(total, dtype=torch.int64),
            list(range(total)),
            hash_value=keys,
        )
        calls = []

        def set_v1(batch_hashes, host_indices, extra_info=None):
            calls.append(len(batch_hashes))
            return len(calls) == 1

        with mock.patch.object(harness, "page_set_func", side_effect=set_v1):
            harness._page_backup_with_stable_layout(operation)

        self.assertEqual(len(calls), 2)
        self.assertEqual(operation.completed_tokens, 0)
        self.assertEqual(self._exists_pages(keys), 0)
        self.assertEqual(self.backend._staged_groups, {})

    def test_sidecar_failure_publishes_nothing(self):
        harness = _Harness(self.backend)
        operation = self._operation()

        def fail_sidecar(transfers, extra_info=None):
            return {
                transfer.name: [False] * len(transfer.keys or [])
                for transfer in transfers
            }

        with mock.patch.object(self.backend, "batch_set_v2", side_effect=fail_sidecar):
            harness._page_backup_with_stable_layout(operation)

        self.assertEqual(operation.completed_tokens, 0)
        self.assertEqual(self._exists_pages(self.kv_keys), 0)
        self.assertFalse(any(self._swa_present(k) for k in self.swa_keys))
        self.assertEqual(self.backend._staged_groups, {})

    def test_commit_failure_aborts_and_publishes_nothing(self):
        harness = _Harness(self.backend)
        operation = self._operation()
        with mock.patch(
            "os.fdatasync", side_effect=OSError("injected group commit failure")
        ):
            harness._page_backup_with_stable_layout(operation)

        self.assertEqual(operation.completed_tokens, 0)
        self.assertEqual(self._exists_pages(self.kv_keys), 0)
        self.assertFalse(any(self._swa_present(k) for k in self.swa_keys))
        self.assertEqual(self.backend._staged_groups, {})

    def test_stop_mid_span_aborts_and_publishes_nothing(self):
        """A stop between KV batches must not publish the batches already staged."""
        harness = _Harness(self.backend)
        total = STORAGE_BATCH_SIZE + 2
        keys = [f"kv-{i}" for i in range(total)]
        operation = StorageOperation(
            torch.arange(total, dtype=torch.int64),
            list(range(total)),
            hash_value=keys,
        )
        real_set = harness.page_set_func

        def set_then_stop(batch_hashes, host_indices, extra_info=None):
            ok = real_set(batch_hashes, host_indices, extra_info)
            harness.storage_stop_event.set()
            return ok

        with mock.patch.object(harness, "page_set_func", side_effect=set_then_stop):
            harness._page_backup_with_stable_layout(operation)

        self.assertEqual(operation.completed_tokens, 0)
        self.assertEqual(self._exists_pages(keys), 0)
        self.assertEqual(self.backend._staged_groups, {})

    def test_committed_group_survives_reopen(self):
        """A committed joint transaction is recoverable from the WAL/manifest."""
        harness = _Harness(self.backend)
        operation = self._operation()
        harness._page_backup_with_stable_layout(operation)
        self.backend.close()

        reopened = ExtentFileBackend(_config(self.tmpdir))
        self.addCleanup(reopened.close)
        reopened.register_mem_pool_host(_make_host_pool(self.NUM_PAGES * 4))
        reopened.register_mem_host_pool_v2(
            _make_host_pool(self.NUM_PAGES * 4), PoolName.SWA
        )
        self.assertEqual(
            reopened.batch_exists_v2(self.kv_keys, pool_transfers=[]).kv_hit_pages,
            self.NUM_PAGES,
        )
        for key in self.swa_keys:
            self.assertIsNotNone(
                reopened._allocator.lookup(reopened._component_key(PoolName.SWA, key))
            )


class _DegradedBackendCase(CustomTestCase):
    def test_backend_without_the_group_attribute_is_non_transactional(self):
        """A legacy/custom backend that predates the optional API keeps its
        publish-as-you-go behavior instead of failing with AttributeError."""
        harness = _Harness(SimpleNamespace(), backend_type="file")
        self.assertIsNone(harness._open_backup_group())

        harness.storage_backend_type = "extent"
        with self.assertRaisesRegex(RuntimeError, "transaction group"):
            harness._open_backup_group()

    def test_backend_without_groups_keeps_publish_as_you_go(self):
        """Non-transactional backends still publish each accepted batch."""
        backend = _NoTransactionBackend(fail_after=1)
        harness = _Harness(backend, backend_type="file")
        total = 2 * STORAGE_BATCH_SIZE
        operation = StorageOperation(
            torch.arange(total, dtype=torch.int64),
            list(range(total)),
            hash_value=[f"kv-{i}" for i in range(total)],
        )
        harness._page_backup_with_stable_layout(operation)

        self.assertEqual(backend.commits, 0)
        self.assertEqual(backend.aborts, 0)
        self.assertEqual(operation.completed_tokens, STORAGE_BATCH_SIZE)

    def test_extent_without_a_group_fails_closed(self):
        """Extent must never silently fall back to non-transactional writes."""
        backend = _NoTransactionBackend()
        harness = _Harness(backend, backend_type="extent")
        operation = StorageOperation(
            torch.arange(2, dtype=torch.int64),
            [0, 1],
            hash_value=["kv-0", "kv-1"],
        )
        with self.assertRaisesRegex(RuntimeError, "transaction group"):
            harness._page_backup_with_stable_layout(operation)

        self.assertEqual(backend.writes, [])
        self.assertEqual(operation.completed_tokens, 0)


if __name__ == "__main__":
    unittest.main()
