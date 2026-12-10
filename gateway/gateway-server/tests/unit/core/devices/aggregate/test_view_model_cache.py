# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for ViewModelCache.

The cache maintains ONE per-device VM (`_node_vms`); a pack's
kind is a sub-model embedded in the union variant. There is no separate per-kind
cache half, so these tests exercise the single node builder + diff/store path.
Each recompute returns the MACs whose cached VM changed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.aggregate.view_model_cache import ViewModelCache
from src.core.devices.aggregate.vm_build_inputs import VMBuildInputs
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


class TestViewModelCacheSkeleton:
    def test_constructs_empty(self) -> None:
        cache = ViewModelCache()
        assert cache.all_node_vms() == []

    def test_get_missing_node_vm_returns_none(self) -> None:
        cache = ViewModelCache()
        assert cache.get_node_vm("AA:BB:CC:DD:EE:01") is None


def _make_node(mac: str = "AA:BB:CC:DD:EE:01") -> MagicMock:
    node = MagicMock()
    node.device_id = mac
    node.feature_set_names = {NODE_SET, "pwr", "envsns"}
    node.is_online = True
    node.last_seen = datetime.now(UTC)
    return node


class TestRecomputeForNode:
    def test_first_call_populates_cache_and_reports_the_change(self) -> None:
        # A first ingest stores the canonical device (node) VM, the single
        # per-device VM the cache maintains.
        node_vm_v1 = MagicMock()
        builder = MagicMock(return_value=node_vm_v1)
        cache = ViewModelCache(node_vm_builder=builder)
        node = _make_node()

        changed = cache.recompute_for_node(node, {})

        assert changed == ["AA:BB:CC:DD:EE:01"]
        assert cache.get_node_vm("AA:BB:CC:DD:EE:01") is node_vm_v1

    def test_unchanged_vm_reports_no_change(self) -> None:
        node_vm = MagicMock()
        builder = MagicMock(side_effect=[node_vm, node_vm])
        cache = ViewModelCache(node_vm_builder=builder)
        node = _make_node()
        cache.recompute_for_node(node, {})

        changed = cache.recompute_for_node(node, {})

        assert changed == []

    def test_node_of_another_kind_is_cached(self) -> None:
        # The cache builds ONE per-device VM regardless of kind: a tag
        # scanner (node + tagctl, no envsns) still gets a node VM.
        node = _make_node()
        node.feature_set_names = {NODE_SET, "tagctl"}
        node_vm = MagicMock()
        builder = MagicMock(return_value=node_vm)
        cache = ViewModelCache(node_vm_builder=builder)

        changed = cache.recompute_for_node(node, {})

        assert changed == ["AA:BB:CC:DD:EE:01"]
        assert cache.get_node_vm("AA:BB:CC:DD:EE:01") is node_vm

    def test_missing_node_reports_no_change(self) -> None:
        cache = ViewModelCache()
        assert cache.recompute_for_node(None, {}) == []


