# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-cycle poll outcomes are kept, not just logged.

Every poll cycle already counted how many nodes answered (the mesh-stall
count needs it) — and then threw the numbers away with the log line. The
mesh-health trendlines need exactly that series, and it is the trustworthy
source for it: the count comes from the nodes' own response counters, so it
cannot repeat the failure that pinned PerformanceMonitor's success_rate at
100% (a wrapper inferring success from a call that did not raise).

The counts are stored as facts. No ratio is precomputed, so a consumer can ask
for any window without the ring having already decided one.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, Mock

import pytest

from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID, POLL_CYCLE_HISTORY_CAPACITY

if TYPE_CHECKING:
    from src.core.shared.ring_buffer.ring_buffer import RingBuffer


@pytest.fixture
def gateway() -> MeshGateway:
    return MeshGateway(rpc=AsyncMock(), udp_rpc=Mock())


def _node(mac: str, response_count: int) -> Any:
    return SimpleNamespace(mac=mac, response_count=response_count)


def _cycle(gateway: MeshGateway, before: dict[str, int], after: dict[str, int]) -> None:
    """Run one cycle's bookkeeping: nodes at `after`, snapshot taken at `before`."""
    nodes = [_node(mac, count) for mac, count in after.items()]
    gateway.sweeps[DEFAULT_MESH_ID].end_cycle(nodes, before, gateway._is_poll_suppressed)


def _history(gateway: MeshGateway) -> RingBuffer[dict[str, Any]]:
    return gateway.sweeps[DEFAULT_MESH_ID].poll_cycle_history


class TestWhatIsRecorded:
    def test_a_cycle_records_who_answered(self, gateway: MeshGateway) -> None:
        _cycle(gateway, before={"a": 4, "b": 9, "c": 2}, after={"a": 5, "b": 9, "c": 3})

        (record,) = _history(gateway).get_all()
        assert record["polled"] == 3
        assert record["successes"] == 2
        assert record["timeouts"] == 1

    def test_a_silent_fleet_records_a_silent_cycle(self, gateway: MeshGateway) -> None:
        """The window that matters most is the one where nothing came back."""
        _cycle(gateway, before={"a": 4, "b": 9}, after={"a": 4, "b": 9})

        (record,) = _history(gateway).get_all()
        assert record["polled"] == 2
        assert record["successes"] == 0
        assert record["timeouts"] == 2

    def test_each_cycle_appends(self, gateway: MeshGateway) -> None:
        _cycle(gateway, before={"a": 0}, after={"a": 1})
        _cycle(gateway, before={"a": 1}, after={"a": 1})
        _cycle(gateway, before={"a": 1}, after={"a": 2})

        assert [r["successes"] for r in _history(gateway).get_all()] == [1, 0, 1]

    def test_it_is_timestamped(self, gateway: MeshGateway) -> None:
        _cycle(gateway, before={"a": 0}, after={"a": 1})

        assert _history(gateway).peek_last()["ts"] > 0

    def test_it_stores_counts_rather_than_a_rate(self, gateway: MeshGateway) -> None:
        """A precomputed ratio would fix the averaging window forever."""
        _cycle(gateway, before={"a": 0}, after={"a": 1})

        record = _history(gateway).peek_last()
        assert set(record) == {"ts", "polled", "successes", "timeouts", "suppressed"}
        assert all(isinstance(record[k], int) for k in ("polled", "successes", "timeouts", "suppressed"))


class TestWhatIsNotRecorded:
    def test_an_all_suppressed_cycle_is_not_evidence(self, gateway: MeshGateway) -> None:
        """Every node inside an expected reboot window: no news either way, and
        recording it as a total failure would draw an outage that never was."""
        suppressed_registry = Mock()
        suppressed_registry.get.return_value = Mock(is_poll_suppressed=Mock(return_value=True))
        gateway._node_registry = suppressed_registry

        _cycle(gateway, before={"a": 4}, after={"a": 4})

        assert _history(gateway).get_all() == []


class TestBounds:
    def test_the_history_is_bounded(self, gateway: MeshGateway) -> None:
        """It runs for the life of the process; unbounded is not an option."""
        for i in range(POLL_CYCLE_HISTORY_CAPACITY + 50):
            _cycle(gateway, before={"a": i}, after={"a": i + 1})

        assert len(_history(gateway)) == POLL_CYCLE_HISTORY_CAPACITY

    def test_it_holds_a_day_at_the_default_interval(self) -> None:
        assert POLL_CYCLE_HISTORY_CAPACITY == 24 * 60 * 60 // 5
