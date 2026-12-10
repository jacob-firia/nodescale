# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Docker-socket-proxy RCP log-source adapter.

Streams the wsbrd container's stdout/stderr via the tecnativa
docker-socket-proxy at ``http://localhost:2375``. Implements
``RCPLogSourcePort`` (see ``log_source.py``).

It does not shell out to ``docker logs``: gateway-server runs in a
``python:3.11-slim-trixie`` container with no ``docker`` CLI and no
direct socket access, so shelling out fails. The docker-socket-proxy
is the deliberate, narrowed channel: its configuration
(``deploy/proxy/haproxy.cfg``) allows the logs endpoint for the radio
containers by exact path, and the proxy binds to ``127.0.0.1:2375`` on
the host network so gateway-server can reach it.

The demux and RFC3339Nano-timestamp logic are those of a management
sidecar's Docker client (``stream_logs`` and ``_parse_docker_timestamp_ms``),
adapted from aiohttp/UnixConnector to httpx-over-TCP.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Optional

import httpx

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from src.infrastructure.rcp.log_source import LogLine

log = logging.getLogger(__name__)

# Docker engine API multiplexed-frame header byte values.
_STDIN = 0
_STDOUT = 1
_STDERR = 2

DEFAULT_PROXY_URL = "http://localhost:2375"
DEFAULT_CONTAINER = "wsbrd"


def demux_docker_log_frames(buffer: bytearray) -> list[tuple[int, bytes]]:
    """Parse complete multiplexed log frames from ``buffer``.

    Mutates ``buffer`` in place, removing fully-consumed frames. Returns
    a list of ``(stream_type, payload_bytes)`` tuples — one per complete
    frame. Incomplete trailing frames stay in the buffer until more
    bytes arrive.

    Frame format (Docker engine API, non-TTY containers)::

        ┌─────────────────────────────────────────────────────────┐
        │ byte 0   : stream type (0=stdin, 1=stdout, 2=stderr)    │
        │ bytes 1-3: zero padding                                 │
        │ bytes 4-7: payload length, big-endian uint32            │
        │ bytes 8+ : payload                                      │
        └─────────────────────────────────────────────────────────┘

    If the first byte is not in {0,1,2} the stream is raw (container
    started with tty=true): the entire buffer is emitted as a single
    ``(_STDOUT, payload)`` frame and cleared. wsbrd does not run with
    a TTY (see ``deploy/compose.yml``), but the fallback keeps
    this helper safe against misconfiguration.
    """
    frames: list[tuple[int, bytes]] = []
    while True:
        if len(buffer) == 0:
            break
        stream_type = buffer[0]
        if stream_type not in (_STDIN, _STDOUT, _STDERR):
            # TTY mode: emit raw buffer as stdout and stop demuxing.
            frames.append((_STDOUT, bytes(buffer)))
            buffer.clear()
            break
        if len(buffer) < 8:
            break  # incomplete header — wait for more bytes
        frame_len = int.from_bytes(buffer[4:8], "big")
        if len(buffer) < 8 + frame_len:
            break  # incomplete payload — wait for more bytes
        payload = bytes(buffer[8 : 8 + frame_len])
        del buffer[: 8 + frame_len]
        frames.append((stream_type, payload))
    return frames


def parse_docker_timestamp(s: str) -> Optional[datetime]:
    """Parse Docker's RFC3339Nano log timestamp into a timezone-aware datetime.

    Docker emits e.g. ``2026-05-21T13:44:28.229000000Z`` or
    ``2026-05-21T13:44:28.229000000+00:00`` when ``timestamps=1``.
    Python's ``datetime.fromisoformat`` accepts up to 6 fractional
    digits and rejects the bare ``Z`` suffix on Python <3.11, so we
    normalise both before parsing.

    Returns ``None`` on any parse failure — the caller skips the line.
    Mirrors the management sidecar's Docker client.
    """
    if not s:
        return None
    body = s
    if body.endswith("Z"):
        body = body[:-1] + "+00:00"

    if "." in body:
        date_part, rest = body.split(".", 1)
        # rest may have a timezone suffix (+HH:MM or -HH:MM) after the digits
        tz_idx = -1
        for marker in ("+", "-"):
            idx = rest.find(marker)
            if idx >= 0:
                tz_idx = idx
                break
        if tz_idx >= 0:
            frac, tz = rest[:tz_idx], rest[tz_idx:]
        else:
            frac, tz = rest, ""
        if len(frac) > 6:
            frac = frac[:6]
        body = f"{date_part}.{frac}{tz}"

    try:
        return datetime.fromisoformat(body)
    except ValueError:
        return None


class DockerProxyRCPLogSource:
    """Streams wsbrd container logs via the docker-socket-proxy.

    Single-shot per ``stream_lines()`` call — the monitor reconstructs
    this adapter on each reconnect, passing a fresh ``since_unix_s`` to
    skip already-seen entries.

    Constructor args:

    * ``container_name`` — Docker container name (default ``"wsbrd"``,
      matches ``deploy/compose.yml``'s ``container_name``).
    * ``docker_proxy_url`` — base URL of the tecnativa
      docker-socket-proxy (default ``http://localhost:2375``, matches
      ``RCPManagerContainer``).
    * ``since_unix_s`` — Unix seconds; Docker replays log entries with
      epoch ``>= since_unix_s``. ``None`` means "from now" (i.e. add
      ``tail=0``); useful for the first connect to skip arbitrary
      backlog.
    """

    def __init__(
        self,
        container_name: str = DEFAULT_CONTAINER,
        docker_proxy_url: str = DEFAULT_PROXY_URL,
        since_unix_s: Optional[int] = None,
    ) -> None:
        self._container_name = container_name
        self._docker_proxy_url = docker_proxy_url
        self._since_unix_s = since_unix_s

    async def stream_lines(self) -> AsyncIterator[LogLine]:
        params: dict[str, str] = {
            "follow": "1",
            "stdout": "1",
            "stderr": "1",
            "timestamps": "1",
        }
        if self._since_unix_s is not None:
            params["since"] = str(self._since_unix_s)
        else:
            # First connect: no historical replay — events from "now" onward.
            params["tail"] = "0"

        url = f"{self._docker_proxy_url}/containers/{self._container_name}/logs"

        # timeout=None disables httpx's default read timeout so the long-lived
        # follow connection is never dropped client-side. HAProxy in the
        # tecnativa proxy drops the server side after ~10 minutes idle — that
        # surfaces here as a clean EOF, which the caller's reconnect loop
        # handles by constructing a new adapter with an updated since_unix_s.
        async with (
            httpx.AsyncClient(timeout=httpx.Timeout(None)) as client,
            client.stream("GET", url, params=params) as resp,
        ):
            resp.raise_for_status()
            buffer = bytearray()
            async for chunk in resp.aiter_raw():
                if not chunk:
                    continue
                buffer.extend(chunk)
                for stream_type, payload in demux_docker_log_frames(buffer):
                    stream_name = "stdout" if stream_type == _STDOUT else "stderr"
                    # One frame can carry multiple lines.
                    for raw_line in payload.split(b"\n"):
                        if not raw_line:
                            continue
                        text = raw_line.decode("utf-8", errors="replace")
                        # Strip the leading "<RFC3339Nano> " timestamp prefix.
                        ts_str, sep, msg = text.partition(" ")
                        ts = parse_docker_timestamp(ts_str) if sep else None
                        if ts is None:
                            # Line had no parseable timestamp — pass as-is.
                            yield (stream_name, text, None)
                        else:
                            yield (stream_name, msg, ts)
