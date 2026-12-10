# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests: RCPHealthMonitor + DockerProxyRCPLogSource via respx.

Exercises the real HTTP transport (httpx.AsyncClient streaming GET) and
the real demuxer + timestamp parser, mocking out only the
docker-socket-proxy itself via respx. Verifies:

* End-to-end FATAL capture from a multiplexed-frame stream
* Reconnect-with-since dedup at the monitor level
* Clean handling of 404 / 503 / ConnectError without crashing
"""

from __future__ import annotations

import asyncio
import struct
from unittest.mock import MagicMock

import httpx
import pytest
import respx

from src.infrastructure.errors.error_store import ErrorStore
from src.infrastructure.rcp.docker_log_source import DockerProxyRCPLogSource
from src.infrastructure.rcp.rcp_health_monitor import RCPHealthMonitor

pytestmark = pytest.mark.integration


# ── frame-builder helpers ────────────────────────────────────────────────────


def _frame(stream: int, payload: bytes) -> bytes:
    """Build a Docker multiplexed-frame header + payload."""
    return struct.pack(">BBBBI", stream, 0, 0, 0, len(payload)) + payload


def _fatal_frame(name: str = "ECRC", ts: str = "2024-01-15T12:00:01.500000000Z") -> bytes:
    """Multiplexed stdout frame carrying a single ``rcp error <NAME>`` line.

    Mirrors what wsbrd writes through Docker's logging driver with
    ``timestamps=true`` on the API request.
    """
    payload = f"{ts} rcp error {name}\n".encode()
    return _frame(1, payload)


async def _bytes_iter(*chunks: bytes):
    """Async iterator yielding pre-canned byte chunks for respx streaming."""
    for chunk in chunks:
        yield chunk


async def _wait_for(condition, timeout: float = 2.0, interval: float = 0.01):
    """Poll ``condition()`` until truthy or timeout. Returns final value."""
    elapsed = 0.0
    while elapsed < timeout:
        result = condition()
        if result:
            return result
        await asyncio.sleep(interval)
        elapsed += interval
    return condition()


# ── Adapter alone: DockerProxyRCPLogSource.stream_lines() ─────────────────────


@pytest.mark.asyncio
async def test_adapter_streams_parsed_fatal_line() -> None:
    """DockerProxyRCPLogSource yields one (stream, text, ts) per log line."""
    with respx.mock(base_url="http://localhost:2375", assert_all_called=False) as mock:
        mock.get("/containers/wsbrd/logs").mock(
            return_value=respx.MockResponse(200, content=_bytes_iter(_fatal_frame()))
        )
        source = DockerProxyRCPLogSource(container_name="wsbrd")
        results = [tup async for tup in source.stream_lines()]

    assert len(results) == 1
    stream_type, text, ts = results[0]
    assert stream_type == "stdout"
    assert text == "rcp error ECRC"
    assert ts is not None
    assert ts.year == 2024
    assert ts.month == 1
    assert ts.day == 15


# ── Monitor end-to-end: respx + DockerProxyRCPLogSource + RCPHealthMonitor ────


@pytest.mark.asyncio
async def test_monitor_happy_path_through_docker_proxy() -> None:
    """A FATAL flows from respx through demux + parser to ErrorStore."""
    error_store = MagicMock(spec=ErrorStore)
    monitor = RCPHealthMonitor(
        radio="subghz",
        error_store=error_store,
        log_source_factory=lambda since=None: DockerProxyRCPLogSource(container_name="wsbrd", since_unix_s=since),
    )

    with respx.mock(base_url="http://localhost:2375", assert_all_called=False) as mock:
        mock.get("/containers/wsbrd/logs").mock(
            return_value=respx.MockResponse(200, content=_bytes_iter(_fatal_frame()))
        )
        await monitor.start()
        # Wait until the FATAL is recorded (or timeout).
        await _wait_for(lambda: monitor.fatal_count_24h() >= 1, timeout=2.0)
        await monitor.stop()

    # Dedup keeps the count at exactly 1 even though the monitor reconnects
    # repeatedly within the test window — every replay has the same
    # timestamp, so _last_seen_ts dedup drops the boundary line.
    assert monitor.fatal_count_24h() == 1
    error_store.record.assert_called_once()
    rec = error_store.record.call_args[0][0]
    assert rec.error_code == "rcp_fatal"
    assert "ECRC" in rec.message


@pytest.mark.asyncio
async def test_monitor_reconnect_passes_since_floor() -> None:
    """After consuming a FATAL with ts=T, the next reconnect's URL has since=floor(T).

    The wsbrd line carries ``2024-01-15T12:00:01.500000000Z`` →
    Unix epoch ``1705320001.5`` → floor → ``1705320001``.
    """
    error_store = MagicMock(spec=ErrorStore)
    monitor = RCPHealthMonitor(
        radio="subghz",
        error_store=error_store,
        log_source_factory=lambda since=None: DockerProxyRCPLogSource(container_name="wsbrd", since_unix_s=since),
    )

    with respx.mock(base_url="http://localhost:2375", assert_all_called=False) as mock:
        route = mock.get("/containers/wsbrd/logs").mock(
            return_value=respx.MockResponse(200, content=_bytes_iter(_fatal_frame()))
        )
        await monitor.start()
        # Wait for the second connection (i.e., a reconnect after the
        # first stream's EOF and the FATAL having been processed).
        await _wait_for(lambda: route.call_count >= 2, timeout=2.0)
        await monitor.stop()

        # First call: no since query param (initial connect).
        first_url = route.calls[0].request.url
        assert "since" not in first_url.params, f"first call carried since: {first_url}"

        # Second call: since=1705320001 (floor of 1705320001.5).
        second_url = route.calls[1].request.url
        assert (
            second_url.params.get("since") == "1705320001"
        ), f"second call should carry since=1705320001, got: {second_url}"


# ── Error paths ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_monitor_handles_404_without_crash() -> None:
    """respx returns 404 — monitor logs a warning and does not crash."""
    error_store = MagicMock(spec=ErrorStore)
    monitor = RCPHealthMonitor(
        radio="subghz",
        error_store=error_store,
        log_source_factory=lambda since=None: DockerProxyRCPLogSource(container_name="nonexistent", since_unix_s=since),
    )

    with respx.mock(base_url="http://localhost:2375", assert_all_called=False) as mock:
        route = mock.get("/containers/nonexistent/logs").mock(return_value=respx.MockResponse(404))
        await monitor.start()
        await _wait_for(lambda: route.call_count >= 1, timeout=2.0)
        await monitor.stop()

    assert monitor.fatal_count_24h() == 0
    error_store.record.assert_not_called()


@pytest.mark.asyncio
async def test_monitor_handles_503_without_crash() -> None:
    """respx returns 503 (proxy down) — monitor stays alive with backoff."""
    error_store = MagicMock(spec=ErrorStore)
    monitor = RCPHealthMonitor(
        radio="subghz",
        error_store=error_store,
        log_source_factory=lambda since=None: DockerProxyRCPLogSource(container_name="wsbrd", since_unix_s=since),
    )

    with respx.mock(base_url="http://localhost:2375", assert_all_called=False) as mock:
        mock.get("/containers/wsbrd/logs").mock(return_value=respx.MockResponse(503))
        await monitor.start()
        # Let the monitor see the 503 at least once.
        await asyncio.sleep(0.2)
        await monitor.stop()

    assert monitor.fatal_count_24h() == 0
    error_store.record.assert_not_called()


@pytest.mark.asyncio
async def test_monitor_handles_connect_error_without_crash() -> None:
    """respx raises ConnectError — monitor catches, logs, backs off."""
    error_store = MagicMock(spec=ErrorStore)
    monitor = RCPHealthMonitor(
        radio="subghz",
        error_store=error_store,
        log_source_factory=lambda since=None: DockerProxyRCPLogSource(container_name="wsbrd", since_unix_s=since),
    )

    with respx.mock(base_url="http://localhost:2375", assert_all_called=False) as mock:
        mock.get("/containers/wsbrd/logs").mock(side_effect=httpx.ConnectError("connection refused"))
        await monitor.start()
        await asyncio.sleep(0.2)
        await monitor.stop()

    assert monitor.fatal_count_24h() == 0
    error_store.record.assert_not_called()
