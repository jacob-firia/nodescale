# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Detector for a wedged RCP radio transmitter (RF-side fleet outage).

A TX wedge is distinct from the socket-reader failure the recvq watchdog
covers: the border router stops *transmitting* entirely while still
receiving, every poll times out fleet-wide, and resetting the gateway's
CoAP socket cannot help — the remedy is a wsbrd restart. Discriminating the
two prevents burning the whole detection window on a useless socket reset.

Signal: wsbrd's ``TxDuration`` D-Bus property is a rolling transmit-time
accounting window, NOT monotonic — it rises and falls in normal operation.
The healthy signature is *movement*; an identical value across consecutive
samples means the BR is not transmitting at all (the gateway's own poll
traffic alone moves it every few seconds). A wedge is declared when
``TxDuration`` is flat for ``flat_ticks`` consecutive samples AND the poll
loop is in a fleet-wide stall — either signal alone is not enough (a flat
reading with polls succeeding is impossible; a stall with TxDuration moving
is a local/socket fault, not RF).

One more discriminator: a **stalled CoAP reader also produces flat
TxDuration and a fleet-wide stall**, because the gateway stops getting
responses and its own poll traffic drops away. Without it this detector
would name the wsbrd restart during a reader death — a remedy that deauths
the fleet and deepens an outage a context reset is about to fix. The
receive queue, which the recvq watchdog already samples, separates the two
cleanly: a deep, non-draining queue means the reader is dead (reset helps,
this alarm must stay quiet), while an empty queue with flat TxDuration means
the radio really is not transmitting (the wsbrd remedy stands; a genuine TX
wedge shows ``recvq_bytes: 0``).

Detection + operator alert only: records a HIGH ``rcp_tx_wedge`` ErrorStore
record naming the wsbrd restart remedy, and exposes :meth:`is_wedged` so
context-reset forensics can annotate resets that fire during an RF-side
fault. It never restarts anything itself.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.shared.clock import epoch, monotonic, sleep

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity
from src.infrastructure.errors.error_store import get_error_store

log = logging.getLogger(__name__)

TX_WEDGE_SAMPLE_INTERVAL_SEC = 15.0
TX_WEDGE_FLAT_TICKS = 4  # flat samples before declaring a wedge (~60s)
TX_WEDGE_REALERT_INTERVAL_SEC = 600.0  # repeat the alert while the wedge persists


class TxWedgeDetector:
    """Samples wsbrd TxDuration and alerts when the BR stops transmitting.

    Args:
        read_tx_duration: async callable returning the current TxDuration
            value, or ``None`` when unreadable (D-Bus down, mock topology).
            ``None`` clears the detector — no evidence is never treated as
            a wedge.
        fleet_stalled: sync callable; True when the poll loop is currently
            seeing fleet-wide timeouts. Gates the alert so a flat reading
            can never fire while polls are succeeding.
        reader_stalled: sync callable; True when the CoAP receive queue shows
            a dead socket reader. Suppresses the alert entirely, because the
            same two symptoms this detector keys on are also produced by a
            reader death — which a context reset fixes and a wsbrd restart
            makes worse. Defaults to "never stalled", for callers that have
            no sampler: the alert then keys on the two symptoms alone.
    """

    def __init__(
        self,
        read_tx_duration: Callable[[], Awaitable[int | None]],
        fleet_stalled: Callable[[], bool],
        *,
        reader_stalled: Callable[[], bool] | None = None,
        sample_interval_sec: float = TX_WEDGE_SAMPLE_INTERVAL_SEC,
        flat_ticks: int = TX_WEDGE_FLAT_TICKS,
        realert_interval_sec: float = TX_WEDGE_REALERT_INTERVAL_SEC,
    ) -> None:
        self._read_tx_duration = read_tx_duration
        self._fleet_stalled = fleet_stalled
        self._reader_stalled = reader_stalled or (lambda: False)
        self._sample_interval_sec = sample_interval_sec
        self._flat_ticks = flat_ticks
        self._realert_interval_sec = realert_interval_sec

        self._last_value: int | None = None
        self._flat_count: int = 0
        self._wedged: bool = False
        self._last_alert_monotonic: float = 0.0

    def is_wedged(self) -> bool:
        """True while a TX wedge is currently detected (read by forensics)."""
        return self._wedged

    async def run(self) -> None:
        """Sampling loop; runs as a supervised background task."""
        while True:
            await sleep(self._sample_interval_sec)
            await self.check_once()

    async def check_once(self) -> None:
        """One sample: update flat-count state and alert on a wedge."""
        try:
            value = await self._read_tx_duration()
        except Exception:  # noqa: BLE001 — a failing reader is "no evidence", not a wedge
            log.debug("TxDuration read failed", exc_info=True)
            value = None

        if value is None:
            self._clear("TxDuration unreadable")
            return

        if self._last_value is None or value != self._last_value:
            self._last_value = value
            self._flat_count = 0
            self._clear("TxDuration advancing")
            return

        self._flat_count += 1
        if self._flat_count < self._flat_ticks or not self._fleet_stalled():
            return

        # Precedence: a stalled reader explains both symptoms and has its own
        # (correct, cheaper) recovery. Staying quiet here is not just about the
        # log line — is_wedged() feeds context-reset forensics, and a reset
        # annotated "TX wedge active" reads as "this reset was futile" to the
        # next person debugging it, and during a reader death it would be wrong.
        if self._reader_stalled():
            self._clear("CoAP receive queue stalled — reader death, not an RF wedge")
            log.warning(
                "TxDuration flat for %ds during a fleet stall, but the CoAP receive queue "
                "is backed up — treating this as socket reader death, not an RF wedge. "
                "Do NOT restart wsbrd; the context reset is the correct recovery.",
                int(self._flat_count * self._sample_interval_sec),
            )
            return

        flat_for = int(self._flat_count * self._sample_interval_sec)
        first_detection = not self._wedged
        self._wedged = True
        if not first_detection and (monotonic() - self._last_alert_monotonic) < self._realert_interval_sec:
            return
        self._last_alert_monotonic = monotonic()

        log.error(
            "🛑 RCP TX WEDGE: TxDuration flat for %ds with fleet-wide poll timeouts — "
            "RF transmit is down; a CoAP context reset cannot help. Remedy: restart wsbrd.",
            flat_for,
        )
        error_store = get_error_store()
        if error_store is not None:
            error_store.record(
                ErrorRecord(
                    timestamp=epoch(),
                    error_code="rcp_tx_wedge",
                    severity=Severity.HIGH,
                    component="mesh.rcp",
                    message=(
                        f"BR TxDuration flat for {flat_for}s during fleet-wide poll timeouts — "
                        f"RF transmit wedged; wsbrd restart required"
                    ),
                    context={"tx_duration": value, "flat_for_sec": flat_for},
                )
            )

    def _clear(self, reason: str) -> None:
        """Leave the wedged state (movement resumed or evidence lost)."""
        if self._wedged:
            log.info("RCP TX wedge cleared (%s)", reason)
        self._wedged = False
        if reason == "TxDuration unreadable":
            self._last_value = None
            self._flat_count = 0
