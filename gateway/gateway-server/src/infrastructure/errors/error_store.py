# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory bounded error store for centralized error tracking.

Records application errors with severity, component, and context. Provides
queries for recent errors, aggregate statistics, and per-component error rates.
Bounded by a fixed-size RingBuffer (~400KB at capacity=500) to stay within edge
hardware RAM constraints.
"""

import contextlib
import logging
import time
import traceback
from collections import defaultdict
from collections.abc import Callable
from typing import Any, Optional

from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity
from src.core.shared.ring_buffer import RingBuffer
from src.infrastructure.server.request_context import get_request_id

ObserverCallback = Callable[[ErrorRecord], None]

log = logging.getLogger(__name__)

__all__ = ["ErrorStore", "get_error_store", "init_error_store"]


class ErrorStore:
    """Bounded in-memory store for application error records.

    Thread-safe for single-writer (the asyncio event loop). All public methods
    are O(1) or O(n) where n is the buffer size, never the lifetime count.
    """

    def __init__(self, capacity: int = 500):
        self._buffer: RingBuffer[ErrorRecord] = RingBuffer(capacity)
        self._capacity = capacity
        self._counters: defaultdict[tuple[str, str], int] = defaultdict(int)
        self._total: int = 0
        self._rate_buckets: defaultdict[str, RingBuffer[float]] = defaultdict(lambda: RingBuffer(1000))
        self._observers: list[ObserverCallback] = []

    def add_observer(self, callback: ObserverCallback) -> None:
        """Register a callback invoked with each ErrorRecord on record()/record_exception().

        Observer exceptions are swallowed so a faulty subscriber cannot break
        the producer's error-recording path.
        """
        self._observers.append(callback)

    def record(self, record: ErrorRecord) -> None:
        """Append an error record to the store. O(1)."""
        self._buffer.append(record)
        self._counters[(record.component, record.error_code)] += 1
        self._total += 1
        self._rate_buckets[record.component].append(record.timestamp)
        for cb in self._observers:
            # Observers must never break the producer; emitter implementations
            # are responsible for logging their own internal failures.
            with contextlib.suppress(Exception):
                cb(record)

    def record_exception(
        self,
        exc: BaseException,
        *,
        component: str,
        severity: Severity,
        error_code: str = "",
        context: Optional[dict[str, Any]] = None,
    ) -> None:
        """Convenience builder: create an ErrorRecord from an exception."""
        tb_lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
        # Keep last 20 lines to bound memory
        tb_lines = tb_lines[-20:]

        msg = str(exc)[:500]  # Truncate long messages

        try:
            request_id = get_request_id()
        except Exception:  # noqa: BLE001
            request_id = ""

        code = error_code or type(exc).__name__

        record = ErrorRecord(
            timestamp=time.time(),
            error_code=code,
            severity=severity,
            component=component,
            message=msg,
            request_id=request_id,
            traceback_lines=tb_lines,
            context=context or {},
        )
        self.record(record)

    def get_recent(
        self,
        limit: int = 50,
        component: Optional[str] = None,
        min_severity: Optional[Severity] = None,
    ) -> list[dict[str, Any]]:
        """Return recent errors, newest first, with optional filters."""
        results = []
        for record in reversed(self._buffer.get_all()):
            if component and record.component != component:
                continue
            if min_severity and record.severity < min_severity:
                continue
            results.append(
                {
                    "timestamp": record.timestamp,
                    "error_code": record.error_code,
                    "severity": record.severity.name,
                    "component": record.component,
                    "message": record.message,
                    "request_id": record.request_id,
                    "traceback": record.traceback_lines,
                    "context": record.context,
                }
            )
            if len(results) >= limit:
                break
        return results

    def get_stats(self) -> dict[str, Any]:
        """Return aggregate error counts by (component, error_code)."""
        by_component: defaultdict[str, dict[str, int]] = defaultdict(dict)
        for (comp, code), count in self._counters.items():
            by_component[comp][code] = count

        return {
            "total_errors": self._total,
            "buffer_size": len(self._buffer),
            "buffer_capacity": self._capacity,
            "by_component": dict(by_component),
        }

    def get_rates(self) -> dict[str, Any]:
        """Return error rates per 1m/5m/15m per component."""
        now = time.time()
        windows = {"1m": 60, "5m": 300, "15m": 900}
        rates: dict[str, dict[str, int]] = {}

        for component, timestamps in self._rate_buckets.items():
            component_rates = {}
            for label, seconds in windows.items():
                cutoff = now - seconds
                count = sum(1 for ts in timestamps.get_all() if ts >= cutoff)
                component_rates[label] = count
            rates[component] = component_rates

        return {"rates": rates}


# ── Module-level accessor (avoids circular imports) ──────────────────────

_store: Optional[ErrorStore] = None


def init_error_store(capacity: int = 500) -> ErrorStore:
    """Create and set the global ErrorStore singleton."""
    global _store
    _store = ErrorStore(capacity=capacity)
    return _store


def get_error_store() -> Optional[ErrorStore]:
    """Return the global ErrorStore, or None if not yet initialized."""
    return _store
