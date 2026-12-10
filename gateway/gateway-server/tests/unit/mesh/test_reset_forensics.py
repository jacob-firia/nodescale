# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: pre-reset forensics capture and reset-history schema compatibility.

Every context reset must carry a symptom snapshot taken BEFORE the reset
destroys the evidence (queue depth, failure mix, stall age, wedge state) —
otherwise the recovery action launders its own root cause. Also pins that a
completed reset does NOT fabricate a node-success timestamp: stall_age keeps
measuring since the last real node response.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.gateway.use_cases.schemas.gateway_schemas import CoapResetEvent
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway

pytestmark = pytest.mark.unit


def _gateway() -> MeshGateway:
    rpc = MagicMock()
    rpc.restart_context = AsyncMock()
    return MeshGateway(rpc=rpc, udp_rpc=MagicMock())


def _twin(mac: str, status: ConnectionStatus) -> MagicMock:
    twin = MagicMock()
    twin.mac = mac
    twin.status = status
    return twin


@pytest.mark.asyncio
async def test_reset_records_forensics_before_restart():
    from src.core.shared.clock import epoch
    from src.infrastructure.errors.error_store import init_error_store

    store = init_error_store(capacity=20)
    gw = _gateway()
    gw.registered_nodes = {
        "a": _twin("a", ConnectionStatus.ONLINE),
        "b": _twin("b", ConnectionStatus.OFFLINE),
    }
    gw._poll_failure_log.append({"ts": epoch(), "node": "a", "reason": "timeout"})
    gw._poll_failure_log.append(
        {"ts": epoch(), "node": "b", "reason": "stuck_transport", "errno": 111, "errno_symbol": "ECONNREFUSED"}
    )
    gw._poll_failure_log.append({"ts": epoch() - 600, "node": "a", "reason": "timeout"})  # outside 120s window
    gw._recvq_read_fn = lambda: 42000
    gw.set_tx_wedge_probe(lambda: True)

    await gw._perform_context_reset("recvq_stall")

    started = [e for e in gw._context_reset_log if e["type"] == "started"]
    assert len(started) == 1
    forensics = started[0]["forensics"]
    assert forensics["recvq_bytes"] == 42000
    assert forensics["poll_failures_120s"] == {"timeout": 1, "ECONNREFUSED": 1}
    assert forensics["online_nodes"] == 1
    assert forensics["registered_nodes"] == 2
    assert forensics["tx_wedge_active"] is True
    assert "stall_age_s" in forensics

    records = [r for r in store.get_recent(limit=20) if r["error_code"] == "context_reset_started"]
    assert len(records) == 1
    assert records[0]["context"]["recvq_bytes"] == 42000


@pytest.mark.asyncio
async def test_reset_history_entries_fit_rest_schema():
    """Every ring entry (started/completed/failed) constructs a CoapResetEvent."""
    gw = _gateway()
    await gw._perform_context_reset("recvq_stall")

    failing = _gateway()
    failing.rpc.restart_context = AsyncMock(side_effect=OSError("bind failed"))
    await failing._perform_context_reset("recvq_stall")

    entries = list(gw._context_reset_log) + list(failing._context_reset_log)
    types = {e["type"] for e in entries}
    assert {"started", "completed", "failed"} <= types
    for entry in entries:
        CoapResetEvent(**entry)  # must not raise


@pytest.mark.asyncio
async def test_completed_reset_does_not_fabricate_node_success():
    gw = _gateway()
    before_monotonic = gw._last_any_node_success_monotonic

    await gw._perform_context_reset("recvq_stall")

    assert gw.context_reset_count == 1
    assert gw._last_any_node_success_monotonic == before_monotonic


@pytest.mark.asyncio
async def test_forensics_failure_never_blocks_the_reset():
    gw = _gateway()
    gw._recvq_read_fn = MagicMock(side_effect=RuntimeError("proc exploded"))

    await gw._perform_context_reset("recvq_stall")

    assert gw.context_reset_count == 1
    started = [e for e in gw._context_reset_log if e["type"] == "started"]
    assert started[0]["forensics"] == {}
