# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""ErrorStoreReporter — the ErrorReportingPort adapter over ErrorStore.

Domain code records failures through ``src.core.shared.ports.ErrorReportingPort``
so it never imports infrastructure. This is the concrete side: it turns a
report into an ``ErrorRecord`` and appends it to the store, from where the
existing ``ErrorStoreEmitter`` observer emits the ``error.<code>`` log line
that Fluent Bit forwards to the cloud.

Nothing here decides who gets notified. The gateway emits; the receiver owns
notification policy.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity

# Internal failures of the reporter itself go here, never to the caller.
_INTERNAL_LOG = logging.getLogger(__name__)


class ErrorStoreReporter:
    """Adapts an ErrorStore (or anything with ``record``) to the report port."""

    __slots__ = ("_store",)

    def __init__(self, store: Any) -> None:
        self._store = store

    def report(
        self,
        *,
        error_code: str,
        severity: int,
        component: str,
        message: str,
        context: dict[str, Any] | None = None,
    ) -> None:
        """Record one typed failure. Never raises.

        The suppression is deliberate and load-bearing, not laziness. Callers
        include a pack's site-wide evaluation, which may decide what a whole
        field of devices does. A telemetry write failing there must not become a
        control failure, so the reporter absorbs its own errors the same way
        ``ErrorStore.record`` absorbs observer errors and the emitters in
        ``src/infrastructure/logging/ring_emitters.py`` absorb theirs. The
        failure is not lost — it lands on this module's logger at DEBUG, which
        is where the other telemetry-path failures land too.
        """
        try:
            self._store.record(
                ErrorRecord(
                    timestamp=time.time(),
                    error_code=error_code,
                    severity=Severity(severity),
                    component=component,
                    message=message[:500],
                    context=context or {},
                )
            )
        except Exception as exc:  # noqa: BLE001 — a reporter must never raise
            _INTERNAL_LOG.debug(
                "ErrorStoreReporter failed for %s: %s", error_code, type(exc).__name__
            )
