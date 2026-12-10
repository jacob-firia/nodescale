# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests for fget-failure cooldown in poll_node / poll_all_once.

Verifies:
- Each fget timeout increments fget_fail_count
- At FGET_MAX_RETRIES consecutive failures → cooldown armed + one ErrorStore record
- While on cooldown, poll_all_once sends ``get`` not ``fget``
- A fourth (post-arming) failure does NOT emit a second record (latch)
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.infrastructure.errors.error_store import get_error_store, init_error_store
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import FGET_MAX_RETRIES
from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_rpc() -> Any:
    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=TimeoutError())
    return rpc


@pytest.fixture
def mock_udp_rpc() -> Any:
    udp = MagicMock()
    udp.register_handler = MagicMock()
    return udp


@pytest.fixture
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> MeshGateway:
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={
            "rpc_timeout": 1.0,
            "max_failed_polls": 10,  # keep node online during the test
            "fget_max_retries": FGET_MAX_RETRIES,
            "fget_cooldown_sec": 300,
        },
    )


@pytest.fixture
def armed_twin() -> Any:
    """A TransportNodeProxy with needs_full_read=True, status=ONLINE."""
    from src.core.devices.use_cases.property_sync_manager import CommandsManager

    mac = "AA:BB:CC:DD:EE:01"
    sync_manager = CommandsManager().create_mesh_sync_manager(mac, MagicMock(status=ConnectionStatus.ONLINE))
    twin = TransportNodeProxy(
        node_mac=mac,
        node_uri="coap://[fe80::1]:5683",
        sync_manager=sync_manager,
    )
    twin.status = ConnectionStatus.ONLINE
    twin.needs_full_read = True
    return twin


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fget_fail_count_increments_on_timeout(gateway: MeshGateway, armed_twin: Any, mock_rpc: Any) -> None:
    """Each poll_node(full_get=True) timeout increments fget_fail_count."""
    assert armed_twin.fget_fail_count == 0
    await gateway.poll_node(armed_twin, full_get=True)
    assert armed_twin.fget_fail_count == 1
    await gateway.poll_node(armed_twin, full_get=True)
    assert armed_twin.fget_fail_count == 2


@pytest.mark.asyncio
async def test_cooldown_armed_at_max_retries(gateway: MeshGateway, armed_twin: Any) -> None:
    """After FGET_MAX_RETRIES consecutive failures, fget_on_cooldown() returns True."""
    for _ in range(FGET_MAX_RETRIES):
        await gateway.poll_node(armed_twin, full_get=True)
    assert armed_twin.fget_on_cooldown() is True
    assert armed_twin.fget_cooldown_until_monotonic > 0.0
    assert armed_twin.fget_unresponsive_logged is True


@pytest.mark.asyncio
async def test_exactly_one_error_store_record_on_max_retries(gateway: MeshGateway, armed_twin: Any) -> None:
    """Exactly one fget_not_responding record is added to ErrorStore at threshold."""
    init_error_store(capacity=20)
    store = get_error_store()
    assert store is not None

    for _ in range(FGET_MAX_RETRIES):
        await gateway.poll_node(armed_twin, full_get=True)

    records = [r for r in store.get_recent(limit=100) if r["error_code"] == "fget_not_responding"]
    assert len(records) == 1
    assert records[0]["component"] == "mesh.poll"
    assert records[0]["severity"] == "MEDIUM"
    assert armed_twin.mac in records[0]["message"]


@pytest.mark.asyncio
async def test_no_second_record_when_latch_set(gateway: MeshGateway, armed_twin: Any) -> None:
    """Further failures after latch is set do NOT emit additional records."""
    init_error_store(capacity=20)
    store = get_error_store()
    assert store is not None

    # Arm the cooldown
    for _ in range(FGET_MAX_RETRIES):
        await gateway.poll_node(armed_twin, full_get=True)

    count_after_arm = len([r for r in store.get_recent(limit=100) if r["error_code"] == "fget_not_responding"])
    assert count_after_arm == 1

    # More failures with latch already set → no new records
    for _ in range(3):
        await gateway.poll_node(armed_twin, full_get=True)

    count_after_extra = len([r for r in store.get_recent(limit=100) if r["error_code"] == "fget_not_responding"])
    assert count_after_extra == 1, "latch should prevent duplicate records"


