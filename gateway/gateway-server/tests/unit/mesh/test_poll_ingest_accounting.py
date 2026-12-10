# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: ingest failures are counted apart from transport failures.

A poll has two halves that can fail independently. The radio half — did the
node answer? — is what `failed_polls` and the offline threshold measure. The
ingest half — did the answer become state? — needs accounting of its own:
because `record_successful_response()` runs the moment the RPC returns, an
ingest failure can never reach the offline threshold, since the counter is
reset to zero on the next poll before it gets there.

Without it a node could sit *online* indefinitely while nothing it sent
was ever ingested. These tests pin the separation: a failure after the node
answered bumps an ingest counter and leaves the connectivity counter alone,
and a later good poll clears it.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.infrastructure.errors.error_store import ErrorStore
from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.unit

_MAC = "AA:BB:CC:DD:EE:FF:00:11"
_WIRE = {1: {4: 42}}  # node.uptime — decodes cleanly; the failure is injected downstream


def _real_twin(mac: str = _MAC) -> TransportNodeProxy:
    """A real proxy (not a mock) so the counters under test are the real ones."""
    sync = MagicMock()
    sync.get_pending_desired_data.return_value = {}
    twin = TransportNodeProxy(mac, "coap://[fd12::1]:5683", sync)
    twin.is_detached = True
    return twin


def _make_gateway(response: object):
    from src.mesh.gateway import MeshGateway

    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(return_value=response)
    monitor = MagicMock()
    monitor.on_stuck_errno.return_value = None
    monitor.on_successful_poll = MagicMock()
    return MeshGateway(rpc=rpc, udp_rpc=MagicMock(), node_stuck_monitor=monitor)


def _ingest_error_records(store: ErrorStore) -> list[dict]:
    return [r for r in store.get_recent(limit=100) if r["error_code"] == "poll_ingest_error"]


@pytest.mark.asyncio
async def test_ingest_failure_does_not_count_as_a_failed_poll() -> None:
    """The node answered. Whatever went wrong afterwards is not a transport fault."""
    gw = _make_gateway(_WIRE)
    twin = _real_twin()
    gw.registered_nodes[twin.mac] = twin
    store = ErrorStore()

    with (
        patch("src.mesh.gateway.get_error_store", return_value=store),
        patch.object(gw, "_prior_feature_data", return_value=None),
        patch.object(gw, "_notify_update_observers", side_effect=RuntimeError("ingest blew up")),
        patch.object(gw, "_notify_status_change"),
    ):
        await gw.poll_node(twin)

    assert twin.failed_polls == 0, "an ingest failure must not push the node toward OFFLINE"
    assert twin.consecutive_ingest_failures == 1
    assert twin.last_ingest_failure_reason is not None
    assert "RuntimeError" in twin.last_ingest_failure_reason
    assert twin.last_ingest_failure_at is not None

    records = _ingest_error_records(store)
    assert len(records) == 1
    assert records[0]["component"] == "mesh.poll"
    assert records[0]["context"]["node"] == twin.mac
    assert records[0]["context"]["exc_type"] == "RuntimeError"
    assert records[0]["message"] == "ingest blew up"


@pytest.mark.asyncio
async def test_repeated_ingest_failures_accumulate_but_records_are_throttled() -> None:
    gw = _make_gateway(_WIRE)
    twin = _real_twin()
    gw.registered_nodes[twin.mac] = twin
    store = ErrorStore()

    with (
        patch("src.mesh.gateway.get_error_store", return_value=store),
        patch.object(gw, "_prior_feature_data", return_value=None),
        patch.object(gw, "_notify_update_observers", side_effect=RuntimeError("ingest blew up")),
        patch.object(gw, "_notify_status_change"),
    ):
        for _ in range(4):
            await gw.poll_node(twin)

    # The counter is the state — it climbs with every failure …
    assert twin.consecutive_ingest_failures == 4
    assert twin.failed_polls == 0
    # … while the ErrorStore keeps one record per window, so a node failing
    # every 55 s forever cannot evict every other component's records.
    assert len(_ingest_error_records(store)) == 1


@pytest.mark.asyncio
async def test_successful_ingest_clears_the_counter_and_stamps_the_time() -> None:
    gw = _make_gateway(_WIRE)
    twin = _real_twin()
    gw.registered_nodes[twin.mac] = twin
    store = ErrorStore()

    with (
        patch("src.mesh.gateway.get_error_store", return_value=store),
        patch.object(gw, "_prior_feature_data", return_value=None),
        patch.object(gw, "_notify_status_change"),
    ):
        with patch.object(gw, "_notify_update_observers", side_effect=RuntimeError("ingest blew up")):
            await gw.poll_node(twin)
        assert twin.consecutive_ingest_failures == 1
        assert twin.last_ingested_at is None

        gw.set_poll_ingest(MagicMock())
        await gw.poll_node(twin)

    assert twin.consecutive_ingest_failures == 0
    assert twin.last_ingested_at is not None
    assert twin.last_ingest_failure_reason is not None, "the last failure stays readable after recovery"


@pytest.mark.asyncio
async def test_transport_failure_still_counts_as_a_failed_poll() -> None:
    """The other half of the split: a node that never answered is still a miss."""
    gw = _make_gateway(_WIRE)
    gw.rpc.send_rpc_with_timeout = AsyncMock(side_effect=OSError("no route to host"))
    twin = _real_twin()
    gw.registered_nodes[twin.mac] = twin
    store = ErrorStore()

    with (
        patch("src.mesh.gateway.get_error_store", return_value=store),
        patch.object(gw, "_prior_feature_data", return_value=None),
        patch.object(gw, "_notify_update_observers"),
        patch.object(gw, "_notify_status_change"),
    ):
        await gw.poll_node(twin)

    assert twin.failed_polls == 1
    assert twin.consecutive_ingest_failures == 0
    assert _ingest_error_records(store) == []
