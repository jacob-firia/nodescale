# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""ErrorStore receives records on context reset events.

Every ``_perform_context_reset`` event (started, completed, failed) and every
per-node stuck-transport detection writes to ErrorStore so the
``errors`` / ``error_stats`` / ``error_rate`` diagnostic commands see them.
This integration test asserts the contract end-to-end.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.infrastructure.errors.error_store import (
    get_error_store,
    init_error_store,
)
from src.mesh.gateway import MeshGateway


def _make_gateway() -> MeshGateway:
    """Build a minimal MeshGateway with mock transports.

    The udp_rpc must support ``register_handler`` because ``MeshGateway.__init__``
    wires the registration handler. MagicMock provides that for free.
    """
    rpc = MagicMock()
    rpc.restart_context = AsyncMock()
    udp_rpc = MagicMock()
    return MeshGateway(rpc, udp_rpc)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_successful_reset_records_started_and_completed() -> None:
    """A successful context reset writes both ``context_reset_started`` and
    ``context_reset_completed`` records to ErrorStore."""
    init_error_store(capacity=20)
    store = get_error_store()
    assert store is not None

    gateway = _make_gateway()

    pre_started = sum(1 for r in store.get_recent(limit=100) if r["error_code"] == "context_reset_started")
    pre_completed = sum(1 for r in store.get_recent(limit=100) if r["error_code"] == "context_reset_completed")

    await gateway._perform_context_reset("recvq_stall")

    post_started = sum(1 for r in store.get_recent(limit=100) if r["error_code"] == "context_reset_started")
    post_completed = sum(1 for r in store.get_recent(limit=100) if r["error_code"] == "context_reset_completed")

    assert post_started == pre_started + 1, "started record was not written"
    assert post_completed == pre_completed + 1, "completed record was not written"

    # Severity contract: started=MEDIUM, completed=LOW
    started_record = next(r for r in store.get_recent(limit=100) if r["error_code"] == "context_reset_started")
    completed_record = next(r for r in store.get_recent(limit=100) if r["error_code"] == "context_reset_completed")
    assert started_record["severity"] == "MEDIUM"
    assert completed_record["severity"] == "LOW"
    assert started_record["component"] == "mesh.transport"
    assert completed_record["component"] == "mesh.transport"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_failed_reset_records_failure() -> None:
    """A reset that raises is recorded to ErrorStore with severity HIGH.

    HIGH because the failure means the gateway is in a degraded state — the
    very recovery mechanism didn't recover.
    """
    init_error_store(capacity=20)
    store = get_error_store()
    assert store is not None

    gateway = _make_gateway()
    gateway.rpc.restart_context = AsyncMock(side_effect=RuntimeError("simulated"))

    pre_failed = sum(1 for r in store.get_recent(limit=100) if r["error_code"] == "context_reset_failed")

    await gateway._perform_context_reset("recvq_growth")

    post_failed = sum(1 for r in store.get_recent(limit=100) if r["error_code"] == "context_reset_failed")
    assert post_failed == pre_failed + 1, "failed record was not written"

    failed_record = next(r for r in store.get_recent(limit=100) if r["error_code"] == "context_reset_failed")
    assert failed_record["severity"] == "HIGH"
    assert failed_record["component"] == "mesh.transport"
    # The exception's trigger context should round-trip through record_exception
    assert failed_record["context"].get("trigger") == "recvq_growth"