@pytest.mark.asyncio
async def test_verb_is_get_while_on_cooldown(gateway: MeshGateway, armed_twin: Any, mock_rpc: Any) -> None:
    """While on cooldown, poll_all_once passes full_get=False → verb is 'get'."""
    # Register the node so poll_all_once finds it
    gateway.registered_nodes[armed_twin.mac] = armed_twin

    # Arm the cooldown by failing MAX_RETRIES times
    for _ in range(FGET_MAX_RETRIES):
        await gateway.poll_node(armed_twin, full_get=True)

    assert armed_twin.fget_on_cooldown() is True

    # Switch mock_rpc to succeed (return empty dict) so we can inspect the call
    mock_rpc.send_rpc_with_timeout = AsyncMock(return_value={})
    mock_rpc.send_rpc_with_timeout.reset_mock()

    # poll_all_once computes: full_get = needs_full_read AND NOT fget_on_cooldown()
    # Since we are on cooldown → full_get=False → verb = "get"
    await gateway.poll_all_once()

    assert mock_rpc.send_rpc_with_timeout.await_count == 1
    _uri, verb, _args = mock_rpc.send_rpc_with_timeout.await_args[0]
    assert verb == "get", f"expected 'get' while on cooldown, got '{verb}'"


@pytest.mark.asyncio
async def test_cooldown_suppresses_fget_during_reclassification(
    gateway: MeshGateway, armed_twin: Any, mock_rpc: Any
) -> None:
    """While on cooldown, even if the domain ``Node`` has
    ``needs_full_get=True`` (set by re-registration's ``mark_for_reclassification``),
    the call-site verb decision must suppress fget.

    ``needs_full_get`` is folded into the call-site expression under the
    ``fget_on_cooldown()`` gate, and nothing in ``poll_node`` reinstates
    ``full_get=True`` after that decision, so a sick re-registering node is
    not hammered with fgets it cannot answer.
    """
    # Register the node so poll_all_once finds it
    gateway.registered_nodes[armed_twin.mac] = armed_twin

    # Arm the domain side: a Node with needs_full_get=True (reclassification armed)
    domain_node = MagicMock()
    domain_node.is_expected_down = MagicMock(return_value=False)
    domain_node.is_poll_suppressed = MagicMock(return_value=False)
    domain_node.expected_down_status = MagicMock(return_value=None)
    domain_node.needs_full_get = True

    node_registry = MagicMock()
    node_registry.get = MagicMock(return_value=domain_node)
    gateway._node_registry = node_registry

    # Arm the transport-side cooldown by failing MAX_RETRIES fgets
    for _ in range(FGET_MAX_RETRIES):
        await gateway.poll_node(armed_twin, full_get=True)

    assert armed_twin.fget_on_cooldown() is True
    assert armed_twin.needs_full_read is True
    assert domain_node.needs_full_get is True  # still set — only clears on a successful merge

    # Switch mock_rpc to succeed so we can inspect the chosen verb
    mock_rpc.send_rpc_with_timeout = AsyncMock(return_value={})
    mock_rpc.send_rpc_with_timeout.reset_mock()

    # poll_all_once with: needs_full_read=True AND needs_full_get=True AND on cooldown.
    # The cooldown gate must win — verb must be "get", not "fget".
    await gateway.poll_all_once()

    assert mock_rpc.send_rpc_with_timeout.await_count == 1
    _uri, verb, _args = mock_rpc.send_rpc_with_timeout.await_args[0]
    assert verb == "get", (
        f"expected 'get' while on cooldown (regression: needs_full_get must not "
        f"bypass the cooldown gate at the call site); got '{verb}'"
    )
