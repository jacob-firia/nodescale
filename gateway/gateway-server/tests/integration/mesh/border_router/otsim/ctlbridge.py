# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Expose ot-daemon's control socket on TCP, inside the simulation container.

    ctlbridge.py <port>

The daemon listens on a UNIX socket in the container. A UNIX socket does not
cross Docker Desktop's VM boundary, so the host test reaches the daemon
through this: each TCP connection is paired with its own connection to the
daemon's socket, bytes copied both ways, unchanged. The gateway's control
client therefore speaks to the real daemon exactly as it would through the
shared socket volume; only the transport differs.

Runs under the container's Python with the standard library only.
"""

from __future__ import annotations

import asyncio
import sys

SOCKET = "/run/openthread/openthread-wpan0.sock"


async def _copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(4096):
            writer.write(data)
            await writer.drain()
    except ConnectionError:
        pass
    finally:
        writer.close()


async def _serve(client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter) -> None:
    try:
        daemon_reader, daemon_writer = await asyncio.open_unix_connection(SOCKET)
    except OSError:
        client_writer.close()
        return
    await asyncio.gather(_copy(client_reader, daemon_writer), _copy(daemon_reader, client_writer))


async def main(port: int) -> None:
    server = await asyncio.start_server(_serve, "0.0.0.0", port)  # noqa: S104 - container-internal, published to host loopback only
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1])))
