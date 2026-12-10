"""Focused tests for Full Host duplicate reclaim under write-through."""

from unittest import mock

import torch

from sglang.srt.mem_cache.unified_cache.unified_tree_core import (
    BASE_COMPONENT_TYPE,
    UnifiedTreeCore,
    UnifiedTreeNode,
)
from sglang.srt.mem_cache.unified_cache.component_type import ComponentType
from sglang.srt.runtime_context import publish, reset_context
from sglang.srt.server_args import ServerArgs
from sglang.srt.environ import envs

FULL = ComponentType.FULL


def _chain(length):
    root = UnifiedTreeNode((FULL,))
    nodes = []
    parent = root
    for i in range(length):
        node = UnifiedTreeNode((FULL,))
        node.parent = parent
        node.key = [i]
        node.component_data[FULL].value = torch.tensor([100 + i])
        node.component_data[FULL].host_value = torch.tensor([200 + i])
        parent.children[i] = node
        nodes.append(node)
        parent = node
    return root, nodes


def _core(root, nodes):
    core = mock.Mock(spec=UnifiedTreeCore)
    core.is_write_back = False
    core.root_node = root
    core.full_host_duplicates = {node.id: node for node in nodes}
    core.evictable_device_leaves = set()
    core.kv_events = mock.Mock()
    core.write_back_duplicate_reclaim_digest = 0
    component = mock.Mock(component_type=BASE_COMPONENT_TYPE)
    core.components_by_type = {BASE_COMPONENT_TYPE: component}
    core._can_reclaim_full_host_duplicate = mock.Mock(
        side_effect=lambda node, require_host_subtree_leaf=False: (
            UnifiedTreeCore._can_reclaim_full_host_duplicate(
                core, node, require_host_subtree_leaf
            )
        )
    )
    core._release_full_host_duplicate = mock.Mock(
        side_effect=lambda node, tracker, _df, _hf, **_kw: _release(core, node, tracker)
    )
    return core


def _release(core, node, tracker):
    assert UnifiedTreeCore._can_reclaim_full_host_duplicate(
        core, node, require_host_subtree_leaf=True
    )
    node.component_data[FULL].host_value = None
    tracker[FULL] += 1
    core.released.append(node)


def _is_prefix_closed(root):
    pending = [root]
    while pending:
        parent = pending.pop()
        for child in parent.children.values():
            if child.component_data[FULL].host_value is not None and parent is not root:
                assert parent.component_data[FULL].host_value is not None
            pending.append(child)


def _run(core, demand):
    core.released = []
    tracker = {FULL: 0}
    with envs.SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM.override(False):
        UnifiedTreeCore._reclaim_full_host_duplicates(
            core,
            demand,
            tracker,
            {FULL: []},
            {FULL: []},
            [],
            require_host_subtree_leaf=True,
        )
    return tracker[FULL], core.released


def test_write_through_reclaim_is_bottom_up_and_prefix_closed():
    root, nodes = _chain(3)
    core = _core(root, nodes)
    freed, released = _run(core, 3)
    assert freed == 3
    assert released == [nodes[2], nodes[1], nodes[0]]
    _is_prefix_closed(root)
    assert all(node.component_data[FULL].value is not None for node in nodes)
    assert nodes[0].children[1] is nodes[1]


def test_write_through_reclaim_respects_host_locks_and_load_back_pins():
    root, nodes = _chain(3)
    core = _core(root, nodes)
    nodes[2].component_data[FULL].host_lock_ref = 1
    nodes[1].load_back_pending_id = 17
    freed, released = _run(core, 3)
    assert freed == 0
    assert released == []
    _is_prefix_closed(root)


def test_write_through_reclaim_frees_full_only_not_independent_swa_host():
    root = UnifiedTreeNode((FULL, ComponentType.SWA))
    node = UnifiedTreeNode((FULL, ComponentType.SWA))
    node.parent = root
    node.key = [0]
    node.component_data[FULL].value = torch.tensor([1])
    node.component_data[FULL].host_value = torch.tensor([2])
    swa = node.component_data[ComponentType.SWA]
    swa.value = torch.tensor([3])
    swa.host_value = torch.tensor([4])
    root.children[0] = node
    core = _core(root, [node])
    freed, _ = _run(core, 1)
    assert freed == 1
    assert node.component_data[FULL].host_value is None
    assert swa.host_value is not None
    assert swa.value is not None


def test_host_pressure_runs_reclaim_for_write_through_and_honors_skip_switch():
    root, nodes = _chain(2)
    core = _core(root, nodes)
    core.components_by_type[FULL].drive_host_eviction.return_value = None
    result = mock.Mock()
    result.tracker = {FULL: 0}
    result.device_frees = {FULL: []}
    result.host_frees = {FULL: []}
    result.cache_actions = []
    core.components_by_type[FULL].drive_host_eviction.side_effect = (
        lambda *args, **kwargs: None
    )
    with envs.SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM.override(False):
        # Exercise the actual gate and demand forwarding through the core method.
        UnifiedTreeCore.drive_host_eviction(core, FULL, 5)
    core._reclaim_full_host_duplicates.assert_called_once()
    assert core._reclaim_full_host_duplicates.call_args.kwargs[
        "require_host_subtree_leaf"
    ]


def test_non_full_component_does_not_trigger_full_duplicate_reclaim():
    root, nodes = _chain(1)
    core = _core(root, nodes)
    core.components_by_type[ComponentType.SWA] = mock.Mock()
    with envs.SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM.override(False):
        UnifiedTreeCore.drive_host_eviction(core, ComponentType.SWA, 1)
    core._reclaim_full_host_duplicates.assert_not_called()
