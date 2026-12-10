# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MeshGateway pulls prior_state from NodeRegistry when set."""

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID

pytestmark = pytest.mark.unit


def test_default_node_registry_is_none() -> None:
    """Without explicit setter call, _node_registry is None."""
    gateway = MeshGateway(MagicMock(), MagicMock())
    assert gateway._node_registry is None


def test_set_node_registry_attaches_registry() -> None:
    """set_node_registry attaches the registry."""
    gateway = MeshGateway(MagicMock(), MagicMock())
    registry = NodeRegistry()
    gateway.set_node_registry(registry)
    assert gateway._node_registry is registry


def test_set_node_registry_replaceable() -> None:
    """set_node_registry can be called multiple times."""
    gateway = MeshGateway(MagicMock(), MagicMock())
    registry1 = NodeRegistry()
    registry2 = NodeRegistry()
    gateway.set_node_registry(registry1)
    gateway.set_node_registry(registry2)
    assert gateway._node_registry is registry2


async def test_poll_node_passes_registry_snapshot_to_decode() -> None:
    """poll_node must pass the registry's prior snapshot to decode_inbound_partial."""
    import asyncio as _asyncio
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.mesh.node_proxy import TransportNodeProxy

    rpc = MagicMock()
    rpc.send_rpc = AsyncMock(return_value={1: {2: 100}})

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        return await _asyncio.wait_for(
            rpc.send_rpc(uri, func, args, response_expected=response_expected),
            timeout=timeout,
        )

    rpc.send_rpc_with_timeout = AsyncMock(side_effect=_swt)
    udp_rpc = MagicMock()

    gateway = MeshGateway(rpc, udp_rpc)
    registry = NodeRegistry()
    node = registry.get_or_create("AA:BB:CC:DD:EE:FF")
    node.merge_feature_data("tagctl", {"tag_rssi": [-46.0, -51.0]})
    gateway.set_node_registry(registry)

    sync_manager = MagicMock()
    sync_manager.get_pending_desired_data.return_value = {}
    node_twin = MagicMock(spec=TransportNodeProxy)
    node_twin.mac = "AA:BB:CC:DD:EE:FF"
    node_twin.mesh_id = DEFAULT_MESH_ID
    node_twin.uri = "coap://[fe80::1]/"
    node_twin.is_detached = False
    node_twin._sync_manager = sync_manager
    node_twin.record_poll_attempt = MagicMock()
    node_twin.record_successful_response = MagicMock(return_value=False)
    # Real lock: poll_node serializes per-node via `async with node_twin.poll_lock`,
    # and spec'd mocks don't auto-provide attributes that are only class
    # annotations on TransportNodeProxy.
    node_twin.poll_lock = _asyncio.Lock()

    captured: dict[str, Any] = {}

    def fake_decode(
        _data: Any, prior_state: Any = None, *, schema: Any = None
    ) -> tuple[dict[str, Any], dict[str, str], dict[str, str]]:
        captured["prior_state"] = prior_state
        captured["schema"] = schema
        return ({}, {}, {})

    with patch("src.mesh.gateway.decode_inbound_partial", fake_decode):
        await gateway.poll_node(node_twin)

    assert captured["prior_state"] == {"tagctl": {"tag_rssi": [-46.0, -51.0]}}


async def test_poll_node_passes_none_when_no_registry() -> None:
    """poll_node passes prior_state=None when no NodeRegistry is attached."""
    import asyncio as _asyncio
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.mesh.node_proxy import TransportNodeProxy

    rpc = MagicMock()
    rpc.send_rpc = AsyncMock(return_value={1: {2: 100}})

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        return await _asyncio.wait_for(
            rpc.send_rpc(uri, func, args, response_expected=response_expected),
            timeout=timeout,
        )

    rpc.send_rpc_with_timeout = AsyncMock(side_effect=_swt)
    udp_rpc = MagicMock()

    gateway = MeshGateway(rpc, udp_rpc)
    sync_manager = MagicMock()
    sync_manager.get_pending_desired_data.return_value = {}
    node_twin = MagicMock(spec=TransportNodeProxy)
    node_twin.mac = "AA:BB:CC:DD:EE:FF"
    node_twin.mesh_id = DEFAULT_MESH_ID
    node_twin.uri = "coap://[fe80::1]/"
    node_twin.is_detached = False
    node_twin._sync_manager = sync_manager
    node_twin.record_poll_attempt = MagicMock()
    node_twin.record_successful_response = MagicMock(return_value=False)
    # Real lock: poll_node serializes per-node via `async with node_twin.poll_lock`,
    # and spec'd mocks don't auto-provide attributes that are only class
    # annotations on TransportNodeProxy.
    node_twin.poll_lock = _asyncio.Lock()

    captured: dict[str, Any] = {}

    def fake_decode(
        _data: Any, prior_state: Any = None, *, schema: Any = None
    ) -> tuple[dict[str, Any], dict[str, str], dict[str, str]]:
        captured["prior_state"] = prior_state
        captured["schema"] = schema
        return ({}, {}, {})

    with patch("src.mesh.gateway.decode_inbound_partial", fake_decode):
        await gateway.poll_node(node_twin)

    assert captured["prior_state"] is None
