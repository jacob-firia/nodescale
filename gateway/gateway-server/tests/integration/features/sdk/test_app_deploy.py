# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``nodescale app deploy`` against the gateway itself, with login on: who may upload and roll out.

The SDK's client (``firmware/python/sdk/src/nodescale_sdk/deploy.py``) runs unchanged against
the reference application booted on the E2E harness on its ``learned_app`` fleet (whose node
runs an application bundle), with the real firmware library and the harness's users file (one owner,
one operator, one viewer). The client's requests reach the app through ASGI instead of a socket:
its transport hands each request to an HTTP client of the harness's app, which keeps no cookies
of its own, so the session the client sends is the one it took from the login. The operator
uploads, a second upload of the same bundle asks for --overwrite, and the owner replaces it with
--overwrite. The operator rolls out what is in the library to the node. The viewer can do neither.
Each refusal is the gateway's, said in the client's words.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import AUTH_PASSWORD, E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

FRAMEWORK_DIR = Path(__file__).resolve().parents[6]
SDK_SRC = FRAMEWORK_DIR / "firmware" / "python" / "sdk" / "src"
ENVSENSOR = FRAMEWORK_DIR / "packs" / "demo" / "apps" / "envsensor"
GATEWAY = "https://gateway.test"
#: The learned_app fleet's node that runs an application bundle.
APP_NODE = "node-tst_node-1"


def _sdk() -> tuple[Any, Any]:
    if str(SDK_SRC) not in sys.path:
        sys.path.insert(0, str(SDK_SRC))
    from nodescale_sdk import cli, deploy

    return cli, deploy


@pytest.fixture
async def demo_harness() -> AsyncIterator[E2EHarness]:
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(
            scenario="learned_app", auth=True, real_firmware_library=True, app_factory=src.composition.demo.create_app
        )
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


@pytest.fixture
def bundle(tmp_path: Path) -> str:
    cli, _ = _sdk()
    app = tmp_path / "apps" / "envsensor"
    shutil.copytree(ENVSENSOR, app)
    assert cli.main(["app", "build", str(app), "--out", str(tmp_path)]) == 0
    return str(tmp_path / "envsensor-0.1.0.fpk")


def _transport(harness: E2EHarness, loop: asyncio.AbstractEventLoop) -> Any:
    _, deploys = _sdk()
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=harness.app), base_url=GATEWAY)

    def send(method: str, url: str, headers: dict[str, str], body: bytes | None) -> Any:
        async def go() -> httpx.Response:
            client.cookies.clear()  # the client sends its own session, or none
            return await client.request(method, url, headers=headers, content=body)

        reply = asyncio.run_coroutine_threadsafe(go(), loop).result(timeout=60)
        found: dict[str, list[str]] = {}
        for name, value in reply.headers.multi_items():
            found.setdefault(name.lower(), []).append(value)
        return deploys.Reply(reply.status_code, found, reply.content)

    send.client = client  # type: ignore[attr-defined]
    return send


async def _deploy(harness: E2EHarness, bundle: str, user: str, **kw: Any) -> str:
    """Run the client in a thread, as its command would; its output, or the refusal it raised."""
    import io

    _, deploys = _sdk()
    transport = _transport(harness, asyncio.get_running_loop())
    out = io.StringIO()
    os.environ["NODESCALE_PASSWORD"] = AUTH_PASSWORD
    try:
        await asyncio.to_thread(
            deploys.deploy, bundle, GATEWAY, _sdk()[0].bundle_tool(), user=user, transport=transport, out=out, **kw
        )
    except deploys.DeployError as e:
        return f"refused: {e}"
    finally:
        os.environ.pop("NODESCALE_PASSWORD", None)
        await transport.client.aclose()
    return out.getvalue()


async def _a_node(harness: E2EHarness) -> str:
    """The ``learned_app`` fleet's node, which reports the app feature set, once the gateway knows it."""
    await harness.login("admin")
    await harness.advertise()
    await harness.poll()
    reply = await harness.client.get(f"/api/v1/nodes/{APP_NODE}")
    assert reply.status_code == 200, reply.text
    return APP_NODE


async def test_an_operator_or_owner_uploads_and_rolls_out_and_a_viewer_does_neither(
    demo_harness: E2EHarness, bundle: str
) -> None:
    harness = demo_harness
    node = await _a_node(harness)

    viewer = await _deploy(harness, bundle, "viewer")
    assert viewer.startswith("refused: upload refused: ")
    assert "Uploading needs an operator or an owner" in viewer

    operator = await _deploy(harness, bundle, "operator")
    assert f"logged in to {GATEWAY} as operator (operator)" in operator
    assert "uploaded envsensor-0.1.0.fpk: envsensor@0.1.0" in operator
    library = await harness.client.get("/api/v1/firmware/available")
    assert {(i["processor"], i["version"]) for i in library.json()["data"]["firmware"]} >= {("app", "envsensor@0.1.0")}

    again = await _deploy(harness, bundle, "admin")
    assert "already exists" in again
    assert "Pass --overwrite" in again

    owner = await _deploy(harness, bundle, "admin", overwrite=True)
    assert f"logged in to {GATEWAY} as admin (owner)" in owner
    assert "uploaded envsensor-0.1.0.fpk: envsensor@0.1.0" in owner

    viewer_rollout = await _deploy(harness, bundle, "viewer", nodes=[node], skip_upload=True)
    assert viewer_rollout.startswith("refused: rollout refused: ")
    assert "needs an operator or an owner" in viewer_rollout

    rolled = await _deploy(harness, bundle, "operator", nodes=[node], skip_upload=True)
    assert "envsensor@0.1.0 is in the library" in rolled
    rollout_id = rolled.split("rollout ", 1)[1].split(":", 1)[0]
    record = await harness.client.get(f"/api/v1/firmware/rollouts/{rollout_id}")
    assert record.status_code == 200, record.text
    assert node in record.text
    assert "envsensor@0.1.0" in record.text
