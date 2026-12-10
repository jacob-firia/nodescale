# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The poll loop's side of ``ExpectedDownPort``.

The rules for when a node is expected to go silent are the devices
context's (``ExpectedDownWindows``). The transport hands it what a poll
delivered and reported, asks it about each failure, and counts nothing for
one it expects.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.mesh.features_desc import NODE_SET
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:FF"


def _twin(pending: dict[str, Any] | None = None) -> Any:
    twin = MagicMock()
    twin.mac = MAC
    twin.mesh_id = DEFAULT_MESH_ID
    twin.uri = "coap://[fd12::1]:5683"
    twin.is_detached = False
    twin._sync_manager = MagicMock()
    twin._sync_manager.get_pending_desired_data.return_value = pending or {}
    twin.record_poll_attempt = MagicMock()
    twin.record_failed_poll = MagicMock(return_value=False)
    twin.record_successful_response = MagicMock(return_value=False)
    return twin


def _gateway(*, answer: Any = None, exc: Exception | None = None) -> tuple[MeshGateway, MagicMock]:
    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(return_value=answer if answer is not None else {}, side_effect=exc)
    gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock())
    port = MagicMock()
    port.failure_is_expected.return_value = False
    gw.set_expected_down(port)
    return gw, port


@pytest.mark.asyncio
async def test_delivered_writes_reach_the_port() -> None:
    gw, port = _gateway()
    twin = _twin({NODE_SET: {"rebootTmo": 5}})

    await gw.poll_node(twin)

    port.on_writes_delivered.assert_called_once_with(twin, {NODE_SET: {"rebootTmo": 5}})


@pytest.mark.asyncio
async def test_a_poll_that_delivers_nothing_hands_over_no_writes() -> None:
    gw, port = _gateway()

    await gw.poll_node(_twin())

    port.on_writes_delivered.assert_not_called()


@pytest.mark.asyncio
async def test_each_report_reaches_the_port() -> None:
    gw, port = _gateway()

    with patch("src.mesh.gateway.decode_inbound_partial", return_value=({NODE_SET: {"fwMainPct": 42}}, {}, {})):
        await gw.poll_node(_twin())

    port.on_report.assert_called_once_with(MAC, {NODE_SET: {"fwMainPct": 42}})


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [TimeoutError(), ConnectionError("node rebooting")])
async def test_an_expected_failure_counts_nothing(exc: Exception) -> None:
    gw, port = _gateway(exc=exc)
    port.failure_is_expected.return_value = True
    twin = _twin()

    assert await gw.poll_node(twin) is None

    port.failure_is_expected.assert_called_once()
    twin.record_failed_poll.assert_not_called()
    assert len(gw._poll_failure_log) == 0


@pytest.mark.asyncio
async def test_an_unexpected_failure_counts() -> None:
    gw, _port = _gateway(exc=TimeoutError())
    twin = _twin()

    await gw.poll_node(twin)

    twin.record_failed_poll.assert_called_once()
    assert len(gw._poll_failure_log) == 1


@pytest.mark.asyncio
async def test_with_no_port_every_failure_counts() -> None:
    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=TimeoutError())
    gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock())
    twin = _twin()

    await gw.poll_node(twin)

    twin.record_failed_poll.assert_called_once()


@pytest.mark.asyncio
async def test_a_registration_makes_the_port_forget_the_node() -> None:
    """A node that registers has rebooted, duplicates included."""
    from src.mesh import ConnectionStatus

    gw, port = _gateway()
    twin = MagicMock()
    twin.status = ConnectionStatus.ONLINE
    gw.registered_nodes[MAC] = twin

    await gw.handle_registration(("fd12::1", 2113), [MAC])

    port.forget.assert_called_once_with(MAC)


def test_a_released_node_is_forgotten() -> None:
    from src.mesh import ConnectionStatus

    gw, port = _gateway()
    twin = MagicMock()
    twin.mac = MAC
    twin.status = ConnectionStatus.OFFLINE
    gw.registered_nodes[MAC] = twin

    gw.release_node(MAC)

    port.forget.assert_called_once_with(MAC)
