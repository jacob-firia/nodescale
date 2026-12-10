# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for NodeStuckMonitor."""

import errno as _errno
from unittest.mock import patch

import pytest

from src.mesh.node_stuck_monitor import NodeStuckMonitor

_MAC = "AA:BB:CC:DD:EE:FF:00:11"
_ECONNREFUSED = _errno.ECONNREFUSED


def _make_monitor(threshold: float = 60.0) -> NodeStuckMonitor:
    return NodeStuckMonitor(threshold_sec=threshold)


@pytest.mark.unit
class TestNodeStuckMonitorInit:
    def test_fresh_monitor_has_no_stuck_nodes(self):
        t = _make_monitor()
        assert t.stuck_node_count() == 0
        assert t.stuck_duration(_MAC) is None
        assert t.all_stuck_nodes() == []


@pytest.mark.unit
class TestOnStuckErrno:
    def test_first_call_is_not_awaiting_rejoin(self):
        t = _make_monitor()
        awaiting_rejoin = t.on_stuck_errno(_MAC, _ECONNREFUSED)
        assert awaiting_rejoin is False
        assert t.stuck_node_count() == 1

    def test_within_threshold_is_not_awaiting_rejoin(self):
        t = _make_monitor(threshold=60)
        # Patch monotonic to return a fixed start time and then 30s elapsed.
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)  # first call — records start=1000

        with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=30.0):
            awaiting_rejoin = t.on_stuck_errno(_MAC, _ECONNREFUSED)
        assert awaiting_rejoin is False

    def test_at_threshold_is_awaiting_rejoin(self):
        """Exactly at threshold_sec the node is awaiting its rejoin."""
        t = _make_monitor(threshold=60)
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)

        with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=60.0):
            awaiting_rejoin = t.on_stuck_errno(_MAC, _ECONNREFUSED)
        assert awaiting_rejoin is True

    def test_beyond_threshold_is_awaiting_rejoin(self):
        t = _make_monitor(threshold=60)
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)

        with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=300.0):
            awaiting_rejoin = t.on_stuck_errno(_MAC, _ECONNREFUSED)
        assert awaiting_rejoin is True

    def test_long_stuck_node_never_escalates(self):
        """However long one node stays stuck, it stays awaiting its rejoin."""
        t = _make_monitor(threshold=60)
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)

        for elapsed in (600.0, 700.0, 86_400.0):
            with patch(
                "src.mesh.node_stuck_monitor.duration_since_monotonic",
                return_value=elapsed,
            ):
                awaiting_rejoin = t.on_stuck_errno(_MAC, _ECONNREFUSED)
            assert awaiting_rejoin is True

    def test_multiple_nodes_tracked_independently(self):
        t = _make_monitor()
        mac2 = "BB:CC:DD:EE:FF:00:11:22"
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)

        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1050.0):
            t.on_stuck_errno(mac2, _ECONNREFUSED)

        assert t.stuck_node_count() == 2

    def test_stuck_duration_returns_elapsed(self):
        t = _make_monitor()
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)

        with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=42.5):
            d = t.stuck_duration(_MAC)
        assert d == 42.5

    def test_all_stuck_nodes_returns_correct_list(self):
        t = _make_monitor()
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)

        with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=10.0):
            nodes = t.all_stuck_nodes()

        assert len(nodes) == 1
        device_id, duration, e = nodes[0]
        assert device_id == _MAC
        assert duration == 10.0
        assert e == _ECONNREFUSED

    def test_different_errno_does_not_overwrite_first_seen_errno(self):
        """Subsequent calls with a different errno must not update the stored errno.

        The entry is created once on the first call; errno on subsequent calls
        is ignored. The stored value should always reflect the errno that
        triggered the *first* stuck event.
        """
        import errno as _errno_mod

        t = _make_monitor()
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _errno_mod.ECONNREFUSED)

        # Second call with a DIFFERENT errno — still within threshold (5s < 60s)
        # so it is not awaiting rejoin and must not overwrite the entry.
        with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=5.0):
            awaiting_rejoin = t.on_stuck_errno(_MAC, _errno_mod.EHOSTUNREACH)

        assert awaiting_rejoin is False

        # The stored errno must still be the *first* one (ECONNREFUSED).
        with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=5.0):
            nodes = t.all_stuck_nodes()
        assert len(nodes) == 1
        assert nodes[0][2] == _errno_mod.ECONNREFUSED  # first errno preserved


@pytest.mark.unit
class TestClearanceMethods:
    def test_on_successful_poll_clears_entry(self):
        t = _make_monitor()
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)
        assert t.stuck_node_count() == 1
        t.on_successful_poll(_MAC)
        assert t.stuck_node_count() == 0
        assert t.stuck_duration(_MAC) is None

    def test_on_successful_poll_unknown_node_is_noop(self):
        t = _make_monitor()
        t.on_successful_poll("unknown-mac")  # should not raise

    def test_on_rejoin_clears_entry(self):
        t = _make_monitor()
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)
        t.on_rejoin(_MAC)
        assert t.stuck_node_count() == 0

    def test_on_node_unregistered_clears_entry(self):
        t = _make_monitor()
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)
        t.on_node_unregistered(_MAC)
        assert t.stuck_node_count() == 0

    def test_clearance_only_clears_named_node(self):
        t = _make_monitor()
        mac2 = "BB:CC:DD:EE:FF:00:11:22"
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            t.on_stuck_errno(_MAC, _ECONNREFUSED)
            t.on_stuck_errno(mac2, _ECONNREFUSED)
        t.on_successful_poll(_MAC)
        assert t.stuck_node_count() == 1
        assert t.stuck_duration(mac2) is not None


@pytest.mark.unit
class TestThresholdChange:
    def test_gateway_settings_change_keeps_the_monitor_and_its_state(self):
        """The gateway keeps the monitor it was given when the threshold changes.

        The stuck-node clearance observer holds that same monitor, so a new
        object would leave it clearing nodes in a monitor no one reads.
        """
        from unittest.mock import MagicMock

        from src.mesh.gateway import MeshGateway

        monitor = _make_monitor(threshold=60)
        with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
            monitor.on_stuck_errno(_MAC, _ECONNREFUSED)
        gw = MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock(), node_stuck_monitor=monitor)

        gw.update_config({"node_stuck_threshold_sec": 5})

        assert gw._node_stuck_monitor is monitor
        assert monitor.stuck_node_count() == 1
        # Six seconds stuck: past the updated 5 s threshold, short of the initial 60 s.
        with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=6.0):
            assert monitor.on_stuck_errno(_MAC, _ECONNREFUSED) is True
