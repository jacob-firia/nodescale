# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Detects RCP FATAL events from wsbrd's log stream.

The Wi-SUN RCP firmware self-resets on FATAL conditions (USB-CDC CRC
corruption, malformed HIF command, heap exhaustion, etc.). wsbrd
receives the IND_FATAL HIF command, calls FATAL(...) which prints
``rcp error <NAME>`` (or ``rcp error <NAME>: <msg>``) to stdout, and
then ``exit(3)`` — the container restarts via Docker's policy. This
monitor tails the container's log stream, parses those FATAL lines,
and exposes counters via the diag endpoint.

Verified against upstream wsbrd v2.10.2 (``wisun-br-linux``),
and re-checked against v2.7 — both the format string and the name table are
byte-identical between the two tags:

* ``common/rcp_api.c:102-104`` — ``FATAL(3, "rcp error %s", hif_fatal_str(err))``
* ``common/hif.c`` — the ``hif_fatal_names`` table that defines the short enum
  strings (``ECRC``, ``EBUG``, ``ENOMEM``, ``EINVAL_*``, ``ENOTSUP_*``).

The transport (HTTP streaming via the docker-socket-proxy, or systemd
journal-tailing in some future bare-metal deployment) lives behind the
``RCPLogSourcePort`` abstraction in ``log_source.py``. The monitor
owns reconnect/backoff; the adapter is single-shot per
``stream_lines()`` invocation.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from collections import deque
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Optional

from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity
from src.core.shared.clock import epoch, monotonic
from src.infrastructure.rcp.log_source import RCPLogSourcePort

if TYPE_CHECKING:
    from datetime import datetime

    from src.infrastructure.errors.error_store import ErrorStore

log = logging.getLogger(__name__)


# wsbrd's FATAL output format: ``rcp error <NAME>[: <msg>]`` — lowercase
# prefix, uppercase short enum name (no ``HIF_`` prefix, no hex code).
# Non-anchored ``re.search`` so any leading whitespace, ANSI escape
# codes, or unexpected prefixes don't defeat the match.
_FATAL_LINE_RE = re.compile(r"rcp error ([A-Z][A-Z0-9_]*)")

# The full ``hif_fatal_names`` table as of wsbrd v2.10.2 — used for
# log-message differentiation only. Unknown names are still recorded
# verbatim, so adding a new code in a future wsbrd version doesn't make us
# blind to the event; it just downgrades the log message from
# "known FATAL" to "unknown FATAL".
FATAL_NAMES: frozenset[str] = frozenset(
    {
        "EBUG",
        "ECRC",
        "EHIF",
        "ENOBTL",
        "ENORF",
        "ENOMEM",
        "EINVAL",
        "EINVAL_HOSTAPI",
        "EINVAL_PHY",
        "EINVAL_TXPOW",
        "EINVAL_REG",
        "EINVAL_FHSS",
        "EINVAL_FHSS_TYPE",
        "EINVAL_CHAN_MASK",
        "EINVAL_CHAN_FUNC",
        "EINVAL_CHAN_FIXED",
        "EINVAL_ASYNC_TXLEN",
        "EINVAL_HANDLE",
        "EINVAL_KEY_INDEX",
        "EINVAL_FRAME_LEN",
        "EINVAL_FRAME_VERSION",
        "EINVAL_FRAME_TYPE",
        "EINVAL_ADDR_MODE",
        "EINVAL_SCF",
        "EINVAL_FRAME",
        "EINVAL_EDFE_FMT",
        "ENOTSUP",
        "ENOTSUP_FHSS_DEFAULT",
    }
)

FATAL_WINDOW_SEC = 86400.0  # 24 hours

LogSourceFactory = Callable[[Optional[int]], RCPLogSourcePort]
"""Builds a single-shot ``RCPLogSourcePort`` given an optional ``since_unix_s``.

The monitor invokes this on each (re)connect, passing
``int(last_seen_ts.timestamp())`` so Docker replays only entries we
might have missed. The composition root in ``app.py`` wraps
``create_rcp_log_source()`` from ``factory.py`` in this lambda shape.
"""


