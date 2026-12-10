# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The MockNet control server runs inside gateway-server's own event loop.

It must leave SIGTERM and SIGINT to the host server: uvicorn's handlers
replace whatever the loop had, so an embedded server that installs its own
turns a stop signal into "stop the control server" and the gateway keeps
running.
"""

import asyncio
import signal

import pytest
import uvicorn

from src.simulation.mock.network import embedded_uvicorn_server

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_embedded_server_keeps_the_hosts_signal_handlers() -> None:
    loop = asyncio.get_running_loop()
    host_stopped: list[signal.Signals] = []

    def host_handler(sig: signal.Signals) -> None:
        host_stopped.append(sig)

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, host_handler, sig)
    try:
        server = embedded_uvicorn_server(uvicorn.Config(app=lambda *_: None, port=0))
        server.install_signal_handlers()

        signal.raise_signal(signal.SIGTERM)
        await asyncio.sleep(0.05)

        assert host_stopped == [signal.SIGTERM]
        assert not server.should_exit
    finally:
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(sig)


@pytest.mark.asyncio
async def test_stopping_the_embedded_server_ends_its_lifespan() -> None:
    """Cancelling serve() strands the lifespan task waiting for a shutdown
    message; the loop cancels it at exit and uvicorn logs a failed shutdown
    with a traceback. A clean stop delivers the shutdown message instead.
    """
    from contextlib import asynccontextmanager

    from starlette.applications import Starlette

    from src.simulation.mock.network import stop_embedded_server

    events: list[str] = []

    @asynccontextmanager
    async def lifespan(_app: Starlette):  # type: ignore[no-untyped-def]
        events.append("started")
        yield
        events.append("stopped")

    config = uvicorn.Config(Starlette(lifespan=lifespan), host="127.0.0.1", port=0, lifespan="on", log_level="error")
    server = embedded_uvicorn_server(config)
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)

    await stop_embedded_server(server, task)

    assert task.done()
    assert events == ["started", "stopped"]