class TestRecomputeAll:
    def test_empty_cache_reports_no_change(self) -> None:
        cache = ViewModelCache()
        assert cache.recompute_all({}) == []

    def test_recomputes_every_cached_mac(self) -> None:
        # recompute_all rebuilds every cached MAC into its canonical device
        # (node) VM, so every MAC whose VM moved is reported.
        node_v1_a = MagicMock()
        node_v1_b = MagicMock()
        node_v2_a = MagicMock()
        node_v2_a.__eq__ = lambda self, other: False
        node_v2_b = MagicMock()
        node_v2_b.__eq__ = lambda self, other: False

        node_builder_calls: list[Any] = []

        def node_builder(node, now, node_id, name, ctx=None, **_):
            ctx_dict = dict(ctx or {})
            node_builder_calls.append((node.device_id, ctx_dict))
            return {
                ("AA:BB:CC:DD:EE:01", 0): node_v1_a,
                ("AA:BB:CC:DD:EE:02", 0): node_v1_b,
                ("AA:BB:CC:DD:EE:01", 1): node_v2_a,
                ("AA:BB:CC:DD:EE:02", 1): node_v2_b,
            }[(node.device_id, ctx_dict.get("__ver", 0))]

        cache = ViewModelCache(node_vm_builder=node_builder)
        node_a = _make_node("AA:BB:CC:DD:EE:01")
        node_b = _make_node("AA:BB:CC:DD:EE:02")
        cache.recompute_for_node(node_a, {"__ver": 0})
        cache.recompute_for_node(node_b, {"__ver": 0})
        node_builder_calls.clear()

        changed = cache.recompute_all({"__ver": 1})

        assert len(changed) == 2
        assert set(changed) == {
            "AA:BB:CC:DD:EE:01",
            "AA:BB:CC:DD:EE:02",
        }
        assert len(node_builder_calls) == 2

    def test_preserves_friendly_name_when_no_name_passed(self) -> None:
        """After per-node recompute supplies a friendly name, recompute_all must
        keep using it, so a fleet-wide context change (a site-context change, a
        fleet-wide command) never rebuilds a cached VM with name=None and flips
        the operator-facing label back to device_id between polls."""
        node_v1 = MagicMock()
        node_v2 = MagicMock()
        node_v2.__eq__ = lambda self, other: False

        node_name_calls: list[str | None] = []

        call_count = [0]

        def node_builder(node, now, node_id, name, **_):
            node_name_calls.append(name)
            result = node_v1 if call_count[0] == 0 else node_v2
            call_count[0] += 1
            return result

        cache = ViewModelCache(node_vm_builder=node_builder)
        node = _make_node("AA:BB:CC:DD:EE:01")

        cache.recompute_for_node(
            node,
            {"__ver": 0},
            inputs=VMBuildInputs(
                name="N-17",
                node_id="node-AA:BB:CC:DD:EE:01",
            ),
        )
        assert node_name_calls == ["N-17"]

        cache.recompute_all({"__ver": 1})

        assert node_name_calls == [
            "N-17",
            "N-17",
        ], "recompute_all should re-use the friendly name from the per-node ingest"


class TestOneDeviceOneRow:
    """A device that gains a node config must MOVE keys, not gain a sibling.

    A freshly-joined node can be polled before its node config exists, so
    its row is keyed by MAC. When the config lands the row is re-keyed to the
    node_id; a MAC entry left behind would be orphaned — still in the list,
    still `isOnline: true`, frozen at its last pre-config poll, and not a
    node, so every `/nodes/{id}/…` route 404s on it, and fleet counts
    would double-count the node and never age the twin out.
    """

    MAC = "AA:BB:CC:DD:EE:01"
    WID = "node-AA:BB:CC:DD:EE:01"

    def _cache(self) -> ViewModelCache:
        return ViewModelCache(node_vm_builder=lambda **kwargs: MagicMock())

    def test_config_arriving_moves_the_row_instead_of_duplicating_it(self) -> None:
        cache = self._cache()
        node = _make_node(self.MAC)

        # Polled before the node config exists: keyed by MAC.
        cache.recompute_for_node(node, {})
        assert cache.get_node_vm(self.MAC) is not None
        assert len(cache.all_node_vms()) == 1

        # Config lands.
        cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id=self.WID))

        assert len(cache.all_node_vms()) == 1, "one device must not serve two rows"
        assert cache.get_node_vm(self.WID) is not None
        assert cache.get_node_vm(self.MAC) is None, "the MAC-keyed row must not outlive the config"

    def test_stale_key_goes_even_when_the_rebuilt_vm_does_not_emit(self) -> None:
        # The re-key must not be conditional on the diff: an identical VM under a
        # new key would otherwise leave the old row behind silently.
        same_vm = MagicMock()
        cache = ViewModelCache(node_vm_builder=lambda **kwargs: same_vm)
        node = _make_node(self.MAC)
        cache.recompute_for_node(node, {})

        cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id=self.WID))

        assert cache.get_node_vm(self.MAC) is None
        assert len(cache.all_node_vms()) == 1

    def test_evict_removes_both_keys_a_mac_has_occupied(self) -> None:
        cache = self._cache()
        node = _make_node(self.MAC)
        cache.recompute_for_node(node, {})
        cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id=self.WID))

        cache.evict(self.MAC)

        assert cache.all_node_vms() == []
        assert cache.get_node_vm(self.MAC) is None
        assert cache.get_node_vm(self.WID) is None

    def test_recompute_all_does_not_resurrect_the_mac_row(self) -> None:
        cache = self._cache()
        node = _make_node(self.MAC)
        cache.recompute_for_node(node, {})
        cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id=self.WID))

        cache.recompute_all({})

        assert len(cache.all_node_vms()) == 1
        assert cache.get_node_vm(self.MAC) is None


