# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for RCPHealthMonitor.

Covers the regex parser against REAL wsbrd v2.7 output
(``rcp error <NAME>[: <msg>]``), the 24h rolling window, and the
start/stop lifecycle. Transport tests (httpx streaming through the
docker-socket-proxy) live in the integration test file and use respx;
no transport is exercised here.
"""

import asyncio
import logging
from unittest.mock import MagicMock, patch

import pytest

from src.infrastructure.errors.error_store import ErrorStore
from src.infrastructure.rcp.log_source import SystemdJournalRCPLogSource
from src.infrastructure.rcp.rcp_health_monitor import (
    FATAL_WINDOW_SEC,
    RCPHealthMonitor,
)


@pytest.fixture
def error_store():
    return MagicMock(spec=ErrorStore)


@pytest.fixture
def monitor(error_store):
    """A monitor with a stub log-source factory.

    Parser tests call ``_process_log_line`` directly. Lifecycle tests
    patch ``_tail_loop``. The factory is never actually invoked, so the
    Systemd stub (which would raise NotImplementedError on iteration)
    is fine as a placeholder.
    """
    return RCPHealthMonitor(
        radio="subghz",
        error_store=error_store,
        log_source_factory=lambda since=None: SystemdJournalRCPLogSource(),
    )


# ── Log line parsing — real wsbrd v2.7 format ────────────────────────────────


def test_empty_line_ignored(monitor):
    monitor._process_log_line("")
    assert monitor.fatal_count_24h() == 0
    monitor._error_store.record.assert_not_called()


def test_rcp_error_ecrc_matched(monitor):
    """Bare ``rcp error ECRC`` — the canonical wsbrd FATAL form."""
    monitor._process_log_line("rcp error ECRC")
    assert monitor.fatal_count_24h() == 1
    monitor._error_store.record.assert_called_once()
    rec = monitor._error_store.record.call_args[0][0]
    assert rec.error_code == "rcp_fatal"
    assert rec.component == "mesh.rcp"
    assert "ECRC" in rec.message


def test_rcp_error_with_detail_matched(monitor):
    """``rcp error ECRC: hif command failed`` — wsbrd's two-arg FATAL form."""
    monitor._process_log_line("rcp error ECRC: hif command failed")
    assert monitor.fatal_count_24h() == 1
    info = monitor.last_fatal()
    assert info is not None
    assert info["name"] == "ECRC"


def test_rcp_error_ebug_matched(monitor):
    """``EBUG`` — another known wsbrd enum name."""
    monitor._process_log_line("rcp error EBUG")
    assert monitor.fatal_count_24h() == 1
    info = monitor.last_fatal()
    assert info is not None
    assert info["name"] == "EBUG"


def test_rcp_error_enomem_matched(monitor):
    """``ENOMEM`` — heap-exhaustion FATAL."""
    monitor._process_log_line("rcp error ENOMEM")
    assert monitor.fatal_count_24h() == 1
    assert monitor.last_fatal()["name"] == "ENOMEM"  # type: ignore[index]


def test_rcp_error_unknown_name_still_recorded(monitor):
    """Unknown names (e.g. added in a future wsbrd) are still recorded.

    The defensive design: never miss a real FATAL just because the
    enum name set is out of date.
    """
    monitor._process_log_line("rcp error ENEW")
    assert monitor.fatal_count_24h() == 1
    info = monitor.last_fatal()
    assert info is not None
    assert info["name"] == "ENEW"


def test_multiple_rcp_errors_accumulate(monitor):
    """Three FATAL lines → three records, three ErrorStore calls."""
    monitor._process_log_line("rcp error ECRC")
    monitor._process_log_line("rcp error EBUG")
    monitor._process_log_line("rcp error ENOMEM")
    assert monitor.fatal_count_24h() == 3
    assert monitor._error_store.record.call_count == 3
    info = monitor.last_fatal()
    assert info is not None
    assert info["name"] == "ENOMEM"  # most recent


def test_noise_line_ignored(monitor):
    """Non-FATAL wsbrd log output must not increment the counter."""
    monitor._process_log_line("INFO: starting wsbrd version 2.7")
    monitor._process_log_line("DEBUG: peer joined")
    monitor._process_log_line("warning: rcp ack timeout (not a fatal)")
    assert monitor.fatal_count_24h() == 0
    monitor._error_store.record.assert_not_called()


def test_last_fatal_has_no_code_field(monitor):
    """``last_fatal()`` carries only ``at_epoch`` and ``name`` — no ``code``.

    wsbrd v2.7 emits no hex code on the wire. The schema and the FE
    chip both treat the name as the canonical identifier.
    """
    monitor._process_log_line("rcp error ECRC")
    info = monitor.last_fatal()
    assert info is not None
    assert set(info.keys()) == {"at_epoch", "name"}


def test_no_fatal_returns_none_last_fatal(monitor):
    assert monitor.last_fatal() is None


# ── 24h window pruning ───────────────────────────────────────────────────────


def test_24h_window_prunes_old_entries(monitor):
    from src.core.shared.clock import monotonic

    monitor._process_log_line("rcp error ECRC")
    # Push the timestamp past the window manually.
    monitor._fatal_timestamps[0] = monotonic() - FATAL_WINDOW_SEC - 1
    assert monitor.fatal_count_24h() == 0


