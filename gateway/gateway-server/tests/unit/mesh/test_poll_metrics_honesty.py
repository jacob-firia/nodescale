# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The poll metrics report what actually happened.

`@track_poll_performance` wraps `MeshGateway.poll_node`, and the two must agree
about what a failure looks like. `poll_node` handles its own failures — a
timeout or a transport error is logged, recorded on the node, and returned as
`None`; only `CancelledError` propagates — so a decorator that treated "did not
raise" as success would make three numbers lie:

* `success_rate` would be 100% by construction, on every gateway, always.
* `NodeMetrics.timeouts` would be permanently 0.
* The latency sample is only taken when the poll "succeeded", so every timeout
  would contribute its full `rpc_timeout` wall time to p50/p95/p99 — the
  percentiles inflated by exactly the failures they are supposed to exclude.

These tests drive the real decorator through the real `poll_node`, because the
contract lives in the seam between them and a test of either alone would miss it.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from src.core.devices.use_cases.property_sync_manager import PropertySyncManager
from src.mesh import PerformanceMonitor
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy

NODE_URI = "coap://[::1]:5683"


def _make_twin(mac: str = "test_mac") -> TransportNodeProxy:
    return TransportNodeProxy(mac, NODE_URI, sync_manager=PropertySyncManager(device_id=mac))


def _wire_swt_to_send_rpc(rpc: AsyncMock) -> None:
    """Route send_rpc_with_timeout through send_rpc, as production does."""

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        return await asyncio.wait_for(
            rpc.send_rpc(uri, func, args, response_expected=response_expected),
            timeout=timeout,
        )

    rpc.send_rpc_with_timeout = AsyncMock(side_effect=_swt)


@pytest.fixture
def monitor() -> PerformanceMonitor:
    return PerformanceMonitor()


@pytest.fixture
def gateway(monitor: PerformanceMonitor) -> tuple[MeshGateway, AsyncMock]:
    rpc = AsyncMock()
    _wire_swt_to_send_rpc(rpc)
    return MeshGateway(rpc=rpc, udp_rpc=Mock(), performance_monitor=monitor), rpc


class TestAPollThatBroughtNothingBack:
    """A timeout is a failed poll, not a fast one."""

    async def test_a_timeout_is_counted_as_a_failure(
        self, gateway: tuple[MeshGateway, AsyncMock], monitor: PerformanceMonitor
    ) -> None:
        gw, rpc = gateway
        rpc.send_rpc.side_effect = TimeoutError

        assert await gw.poll_node(_make_twin()) is None

        metrics = monitor.node_metrics[NODE_URI]
        assert metrics.polls == 1
        assert metrics.successes == 0
        assert metrics.timeouts == 1

    async def test_a_transport_error_is_counted_as_a_failure(
        self, gateway: tuple[MeshGateway, AsyncMock], monitor: PerformanceMonitor
    ) -> None:
        """`poll_node` swallows bare Exception too, and returns None for it."""
        gw, rpc = gateway
        rpc.send_rpc.side_effect = OSError("network unreachable")

        assert await gw.poll_node(_make_twin()) is None

        metrics = monitor.node_metrics[NODE_URI]
        assert metrics.polls == 1
        assert metrics.successes == 0
        assert metrics.timeouts == 1

    async def test_a_response_is_still_counted_as_a_success(
        self, gateway: tuple[MeshGateway, AsyncMock], monitor: PerformanceMonitor
    ) -> None:
        gw, rpc = gateway
        rpc.send_rpc.return_value = {"envsns": {"air_temp": 25.0}}

        await gw.poll_node(_make_twin())

        metrics = monitor.node_metrics[NODE_URI]
        assert metrics.polls == 1
        assert metrics.successes == 1
        assert metrics.timeouts == 0


class TestTheNumbersThatAreRead:
    """The headline stats move off their pinned values."""

    async def test_success_rate_is_no_longer_100_by_construction(
        self, gateway: tuple[MeshGateway, AsyncMock], monitor: PerformanceMonitor
    ) -> None:
        gw, rpc = gateway
        twin = _make_twin()

        rpc.send_rpc.return_value = {"envsns": {"air_temp": 25.0}}
        await gw.poll_node(twin)
        rpc.send_rpc.side_effect = TimeoutError
        await gw.poll_node(twin)

        assert monitor.node_metrics[NODE_URI].get_stats()["success_rate"] == 50.0

    async def test_a_timeout_contributes_no_latency_sample(
        self, gateway: tuple[MeshGateway, AsyncMock], monitor: PerformanceMonitor
    ) -> None:
        """The percentile inflation: a timeout's wall time is ≥ rpc_timeout by
        definition, so counting it would drag every percentile toward the
        timeout ceiling — describing the failures rather than the service."""
        gw, rpc = gateway
        twin = _make_twin()

        rpc.send_rpc.return_value = {"envsns": {"air_temp": 25.0}}
        await gw.poll_node(twin)
        rpc.send_rpc.side_effect = TimeoutError
        await gw.poll_node(twin)
        await gw.poll_node(twin)

        metrics = monitor.node_metrics[NODE_URI]
        assert metrics.polls == 3
        assert len(metrics.latencies) == 1, "only the one poll that answered has a latency"
