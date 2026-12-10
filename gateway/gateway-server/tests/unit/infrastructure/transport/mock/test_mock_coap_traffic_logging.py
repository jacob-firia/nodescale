# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mock CoAP traffic-logger parity tests.

The ``MockCoAPRPC`` fixture must mirror the real ``CoAPRPC.send_rpc``
observability behavior: every RPC routed through it has to append a ``req``
event (pre-call) and either a ``resp`` / ``timeout`` / ``error`` event (post-
call) to the attached ``CoAPTrafficLogger``. If the mock silently bypasses
this, the Observability → Traffic Logs page on a mock-mesh dev gateway sees
only the ``cmd_sent`` / ``cmd_ack`` events emitted by
``track_poll_performance`` — the ``code`` and ``payload_size`` columns end
up empty, even though they would populate on real hardware.

Pins the ``@log_coap_rpc`` decorator on ``MockCoAPRPC.send_rpc``.
"""

from collections.abc import Generator
from typing import Any

import pytest

from src.mesh.traffic_logger import CoAPTrafficLogger
from src.simulation.mock.mesh_bus import InMemoryMeshBus, MockCoAPRPC


@pytest.fixture(autouse=True)
def reset_bus() -> Generator[Any, None, None]:
    """Reset the singleton bus so each test starts with a clean endpoint table."""
    InMemoryMeshBus.reset()
    yield
    InMemoryMeshBus.reset()


async def _get_returning(value: Any, _request: Any = None, _args: Any = None) -> Any:
    """RPC handler stand-in: returns ``value`` regardless of inputs.

    The mock's ``_MockRpcResource.render_post`` awaits the handler with
    ``(request, args)``, so this signature mirrors that contract.
    """
    return value


def _handler_for(value: Any) -> Any:
    """Build an async handler that always returns ``value``."""

    async def _h(request: Any, args: Any) -> Any:
        return await _get_returning(value, request, args)

    return _h


@pytest.mark.asyncio
async def test_send_rpc_logs_req_and_resp_events() -> None:
    """A successful RPC through the mock must produce req + resp events."""
    server = await MockCoAPRPC.create_server(bind=("::1", 5700))
    server.register_handler("get", _handler_for({"1": {"4": 42}}))

    # Client with a traffic logger attached, same wiring as the real path.
    client = await MockCoAPRPC.create_client()
    traffic_logger = CoAPTrafficLogger(maxlen=100)
    client.traffic_logger = traffic_logger

    result = await client.send_rpc("coap://[::1]:5700", "get", [])
    assert result == {"1": {"4": 42}}

    entries, total, _ = traffic_logger.get_entries(order="asc")
    assert total == 2, f"Expected 2 events (req + resp), got {total}: {entries}"

    req, resp = entries
    assert req["type"] == "req"
    assert req["uri"] == "coap://[::1]:5700"
    assert req["func"] == "get"

    assert resp["type"] == "resp"
    assert resp["uri"] == "coap://[::1]:5700"
    assert resp["func"] == "get"
    # Both the Code column ("CONTENT"/"NO_CONTENT") and the Payload column
    # (bytes) on Traffic Logs are driven by these two fields. Asserting on
    # their presence keeps those columns filled.
    assert resp["code"] == "CONTENT"
    assert isinstance(resp["payload_size"], int)
    assert resp["payload_size"] > 0
    assert isinstance(resp["latency_ms"], int | float)


@pytest.mark.asyncio
async def test_send_rpc_with_timeout_also_logs_req_and_resp() -> None:
    """The production poll path goes via send_rpc_with_timeout — it must log too."""
    server = await MockCoAPRPC.create_server(bind=("::1", 5701))
    server.register_handler("get", _handler_for({"1": {"4": 99}}))

    client = await MockCoAPRPC.create_client()
    traffic_logger = CoAPTrafficLogger(maxlen=100)
    client.traffic_logger = traffic_logger

    result = await client.send_rpc_with_timeout("coap://[::1]:5701", "get", [], timeout=2.0)
    assert result == {"1": {"4": 99}}

    entries, _total, _has_more = traffic_logger.get_entries(order="asc")
    types = [e["type"] for e in entries]
    assert types == ["req", "resp"], f"Expected ['req', 'resp'], got {types}"
    assert entries[1]["code"] == "CONTENT"
    assert entries[1]["payload_size"] > 0


@pytest.mark.asyncio
async def test_send_rpc_logs_resp_with_no_content_when_handler_returns_none() -> None:
    """Handler returning None should still produce a resp event with code=NO_CONTENT."""
    server = await MockCoAPRPC.create_server(bind=("::1", 5702))
    server.register_handler("get", _handler_for(None))

    client = await MockCoAPRPC.create_client()
    traffic_logger = CoAPTrafficLogger(maxlen=100)
    client.traffic_logger = traffic_logger

    result = await client.send_rpc("coap://[::1]:5702", "get", [])
    assert result is None

    entries, _total, _has_more = traffic_logger.get_entries(order="asc")
    resp = entries[1]
    assert resp["type"] == "resp"
    assert resp["code"] == "NO_CONTENT"
    assert resp["payload_size"] == 0