class _QualityVM:
    """The smallest VM the diff gate and the sweep both read: just the tier."""

    def __init__(self, quality: str) -> None:
        self.quality = quality

    def model_dump(self, **_: Any) -> dict[str, Any]:
        return {"quality": self.quality}


def _silent_capable_node(mac: str, *, last_seen: float, online: bool = True) -> MagicMock:
    node = MagicMock()
    node.device_id = mac
    node.is_online = online
    node.connectivity.last_seen = last_seen
    return node


def _tier(cache: ViewModelCache, key: str) -> str:
    vm = cache.get_node_vm(key)
    assert vm is not None
    return vm.quality


class TestRecomputeStaleQuality:
    """The freshness sweep rebuilds only the devices whose tier flipped."""

    @pytest.fixture
    def clock(self) -> Any:
        from src.core.shared.clock import TestClock, reset_clock, set_clock

        c = TestClock(start=datetime(2026, 9, 30, 12, 0, tzinfo=UTC).timestamp())
        set_clock(c)
        yield c
        reset_clock()

    def _cache(self) -> tuple[ViewModelCache, MagicMock]:
        from src.core.devices.rules.freshness import node_quality

        builder = MagicMock(side_effect=lambda node, **_: _QualityVM(node_quality(node)))
        return ViewModelCache(node_vm_builder=builder), builder

    def test_steady_state_rebuilds_nothing(self, clock: Any) -> None:
        cache, builder = self._cache()
        for mac in ("A", "B", "C"):
            cache.recompute_for_node(_silent_capable_node(mac, last_seen=clock.epoch()), {})
        builder.reset_mock()

        assert cache.recompute_stale_quality({}) == []
        assert builder.call_count == 0

    def test_only_the_silent_device_is_rebuilt_when_it_goes_stale(self, clock: Any) -> None:
        from src.core.devices.rules.freshness import STALE_THRESHOLD_SEC

        cache, builder = self._cache()
        silent = _silent_capable_node("A", last_seen=clock.epoch())
        heard = _silent_capable_node("B", last_seen=clock.epoch())
        cache.recompute_for_node(silent, {})
        cache.recompute_for_node(heard, {})

        clock.advance(STALE_THRESHOLD_SEC + 5)
        heard.connectivity.last_seen = clock.epoch()  # B was polled; its VM is rebuilt by ingest
        cache.recompute_for_node(heard, {})
        builder.reset_mock()

        changed = cache.recompute_stale_quality({})

        assert builder.call_count == 1
        assert changed == ["A"]
        assert _tier(cache, "A") == "stale"
        assert _tier(cache, "B") == "good"

    def test_going_offline_flips_to_bad_once(self, clock: Any) -> None:
        cache, builder = self._cache()
        node = _silent_capable_node("A", last_seen=clock.epoch())
        cache.recompute_for_node(node, {})

        node.is_online = False
        assert len(cache.recompute_stale_quality({})) == 1
        assert _tier(cache, "A") == "bad"

        builder.reset_mock()
        assert cache.recompute_stale_quality({}) == []
        assert builder.call_count == 0

    def test_replays_the_cached_inputs(self, clock: Any) -> None:
        # Same guarantee as recompute_all: a sweep rebuild must not blank a
        # per-node field that only the ingest path supplies.
        cache, builder = self._cache()
        node = _silent_capable_node("A", last_seen=clock.epoch())
        cache.recompute_for_node(node, {}, inputs=VMBuildInputs(name="Row 7", node_id="N-7"))

        node.is_online = False
        cache.recompute_stale_quality({})

        assert builder.call_args.kwargs["name"] == "Row 7"
        assert builder.call_args.kwargs["node_id"] == "N-7"
        assert _tier(cache, "N-7") == "bad"
