# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests: poll_node records ONE structured ErrorStore event per
ONLINE→OFFLINE transition, so a fleet outage is queryable instead of
buried in a one-line log.

Gating is the load-bearing detail: the record fires on the *transition*, not on
every failed poll, so a fleet-wide outage (N nodes x every cycle) cannot churn
the bounded ErrorStore ring buffer. Two causes are covered:
- a poll timeout that drives the node OFFLINE → ``node_offline_timeout``
- a ``ConRetransmitsExceeded`` (the lost-ACK signature; no stuck errno) →
  ``node_offline_error`` carrying the exception type. The stuck-errno branches
  already emit their own records, so this only handles the non-stuck cause.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import aiocoap.error
import pytest

from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.infrastructure.errors.error_store import get_error_store, init_error_store
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.integration


def _gateway(failure: BaseException) -> MeshGateway:
    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=failure)
    udp = MagicMock()
    udp.register_handler = MagicMock()
    # max_failed_polls=1 → the node transitions OFFLINE on the first failure,
    # so we can assert the transition-gated record fires exactly once.
    return MeshGateway(rpc=rpc, udp_rpc=udp, mesh_config={"rpc_timeout": 1.0, "max_failed_polls": 1})


def _online_twin(mac: str) -> TransportNodeProxy:
    sync_manager = CommandsManager().create_mesh_sync_manager(mac, MagicMock(status=ConnectionStatus.ONLINE))
    twin = TransportNodeProxy(node_mac=mac, node_uri="coap://[fe80::1]:5683", sync_manager=sync_manager)
    twin.status = ConnectionStatus.ONLINE
    return twin


@pytest.mark.asyncio
async def test_timeout_offline_records_one_node_offline_timeout() -> None:
    init_error_store(capacity=50)
    store = get_error_store()
    assert store is not None
    gateway = _gateway(TimeoutError())
    twin = _online_twin("AA:BB:CC:DD:EE:01")

    # Three polls; the node transitions OFFLINE on the first.
    for _ in range(3):
        await gateway.poll_node(twin)

    assert twin.status == ConnectionStatus.OFFLINE
    records = [r for r in store.get_recent(limit=100) if r["error_code"] == "node_offline_timeout"]
    assert len(records) == 1, "exactly one record per offline episode (gated on the transition)"
    rec = records[0]
    assert rec["component"] == "mesh.poll"
    assert rec["severity"] == "MEDIUM"
    assert rec["context"]["node"] == twin.mac
    assert rec["context"]["verb"] == "get"
    assert rec["context"]["consecutive"] >= 1


@pytest.mark.asyncio
async def test_con_retransmits_offline_records_one_node_offline_error() -> None:
    init_error_store(capacity=50)
    store = get_error_store()
    assert store is not None
    # ConRetransmitsExceeded is aiocoap's TimeoutError (not builtin) so it lands
    # in poll_node's generic except; it has no OSError cause, so stuck_errno is
    # None and the non-stuck record fires.
    gateway = _gateway(aiocoap.error.ConRetransmitsExceeded())
    twin = _online_twin("AA:BB:CC:DD:EE:02")

    for _ in range(3):
        await gateway.poll_node(twin)

    assert twin.status == ConnectionStatus.OFFLINE
    records = [r for r in store.get_recent(limit=100) if r["error_code"] == "node_offline_error"]
    assert len(records) == 1
    rec = records[0]
    assert rec["component"] == "mesh.poll"
    assert rec["severity"] == "MEDIUM"
    assert rec["context"]["node"] == twin.mac
    assert rec["context"]["verb"] == "get"
    assert rec["context"]["exc_type"] == "ConRetransmitsExceeded"
    assert rec["traceback"], "record_exception should capture the traceback for the lost-ACK cause"
