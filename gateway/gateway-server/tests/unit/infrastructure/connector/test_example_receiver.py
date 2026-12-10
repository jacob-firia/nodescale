# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The example receiver in the connector's docs accepts what the gateway's transport sends.

The gateway's own transport posts the committed example batch to the docs' receiver on the
loopback: each event is printed once, a resent batch prints nothing, and a wrong token or an
unknown schema is refused.
"""

from __future__ import annotations

import importlib.util
import io
import json
import threading
from http.server import HTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from src.infrastructure.connector.http_transport import HttpTransport

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

_FRAMEWORK = Path(__file__).resolve().parents[6]
_RECEIVER = _FRAMEWORK / "docs" / "connector" / "receiver.py"
_BATCH = Path(__file__).resolve().parents[2] / "core" / "connector" / "vectors" / "alarm-lifecycle.json"
_TOKEN = "receiver-token-0f3c"  # noqa: S105 -- a test value


@pytest.fixture
async def receiver() -> AsyncIterator[tuple[str, io.StringIO]]:
    spec = importlib.util.spec_from_file_location("connector_example_receiver", _RECEIVER)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out = io.StringIO()
    server = HTTPServer(("127.0.0.1", 0), module.handler(_TOKEN, out))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/in", out
    finally:
        server.shutdown()
        server.server_close()


def _printed(out: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in out.getvalue().splitlines()]


async def test_it_prints_each_event_once_and_refuses_a_stranger(receiver: tuple[str, io.StringIO]) -> None:
    url, out = receiver
    batch = json.loads(_BATCH.read_text())
    body = json.dumps(batch).encode()
    transport = HttpTransport(user_agent="test")
    try:
        assert (await transport.post(url, _TOKEN, body)).status == 200
        assert (await transport.post(url, _TOKEN, body)).status == 200
        assert (await transport.post(url, "not-the-token", body)).status == 401
        other = json.dumps({**batch, "schema": "nodescale.connector/0"}).encode()
        assert (await transport.post(url, _TOKEN, other)).status == 422
    finally:
        await transport.aclose()

    printed = _printed(out)
    assert [p["seq"] for p in printed] == [e["seq"] for e in batch["events"]]
    assert {p["gateway"] for p in printed} == {batch["gateway"]["id"]}
    assert [p["data"]["transition"] for p in printed] == [e["data"]["transition"] for e in batch["events"]]
