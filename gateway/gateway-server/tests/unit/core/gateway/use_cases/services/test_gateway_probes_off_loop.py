# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's status probes never hold the event loop.

Each probe blocks: a pack's status-row probe (an HTTP read, a command), an
RCP manager's Docker, systemd or ``ot-daemon`` query. They run in worker
threads, and the status reads (the status route, the health suppliers) return
what the last probe found, so a slow probe stalls neither the reads nor any
other coroutine: the mesh poll loop, the advertisement, every other request.
"""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from src.core.gateway.status_rows import StatusRow
from src.core.gateway.use_cases.services.gateway_service import Gateway
from src.core.shared.health import DOWN, OK, UNKNOWN

pytestmark = pytest.mark.unit

PROBE_SECONDS = 0.5
LOOP_BUDGET_SECONDS = 0.02


class _SlowProbes:
    """Every probe sleeps ``PROBE_SECONDS`` in whatever thread runs it, then answers."""

    def __init__(self) -> None:
        self.started = threading.Event()

    def _sleep(self) -> None:
        self.started.set()
        time.sleep(PROBE_SECONDS)

    def link(self) -> str:
        self._sleep()
        return "online"

    def tunnel(self) -> str:
        self._sleep()
        return "active"

    def rcp(self) -> str:
        self._sleep()
        return "active"


def _link_health(status: str) -> tuple[str, str | None]:
    return (OK, None) if status == "online" else (UNKNOWN, "no_answer")


def _slow_gateway(probes: _SlowProbes) -> Gateway:
    return Gateway(
        start_time=datetime.now(UTC),
        rcp_managers={"subghz": MagicMock(**{"get_status.side_effect": probes.rcp})},
        status_rows=[
            StatusRow(key="link", probe=probes.link, health_component="link", health=_link_health),
            StatusRow(key="tunnel", probe=probes.tunnel),
        ],
    )


async def _until_started(probes: _SlowProbes) -> None:
    while not probes.started.is_set():
        await asyncio.sleep(0.001)


async def test_a_coroutine_runs_while_the_probes_wait() -> None:
    probes = _SlowProbes()
    gateway = _slow_gateway(probes)
    refresh = asyncio.create_task(gateway.refresh_probes())
    await _until_started(probes)

    started = time.monotonic()
    await asyncio.sleep(0)
    assert time.monotonic() - started < LOOP_BUDGET_SECONDS
    assert not refresh.done(), "the probes ran to the end before another coroutine got the loop"

    await refresh
    assert gateway.get_status(mesh_online=True)["network_status"] == {
        "link": "online",
        "mesh": "online",
        "tunnel": "active",
    }
    assert gateway.rcp_health("subghz") == (OK, None)


async def test_status_reads_answer_at_once_while_the_probes_wait() -> None:
    probes = _SlowProbes()
    gateway = _slow_gateway(probes)
    refresh = asyncio.create_task(gateway.refresh_probes())
    await _until_started(probes)

    started = time.monotonic()
    status = gateway.get_status(mesh_online=True)["network_status"]
    link, rcp = gateway.status_row_health("link"), gateway.rcp_health("subghz")
    assert time.monotonic() - started < LOOP_BUDGET_SECONDS

    # Nothing has answered yet, so every probed status is still unavailable.
    assert (status["link"], status["tunnel"]) == ("unavailable", "unavailable")
    assert link == (UNKNOWN, "no_answer")
    assert rcp == (UNKNOWN, "probe_unavailable")
    await refresh


async def test_the_probe_loop_keeps_the_last_statuses_when_a_round_fails(caplog: pytest.LogCaptureFixture) -> None:
    gateway = Gateway(
        start_time=datetime.now(UTC), rcp_managers={}, status_rows=[StatusRow("tunnel", lambda: "active")]
    )
    await gateway.refresh_probes()

    gateway.PROBE_INTERVAL_SECONDS = 0.01
    failing = MagicMock(side_effect=RuntimeError("probe bug"))
    gateway.refresh_probes = failing  # type: ignore[method-assign]
    loop = asyncio.create_task(gateway.run_probes())
    try:
        while failing.call_count < 2:
            await asyncio.sleep(0.005)
    finally:
        loop.cancel()
        with pytest.raises(asyncio.CancelledError):
            await loop
    assert gateway.get_status(mesh_online=False)["network_status"]["tunnel"] == "active"
    assert "Gateway status probes failed" in caplog.text


async def test_a_probe_that_raises_reads_unavailable(caplog: pytest.LogCaptureFixture) -> None:
    def broken() -> str:
        raise RuntimeError("probe bug")

    gateway = Gateway(start_time=datetime.now(UTC), rcp_managers={}, status_rows=[StatusRow("tunnel", broken)])
    await gateway.refresh_probes()
    assert gateway.get_status(mesh_online=True)["network_status"]["tunnel"] == "unavailable"
    assert "Status row tunnel's probe failed" in caplog.text


async def test_a_status_row_reports_its_health_under_its_component() -> None:
    def down(status: str) -> tuple[str, str | None]:
        return (DOWN, "refused") if status == "offline" else (OK, None)

    gateway = Gateway(
        start_time=datetime.now(UTC),
        rcp_managers={},
        status_rows=[StatusRow("link", lambda: "offline", health_component="link-health", health=down)],
    )
    await gateway.refresh_probes()
    assert gateway.health_rows == [("link-health", "link")]
    assert gateway.status_row_health("link") == (DOWN, "refused")


def test_without_status_rows_the_network_status_is_the_mesh() -> None:
    gateway = Gateway(start_time=datetime.now(UTC), rcp_managers={})
    assert gateway.get_status(mesh_online=True)["network_status"] == {"mesh": "online"}
    assert gateway.health_rows == []


def test_a_row_needs_its_health_component_and_mapping_together() -> None:
    with pytest.raises(ValueError, match="together"):
        StatusRow("link", lambda: "online", health_component="link-health")
