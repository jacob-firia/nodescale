# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The outbound connector against a real receiver: every event once, in order, across an outage.

Boots the reference application on the E2E harness with its ``demo_default`` fleet, where
``tst_node-7`` is an environmental sensor parked above its high-temperature threshold, and a
plain HTTP receiver on the loopback. An owner turns the connector on through the settings route;
the node's alarm is raised on the first poll. Then the receiver goes away, the alarm clears and
is acknowledged while it is down, and the receiver comes back. The receiver must hold the raise,
the clear and the acknowledgement, each once and in that order, behind the open-alarms snapshot,
with every event's ``seq`` one above the last and the bearer token on every request. The
settings route never answers with the token.
"""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any

import pytest

from src.core.connector.payload import ConnectorBatch
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

TOKEN = "receiver-token-5d41402abc4b"  # noqa: S105 -- a test value
ALARM_NODE = "tst_node-7"


class Receiver:
    """A loopback HTTP receiver that records each batch and the Authorization header it came with."""

    def __init__(self) -> None:
        self.batches: list[dict[str, Any]] = []
        self.auth: list[str | None] = []
        self.port = 0
        self._server: ThreadingHTTPServer | None = None

    def start(self) -> None:
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 -- the http.server hook name
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                receiver.batches.append(json.loads(body))
                receiver.auth.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def events(self) -> list[dict[str, Any]]:
        return [e for batch in self.batches for e in batch["events"]]

    def alarm_transitions(self) -> list[str]:
        """The node's high-temperature alarm (envsns bit 0), transition by transition."""
        return [
            e["data"]["transition"]
            for e in self.events()
            if e["kind"] == "alarm"
            and (e["data"]["alarm"]["feature_set"], e["data"]["alarm"]["alarm_id"]) == ("envsns", 0)
        ]


async def _until(check: Any, timeout: float, what: str) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not check():
        if loop.time() > deadline:
            pytest.fail(f"timed out after {timeout:.0f} s waiting for {what}")
        await asyncio.sleep(0.2)


@pytest.fixture
async def demo_harness(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[E2EHarness]:
    """The reference application on the harness (its composition imported here, not at collection)."""
    import src.composition.demo

    monkeypatch.setenv("CONNECTOR_ALLOW_HTTP", "true")
    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def test_every_event_arrives_once_and_in_order_across_an_outage(demo_harness: E2EHarness) -> None:
    harness = demo_harness
    receiver = Receiver()
    receiver.start()
    try:
        resp = await harness.client.put(
            "/api/v1/connector/settings",
            json={
                "enabled": True,
                "url": f"http://127.0.0.1:{receiver.port}/in",
                "token": TOKEN,
                "heartbeat_interval_s": 10,
            },
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"] == {
            "enabled": True,
            "url": f"http://127.0.0.1:{receiver.port}/in",
            "token_set": True,
            "heartbeat_interval_s": 10,
        }
        assert TOKEN not in resp.text

        await harness.advertise()
        await harness.poll()
        await harness.poll()
        await _until(lambda: "raise" in receiver.alarm_transitions(), 20, "the alarm's raise")

        # The receiver goes away; the alarm clears and is acknowledged while it is down.
        receiver.stop()
        harness.node(ALARM_NODE).set_env_reading(air_temp=22.0)
        await harness.poll()
        await harness.poll()
        listing = await harness.client.get("/api/v1/alarms?status=rtn")
        assert listing.status_code == 200, listing.text
        returned = listing.json()["data"]["items"]
        assert returned, "the node's alarm did not return to normal"
        for alarm in returned:
            ack = await harness.client.post(f"/api/v1/alarms/{alarm['id']}/acknowledge")
            assert ack.status_code == 200, ack.text
        await _until(lambda: _status_failing(harness), 30, "the connector to notice the outage")
        status = (await harness.client.get("/api/v1/connector/status")).json()["data"]
        assert status["queued"] >= 2, status
        assert status["last_error"], status
        assert TOKEN not in json.dumps(status)

        # The receiver comes back on the same port.
        receiver.start()
        await _until(lambda: receiver.alarm_transitions()[-1:] == ["ack"], 60, "the queued clear and acknowledgement")
    finally:
        receiver.stop()

    events = receiver.events()
    seqs = [e["seq"] for e in events]
    assert seqs == list(range(seqs[0], seqs[0] + len(seqs))), f"seq not one above the last: {seqs}"
    assert receiver.alarm_transitions() == ["raise", "clear", "ack"]
    assert events[0]["kind"] == "alarm_state"
    assert any(e["kind"] == "heartbeat" for e in events)
    assert set(receiver.auth) == {f"Bearer {TOKEN}"}
    for batch in receiver.batches:
        ConnectorBatch.model_validate(batch)
        assert TOKEN not in json.dumps(batch)

    settings = await harness.client.get("/api/v1/connector/settings")
    assert TOKEN not in settings.text
    assert settings.json()["data"]["token_set"] is True


def _status_failing(harness: E2EHarness) -> bool:
    connector = harness.app.state.connector
    return connector is not None and connector.status()["failing_since"] is not None


async def test_settings_it_cannot_use_are_refused_as_a_problem(demo_harness: E2EHarness) -> None:
    """A refused change is the framework's problem response, and the settings in force stay."""
    before = (await demo_harness.client.get("/api/v1/connector/settings")).json()["data"]
    resp = await demo_harness.client.put(
        "/api/v1/connector/settings", json={"enabled": True, "url": "ftp://receiver.example/in", "token": TOKEN}
    )
    assert resp.status_code == 422, resp.text
    problem = resp.json()
    assert problem["type"] == "urn:problem-type:validation-error"
    assert problem["title"] == "Settings Not Usable"
    assert problem["detail"].startswith("The connector settings were not saved: ")
    assert problem["detail"].endswith("The settings in force are unchanged.")
    assert TOKEN not in resp.text
    assert (await demo_harness.client.get("/api/v1/connector/settings")).json()["data"] == before
