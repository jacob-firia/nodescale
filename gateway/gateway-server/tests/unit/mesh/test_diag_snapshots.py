# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh's side of ``MeshDiagnosticsPort``: snapshots of its own state.

The diagnostics and the gateway status read the transport only through these
snapshots, so each one must carry what the transport actually holds.
"""

import errno
from unittest.mock import MagicMock, patch

import pytest

from src.mesh.gateway import MeshGateway
from src.mesh.node_stuck_monitor import NodeStuckMonitor
from src.mesh.service import MeshService
from src.mesh.transport_health import CoapTransportSnapshot, StuckNode, Udp6ListenerSnapshot
from src.mesh.udp6_rpc import UDP6RPC

pytestmark = pytest.mark.unit


def test_the_transport_snapshot_carries_the_gateways_state() -> None:
    monitor = NodeStuckMonitor()
    with patch("src.mesh.node_stuck_monitor.monotonic", return_value=100.0):
        monitor.on_stuck_errno("node-1", errno.EHOSTUNREACH)
    gw = MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock(), node_stuck_monitor=monitor)
    gw.context_reset_count = 2
    gw.last_context_reset = 1234.0
    gw._context_reset_trigger = "recvq_stall"
    gw._context_reset_log.append({"type": "completed", "ts": 1234.0})
    gw._poll_failure_log.append({"node": "node-1", "reason": "timeout"})
    gw.registered_nodes["node-1"] = MagicMock()

    with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=7.5):
        snapshot = gw.transport_snapshot()

    assert snapshot == CoapTransportSnapshot(
        context_reset_in_progress=False,
        context_reset_count=2,
        last_context_reset=1234.0,
        last_reset_trigger="recvq_stall",
        context_resets=({"type": "completed", "ts": 1234.0},),
        poll_failures=({"node": "node-1", "reason": "timeout"},),
        stuck_nodes=(StuckNode("node-1", 7.5, errno.EHOSTUNREACH),),
        registered_node_count=1,
    )


def test_a_gateway_that_never_reset_reports_no_trigger() -> None:
    snapshot = MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock()).transport_snapshot()

    assert snapshot.last_reset_trigger is None
    assert snapshot.context_resets == ()


def test_the_listener_snapshot_carries_the_listeners_state() -> None:
    udp = UDP6RPC()
    udp._bind = ("::", 2113)
    udp._listener_dead = True
    udp._listener_started_at = 10.0
    udp._last_registration_received_at = 20.0
    udp._send_failure_count = 3

    assert udp.listener_snapshot() == Udp6ListenerSnapshot(
        bind=("::", 2113),
        listener_dead=True,
        listener_started_at=10.0,
        last_registration_received_at=20.0,
        send_failure_count=3,
    )


def test_the_mesh_service_gives_no_snapshot_before_it_starts() -> None:
    service = MeshService()

    assert service.transport_snapshot() is None
    assert service.udp6_listener_snapshot() is None