# ── Start/stop lifecycle ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_start_creates_tail_task(monitor):
    async def _mock_tail():
        await asyncio.sleep(9999)

    with patch.object(monitor, "_tail_loop", return_value=_mock_tail()):
        await monitor.start()
        assert monitor._tail_task is not None
        await monitor.stop()


@pytest.mark.asyncio
async def test_stop_cancels_tail_task(monitor):
    cancelled = []

    async def slow():
        try:
            await asyncio.sleep(9999)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    with patch.object(monitor, "_tail_loop", slow):
        await monitor.start()
        await monitor.stop()
    assert cancelled


@pytest.mark.asyncio
async def test_start_idempotent(monitor):
    async def _mock_tail():
        await asyncio.sleep(9999)

    with patch.object(monitor, "_tail_loop", return_value=_mock_tail()):
        await monitor.start()
        first_task = monitor._tail_task
        await monitor.start()  # second start is a no-op
        assert monitor._tail_task is first_task
        await monitor.stop()


@pytest.mark.asyncio
async def test_tail_loop_exits_cleanly_on_not_implemented(error_store):
    """When the log source raises NotImplementedError (systemd stub on a
    machine without docker), the monitor logs once at INFO and exits —
    no infinite 1Hz retry loop.

    This is the dev-on-macOS happy path: the factory returns the
    SystemdJournalRCPLogSource stub, the monitor's first iteration
    immediately hits NotImplementedError, and the tail task terminates.
    fatal_count_24h() stays at 0, no errors are recorded.
    """
    # Real Systemd stub — its __anext__ raises NotImplementedError.
    monitor = RCPHealthMonitor(
        radio="subghz",
        error_store=error_store,
        log_source_factory=lambda since=None: SystemdJournalRCPLogSource(),
    )
    await monitor.start()
    # Wait for the tail task to terminate naturally on NotImplementedError.
    assert monitor._tail_task is not None
    await asyncio.wait_for(monitor._tail_task, timeout=2.0)
    assert monitor.fatal_count_24h() == 0
    error_store.record.assert_not_called()
    await monitor.stop()  # no-op after self-termination


# ── Reconnect: back off, and log on the edge ─────────────────────────────────
#
# A log source that cannot be reached (no docker-socket-proxy, say) is not
# retried once a second with a WARNING each time: the backoff resets only once
# the source has streamed something, not when it is built. A failure is
# reported once, when the stream goes from working to broken; the retries
# after it are quiet, and the backoff doubles up to its cap.


class _ScriptedSource:
    """One ``stream_lines`` run: yield ``lines``, then raise ``error`` if given."""

    def __init__(self, lines: list[str], error: Exception | None) -> None:
        self._lines = lines
        self._error = error

    async def stream_lines(self):
        for line in self._lines:
            yield ("stdout", line, None)
        if self._error is not None:
            raise self._error


def _scripted_monitor(error_store, script, sleeps, *, stop_after_sleeps):
    """A monitor whose sources follow ``script`` and whose sleeps are recorded.

    Each factory call takes the next ``(lines, error)`` step; the last step
    repeats. After ``stop_after_sleeps`` backoff sleeps the loop is shut down.
    """
    calls = {"n": 0}

    def factory(since=None):
        step = script[min(calls["n"], len(script) - 1)]
        calls["n"] += 1
        return _ScriptedSource(*step)

    monitor = RCPHealthMonitor(radio="subghz", error_store=error_store, log_source_factory=factory)

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) >= stop_after_sleeps:
            monitor._shutdown = True

    monitor._sleep = fake_sleep
    return monitor


def _monitor_records(caplog, level):
    return [r for r in caplog.records if r.name == "src.infrastructure.rcp.rcp_health_monitor" and r.levelno == level]


@pytest.mark.asyncio
async def test_unreachable_source_backs_off_and_warns_once(error_store, caplog):
    sleeps: list[float] = []
    down = ([], ConnectionError("proxy unreachable"))
    monitor = _scripted_monitor(error_store, [down], sleeps, stop_after_sleeps=8)

    with caplog.at_level("DEBUG", logger="src.infrastructure.rcp.rcp_health_monitor"):
        await monitor._tail_loop()

    assert sleeps == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]
    warnings = _monitor_records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert "proxy unreachable" in warnings[0].getMessage()


@pytest.mark.asyncio
async def test_recovery_is_logged_and_resets_the_backoff(error_store, caplog):
    sleeps: list[float] = []
    down = ([], ConnectionError("proxy unreachable"))
    streaming = (["wsbrd: started"], ConnectionError("dropped"))
    monitor = _scripted_monitor(error_store, [down, down, streaming, down], sleeps, stop_after_sleeps=5)

    with caplog.at_level("DEBUG", logger="src.infrastructure.rcp.rcp_health_monitor"):
        await monitor._tail_loop()

    # Two failures back off 1 s then 2 s; the stream that delivered a line
    # proves the source works, so the backoff after it starts again at 1 s.
    assert sleeps == [1.0, 2.0, 1.0, 2.0, 4.0]
    assert len(_monitor_records(caplog, logging.INFO)) == 1
    # One warning when it first broke, one when it broke again after working.
    assert len(_monitor_records(caplog, logging.WARNING)) == 2