class RCPHealthMonitor:
    """Tails wsbrd's log stream and parses RCP FATAL events.

    Each call to ``start()`` spawns a single background task that loops
    forever: build a fresh ``RCPLogSourcePort`` via the factory, stream
    lines until the source closes (clean EOF on HAProxy idle / wsbrd
    restart, or any exception), then reconnect with an updated
    ``since_unix_s`` derived from the last-seen Docker timestamp.
    Exponential backoff applies only on exception paths, and resets only
    once a stream has delivered a line or ended cleanly; clean EOF
    reconnects immediately. A failing source is logged once on the edge.
    """

    def __init__(
        self,
        error_store: ErrorStore,
        log_source_factory: LogSourceFactory,
        radio: str,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        # The radio whose RCP this log belongs to; its counts are that mesh's.
        self.radio = radio
        self._error_store = error_store
        self._log_source_factory = log_source_factory
        self._sleep = sleep
        self._fatal_timestamps: deque[float] = deque()
        self._last_fatal_epoch: Optional[float] = None
        self._last_fatal_name: Optional[str] = None
        self._last_seen_ts: Optional[datetime] = None
        self._tail_task: Optional[asyncio.Task[None]] = None
        self._shutdown = False
        # Whether the log source last worked, so a failure and a recovery are
        # each logged once, on their edge, rather than on every retry.
        self._source_ok = True
        self._streamed_since_open = False

    async def start(self) -> None:
        """Start the log-tail background task. Idempotent."""
        if self._tail_task is not None:
            return
        self._shutdown = False
        self._tail_task = asyncio.create_task(self._tail_loop(), name="rcp_health_monitor")

    async def stop(self) -> None:
        """Cancel the tail task and wait for it to exit."""
        self._shutdown = True
        if self._tail_task is not None:
            # Yield once so the task can start and reach its first suspend
            # point before we inject the cancellation.
            await asyncio.sleep(0)
            self._tail_task.cancel()
            # The loop reports its own failures; whatever it ends on is moot now.
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._tail_task
            self._tail_task = None

    def fatal_count_24h(self) -> int:
        """Number of RCP FATAL events observed in the last 24 hours."""
        self._prune_window(monotonic())
        return len(self._fatal_timestamps)

    def last_fatal(self) -> Optional[dict]:
        """Most recent FATAL event as ``{at_epoch, name}`` or ``None``.

        Note: wsbrd emits no hex code on the wire — only the short enum
        name — so the dict carries ``name`` (the canonical identifier)
        without a separate numeric ``code`` field.
        """
        if self._last_fatal_epoch is None:
            return None
        return {
            "at_epoch": self._last_fatal_epoch,
            "name": self._last_fatal_name,
        }

    async def _tail_loop(self) -> None:
        """Consume the log source, parse FATAL lines, reconnect on EOF.

        Reconnect dedup: each reconnect builds a new log source with
        ``since_unix_s = floor(self._last_seen_ts.timestamp())``. Docker
        replays log entries with epoch ``>= since`` at second granularity;
        the monitor then drops any line whose datetime is ``<= self._last_seen_ts``
        at full precision. Lines without a timestamp (unparseable or no
        prefix) are processed unconditionally — better to over-count a
        FATAL than to miss one.
        """
        backoff_sec = 1.0
        max_backoff_sec = 60.0
        while not self._shutdown:
            since = int(self._last_seen_ts.timestamp()) if self._last_seen_ts is not None else None
            try:
                await self._stream_once(self._log_source_factory(since))
                # Clean EOF (HAProxy idle drop or container restart).
                # The async generator's own cleanup (httpx async-with) runs
                # automatically; reconnect immediately, no backoff sleep.
                self._mark_source_working()
                backoff_sec = 1.0
            except asyncio.CancelledError:
                return
            except NotImplementedError as exc:
                # The systemd/bare-metal log source raises this on first
                # iteration to signal the deployment mode is unsupported.
                # That's permanent, not transient — exit the loop instead
                # of retrying forever at the backoff rate. The monitor's
                # counters stay at zero; this is the correct behavior in
                # dev on macOS (where _is_running_in_docker() is False).
                log.info(
                    "RCPHealthMonitor: log source not implemented for this deployment mode — stopping. Detail: %s",
                    exc,
                )
                return
            except Exception as exc:  # noqa: BLE001 -- any source failure is recorded, then retried with backoff
                if self._shutdown:
                    return
                if self._streamed_since_open:
                    backoff_sec = 1.0
                self._mark_source_failed(exc, backoff_sec, max_backoff_sec)
                try:
                    await self._sleep(backoff_sec)
                except asyncio.CancelledError:
                    return
                backoff_sec = min(backoff_sec * 2, max_backoff_sec)

    async def _stream_once(self, source: RCPLogSourcePort) -> None:
        """Consume one source until it ends, noting whether it delivered a line.

        A delivered line is what proves the source works -- building the
        source object does not, since the connection is only attempted on the
        first iteration. Raises whatever the stream raises.
        """
        self._streamed_since_open = False
        async for stream_type, text, ts in source.stream_lines():
            del stream_type  # currently unused; preserved on the wire
            if self._shutdown:
                break
            if not self._streamed_since_open:
                self._streamed_since_open = True
                self._mark_source_working()
            if ts is not None and self._last_seen_ts is not None and ts <= self._last_seen_ts:
                continue  # boundary-line dedup after reconnect
            if ts is not None:
                self._last_seen_ts = ts
            self._process_log_line(text)

    def _mark_source_working(self) -> None:
        """Log recovery once, on the broken->working edge."""
        if not self._source_ok:
            self._source_ok = True
            log.info("RCPHealthMonitor: log source recovered")

    def _mark_source_failed(self, exc: Exception, backoff_sec: float, max_backoff_sec: float) -> None:
        """Log a failure at WARNING on the working->broken edge, DEBUG after.

        An unreachable source is one line in the log rather than one per
        retry; the edge back is logged by ``_mark_source_working``.
        """
        if self._source_ok:
            self._source_ok = False
            log.warning(
                "RCPHealthMonitor: log source failed: %s; retrying with "
                "backoff up to %.0fs, logging again on recovery",
                exc,
                max_backoff_sec,
            )
        else:
            log.debug(
                "RCPHealthMonitor: log source still failing: %s; retrying in %.0fs",
                exc,
                backoff_sec,
            )

    def _process_log_line(self, line: str) -> None:
        """Match a single log line against the FATAL regex and record."""
        match = _FATAL_LINE_RE.search(line)
        if not match:
            return
        name = match.group(1)
        now_mono = monotonic()
        now_epoch = epoch()

        self._fatal_timestamps.append(now_mono)
        self._prune_window(now_mono)
        self._last_fatal_epoch = now_epoch
        self._last_fatal_name = name

        if name in FATAL_NAMES:
            log.warning(
                "RCP FATAL: %s; fatal_count_24h=%d",
                name,
                len(self._fatal_timestamps),
            )
        else:
            log.warning(
                "RCP FATAL (unknown name '%s'); fatal_count_24h=%d",
                name,
                len(self._fatal_timestamps),
            )

        self._error_store.record(
            ErrorRecord(
                timestamp=now_epoch,
                error_code="rcp_fatal",
                severity=Severity.HIGH,
                component="mesh.rcp",
                message=f"RCP self-reset: {name}",
            )
        )

    def _prune_window(self, now_mono: float) -> None:
        cutoff = now_mono - FATAL_WINDOW_SEC
        while self._fatal_timestamps and self._fatal_timestamps[0] < cutoff:
            self._fatal_timestamps.popleft()
