"""SWA-host duplicate reclaim (T019.2 item 2).

Field symptom (T017 L3 probe, SWA pool 40,960): the D->H SWA backup was dropped
with ``reason=host_capacity_after_reclaim`` while ``host_evicted == 0`` and
thousands of device-evictable SWA tokens were resident.  ``_attach_swa_host_value``
only inserts a node into the host LRU when its device value is already gone, so a
backed-up node that still owns its device window is invisible to
``drive_host_eviction``'s walk; the host SWA pool then fills with copies of live
device windows (163 840 B each) and `evict_host` reclaims nothing.

``SWAComponent._reclaim_host_duplicates`` mirrors ``_reclaim_full_host_duplicates``:
it frees *only* the redundant host layer, never the device window, never a
host-only value (that is the restorable copy), and never a value an in-flight DMA
or host lock still owns.  Under ``write_through`` the host copy set has to stay
prefix-closed, so the release runs bottom-up over several passes.
"""

import unittest
from unittest import mock

import torch

from sglang.srt.mem_cache.unified_cache.components import ComponentType
from sglang.srt.mem_cache.unified_cache.components.swa_component import SWAComponent
from sglang.srt.mem_cache.unified_cache.unified_tree_core import UnifiedTreeNode

SWA = ComponentType.SWA


def _chain(length: int):
    """root -> n0 -> ... with SWA device + SWA host on every node."""
    root = UnifiedTreeNode((SWA,))
    nodes = []
    parent = root
    for i in range(length):
        node = UnifiedTreeNode((SWA,))
        node.parent = parent
        node.key = list(range(i + 1))
        cd = node.component_data[SWA]
        cd.value = torch.tensor([100 + i], dtype=torch.int64)
        cd.host_value = torch.tensor([200 + i], dtype=torch.int64)
        parent.children[i] = node
        nodes.append(node)
        parent = node
    return root, nodes


class _HostLru:
    """Minimal stand-in for the host LRU list."""

    def __init__(self, held=()):
        self.held = list(held)
        self.removed = []

    def in_list(self, node):
        return any(n is node for n in self.held)

    def remove_node(self, node):
        self.removed.append(node)
        self.held = [n for n in self.held if n is not node]


def _component(root, nodes, *, is_write_back: bool, host_lru=None):
    core = mock.Mock()
    core.is_write_back = is_write_back
    core.root_node = root
    core.swa_host_duplicates = {n.id: n for n in nodes}
    core.host_lru_lists = {SWA: host_lru if host_lru is not None else _HostLru()}
    core.components_by_type = {SWA: mock.Mock(component_type=SWA)}
    core.node_exists = lambda node_id: node_id != 999
    core._update_evictable_leaf_sets = mock.Mock()
    comp = mock.Mock()
    comp.component_type = SWA
    comp.tree_core = core
    comp._can_reclaim_host_duplicate = lambda node, require: (
        SWAComponent._can_reclaim_host_duplicate(comp, node, require)
    )
    return comp, core


def _hosts(nodes):
    """Host values captured before the run (they are dropped in place)."""
    return [n.component_data[SWA].host_value for n in nodes]


def _run(comp, num_tokens):
    tracker = {SWA: 0}
    host_frees = {SWA: []}
    SWAComponent._reclaim_host_duplicates(comp, num_tokens, tracker, host_frees)
    return tracker[SWA], host_frees[SWA]


class TestSwaHostDuplicateReclaim(unittest.TestCase):
    def test_write_back_releases_duplicate_and_keeps_device(self):
        root, nodes = _chain(3)
        comp, core = _component(root, nodes, is_write_back=True)
        expected = _hosts(nodes)
        freed, frees = _run(comp, 10)
        self.assertEqual(len(frees), 3)
        for node, freed_value in zip(nodes, expected):
            cd = node.component_data[SWA]
            self.assertIsNone(cd.host_value)
            self.assertEqual(len(freed_value), 1)
            self.assertIsNotNone(cd.value, "device window must survive")
        self.assertEqual(freed, 3)
        self.assertEqual(core.swa_host_duplicates, {})

    def test_stops_at_requested_tokens(self):
        root, nodes = _chain(4)
        comp, core = _component(root, nodes, is_write_back=True)
        freed, frees = _run(comp, 2)
        self.assertEqual(freed, 2)
        self.assertEqual(len(frees), 2)
        self.assertIsNotNone(nodes[2].component_data[SWA].host_value)
        self.assertIsNotNone(nodes[3].component_data[SWA].host_value)
        self.assertEqual(len(core.swa_host_duplicates), 2)

    def test_host_only_value_is_never_released(self):
        """A node without a device window carries the restorable copy."""
        root, nodes = _chain(2)
        nodes[1].component_data[SWA].value = None
        comp, core = _component(root, nodes, is_write_back=True)
        expected = _hosts(nodes)
        freed, frees = _run(comp, 10)
        self.assertEqual(freed, 1)
        self.assertIsNotNone(nodes[1].component_data[SWA].host_value)
        self.assertEqual(frees, [expected[0]])

    def test_host_lock_blocks_release(self):
        root, nodes = _chain(2)
        nodes[0].component_data[SWA].host_lock_ref = 1
        comp, core = _component(root, nodes, is_write_back=True)
        expected = _hosts(nodes)
        freed, frees = _run(comp, 10)
        self.assertEqual(freed, 1)
        self.assertEqual(frees, [expected[1]])

    def test_inflight_dma_blocks_release(self):
        root, nodes = _chain(3)
        nodes[1].load_back_pending_id = 7
        comp, core = _component(root, nodes, is_write_back=True)
        expected = _hosts(nodes)
        freed, frees = _run(comp, 10)
        self.assertEqual(frees, [expected[0], expected[2]])

    def test_write_through_releases_bottom_up(self):
        root, nodes = _chain(4)
        comp, core = _component(root, nodes, is_write_back=False)
        expected = _hosts(nodes)
        freed, frees = _run(comp, 10)
        self.assertEqual(freed, 4)
        self.assertEqual(frees, list(reversed(expected)))
        for node in nodes:
            self.assertIsNone(node.component_data[SWA].host_value)

    def test_write_through_keeps_prefix_closed_when_short(self):
        root, nodes = _chain(4)
        comp, core = _component(root, nodes, is_write_back=False)
        expected = _hosts(nodes)
        freed, frees = _run(comp, 1)
        self.assertEqual(freed, 1)
        self.assertEqual(frees, [expected[3]])
        for node in nodes[:-1]:
            self.assertIsNotNone(node.component_data[SWA].host_value)

    def test_lru_membership_is_dropped_when_released(self):
        root, nodes = _chain(2)
        lru = _HostLru(held=[nodes[0]])
        comp, core = _component(root, nodes, is_write_back=True, host_lru=lru)
        _run(comp, 10)
        self.assertEqual(lru.removed, [nodes[0]])
        self.assertEqual(lru.held, [])

    def test_stale_entry_is_swept_without_free(self):
        root, nodes = _chain(2)
        comp, core = _component(root, nodes, is_write_back=True)
        ghost = mock.Mock()
        ghost.id = 999
        ghost.component_data = {SWA: mock.Mock(value=None, host_value=None)}
        core.swa_host_duplicates[999] = ghost
        freed, frees = _run(comp, 10)
        self.assertEqual(freed, 2)
        self.assertNotIn(999, core.swa_host_duplicates)


if __name__ == "__main__":
    unittest.main()
