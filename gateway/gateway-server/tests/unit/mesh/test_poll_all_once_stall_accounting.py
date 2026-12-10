# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: suppressed nodes don't feed a mesh's stall accounting.

Otherwise a single-node site doing an operator reboot would read as
"fleet down" and fire spurious CoAP context resets.
"""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.mesh_sweep import DEFAULT_MESH_ID

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:FF"


def _suppressed_twin(mac: str = MAC):
    from src.mesh import ConnectionStatus

    twin = MagicMock()
    twin.mac = mac
    twin.mesh_id = DEFAULT_MESH_ID
    twin.uri = "coap://[fd12::1]:5683"
    twin.status = ConnectionStatus.ONLINE
    twin.is_detached = False
    twin.response_count = 0
    twin.needs_full_read = False
    twin.fget_on_cooldown = MagicMock(return_value=False)
    twin._sync_manager = MagicMock()
    twin._sync_manager.get_pending_desired_data.return_value = {}
    twin.record_poll_attempt = MagicMock()
    twin.record_failed_poll = MagicMock(return_value=False)
    twin.poll_lock = asyncio.Lock()
    return twin


def _gateway_with_registry(*, suppressed: bool):
    from src.core.devices.node_domain import Node, NodeRegistry
    from src.mesh.gateway import MeshGateway

    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=TimeoutError())
    gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock())
    registry = NodeRegistry()
    node = Node(MAC)
    if suppressed:
        node.mark_expected_down(time.time() + 300, "operator_reboot")  # suppressed now
    registry._nodes[MAC] = node
    gw.set_node_registry(registry)
    return gw


@pytest.mark.asyncio
async def test_all_suppressed_cycle_does_not_count_as_mesh_stall():
    gw = _gateway_with_registry(suppressed=True)
    gw.registered_nodes[MAC] = _suppressed_twin()

    before = gw.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles
    await gw.poll_all_once()

    assert gw.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles == before  # not incremented
    assert gw.context_reset_count == 0


@pytest.mark.asyncio
async def test_unsuppressed_timeout_still_counts_as_stall_cycle():
    gw = _gateway_with_registry(suppressed=False)
    gw.registered_nodes[MAC] = _suppressed_twin()

    before = gw.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles
    await gw.poll_all_once()

    assert gw.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles == before + 1


@pytest.mark.asyncio
async def test_partial_suppression_still_counts_stall_cycle():
    """A real timeout from an unsuppressed node is genuine stall evidence."""
    from src.core.devices.node_domain import Node, NodeRegistry
    from src.mesh.gateway import MeshGateway

    other = "11:22:33:44:55:66"
    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=TimeoutError())
    gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock())
    registry = NodeRegistry()
    suppressed_node = Node(MAC)
    suppressed_node.mark_expected_down(time.time() + 300, "operator_reboot")
    registry._nodes[MAC] = suppressed_node
    registry._nodes[other] = Node(other)  # no window — real failure evidence
    gw.set_node_registry(registry)
    gw.registered_nodes[MAC] = _suppressed_twin()
    gw.registered_nodes[other] = _suppressed_twin(other)

    before = gw.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles
    await gw.poll_all_once()

    assert gw.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles == before + 1
