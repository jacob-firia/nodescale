# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The connector service: makes events, queues them, and delivers them to the owner's receiver.

Events are made in two places. The alarm manager calls ``on_alarm`` synchronously inside each
transition; it keeps the event in memory and wakes the loop. ``run`` makes the heartbeat on its
interval and delivers the queue head in batches, oldest first. A batch the receiver did not
accept (no response, or a status outside 2xx) stays at the head and is tried again after a
backoff that doubles from 5 s to 5 min, so nothing behind it overtakes it. While the connector is
off nothing is queued or sent; events already queued wait for it to be turned on again.

The queue's file work (the append and its fsync, the state write after a delivery, compaction)
runs in a worker thread, never on the event loop, one piece at a time under one lock. ``flush``
gives each event made its ``seq`` and appends all that are waiting in one write; a task starts it
as soon as an event is made, and it runs again before each delivery and when ``run`` stops. An
event that cannot be written never joins the queue, and ``dropped`` counts it.

Delivery failures follow the gateway's error rules: the working-to-failing edge records
``connector.delivery_failed`` once (not once per retry), recovery is logged, and component
``connector`` health is reported every cycle: UNKNOWN while off, DEGRADED while failing, else OK.
The token appears in no log line, status field or error message.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import json
import logging
import time
import uuid
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from src.core.connector.payload import ResyncRequest, make_batch, make_event
from src.core.connector.settings import (
    ConnectorSettings,
    ConnectorSettingsError,
    SettingsFile,
    validate,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.connector.ports import ConnectorTransport, Delivery
    from src.core.connector.queue import EventQueue
    from src.core.shared.ports import ErrorReportingPort, HealthReportingPort

log = logging.getLogger(__name__)

COMPONENT = "connector"
BATCH_EVENTS = 100
BATCH_BYTES = 1024 * 1024
BACKOFF_FIRST_S = 5.0
BACKOFF_MAX_S = 300.0
RESYNC_MIN_GAP_S = 300.0
RESYNC_SERVED_MEMORY = 32
SEVERITY_MEDIUM = 2


class ConnectorService:
    name = COMPONENT

    def __init__(
        self,
        *,
        settings_file: SettingsFile,
        queue: EventQueue,
        transport: ConnectorTransport,
        identity: Callable[[], dict[str, Any]],
        heartbeat: Callable[[], dict[str, Any]],
        open_alarms: Callable[[], list[dict[str, Any]]],
        now_iso: Callable[[], str],
        allow_http: bool = False,
        health: HealthReportingPort | None = None,
        errors: ErrorReportingPort | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._file = settings_file
        self._queue = queue
        self._transport = transport
        self._identity = identity
        self._heartbeat = heartbeat
        self._open_alarms = open_alarms
        self._now_iso = now_iso
        self._allow_http = allow_http
        self._health = health
        self._errors = errors
        self._monotonic = monotonic
        self.session = uuid.uuid4().hex
        self._started = monotonic()
        self._wake = asyncio.Event()
        self._stopped = False
        self._next_beat = 0.0
        self._retry_at = 0.0
        self._failures = 0
        self._failing_since: str | None = None
        self._last_attempt_at: str | None = None
        self._last_delivered_at: str | None = None
        self._last_error: str | None = None
        self._queue_failing = False
        self._resync_served: collections.OrderedDict[str, None] = collections.OrderedDict()
        self._last_resync: float | None = None
        # Events made but not yet written to the queue: (kind, data, at). Read and written on the loop.
        self._unwritten: list[tuple[str, dict[str, Any], str]] = []
        # Held while a worker thread changes the queue, and while the loop reads its events.
        self._queue_lock = asyncio.Lock()
        self._writing: asyncio.Task[None] | None = None
        self._settings = self._load()

    # ---- settings -----------------------------------------------------------------------

    @property
    def settings(self) -> ConnectorSettings:
        return self._settings

    def _load(self) -> ConnectorSettings:
        stored = self._file.load()
        try:
            return validate(stored, allow_http=self._allow_http)
        except ConnectorSettingsError as e:
            self._last_error = f"the stored settings cannot be used ({e}); the connector is off"
            log.warning("Connector off: %s", self._last_error)
            return ConnectorSettings(url=stored.url, token=stored.token)

    def configure(self, new: ConnectorSettings) -> ConnectorSettings:
        """Validate, store and apply ``new``. Raises ConnectorSettingsError or ConnectorStorageError."""
        validate(new, allow_http=self._allow_http)
        self._file.save(new)
        old, self._settings = self._settings, new
        if new.enabled and (not old.enabled or new.url != old.url):
            # A receiver hearing from this gateway for the first time learns what is open now.
            self._enqueue_state(None)
            self._next_beat = 0.0
        if new.url != old.url or new.token != old.token or not old.enabled:
            self._failures = 0
            self._retry_at = 0.0
            self._last_error = None
        self._wake.set()
        log.info("Connector settings changed: %s", new.public_view())
        return new

    # ---- making events ------------------------------------------------------------------

    def on_alarm(self, transition: str, record: dict[str, Any]) -> None:
        """One alarm transition (``raise``, ``clear`` or ``ack``); called inside the transition."""
        if self._settings.enabled:
            self._enqueue("alarm", {"transition": transition, "alarm": record})

    def _enqueue_state(self, resync_id: str | None) -> None:
        try:
            alarms = self._open_alarms()
        except Exception:  # noqa: BLE001 -- a broken reader must not stop the connector
            log.warning("Connector could not read the open alarms", exc_info=True)
            return
        self._enqueue("alarm_state", {"resync_id": resync_id, "alarms": alarms})

    def _enqueue_heartbeat(self) -> None:
        data: dict[str, Any]
        try:
            data = dict(self._heartbeat())
        except Exception:  # noqa: BLE001 -- a heartbeat with nulls beats no heartbeat
            log.warning("Connector heartbeat readings failed", exc_info=True)
            data = {"nodes": None, "alarms": None, "health": None}
        data["uptime_s"] = int(self._monotonic() - self._started)
        data["queue"] = {"depth": self._queued() + 1, "dropped": self._queue.dropped}
        self._enqueue("heartbeat", data)

    def _enqueue(self, kind: str, data: dict[str, Any]) -> None:
        self._unwritten.append((kind, data, self._now_iso()))
        self._write_soon()
        self._wake.set()

    def _write_soon(self) -> None:
        """Start a task that writes the waiting events, unless one is running; it takes these too."""
        if self._writing is not None and not self._writing.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return  # no loop runs here: the next step writes them
        self._writing = loop.create_task(self._write_logged(), name="connector-queue")

    async def _write_logged(self) -> None:
        try:
            await self.flush()
        except Exception:
            log.exception("Connector queue write failed")

    async def flush(self) -> None:
        """Write every event made so far to the queue, in a worker thread; ``run`` does this when it stops."""
        async with self._queue_lock:
            while self._unwritten:
                made, self._unwritten = self._unwritten, []
                first = self._queue.next_seq()
                events = [
                    make_event(kind, data, seq=first + i, session=self.session, at=at)
                    for i, (kind, data, at) in enumerate(made)
                ]
                try:
                    await asyncio.to_thread(self._queue.append_many, events)
                except OSError as e:
                    self._queue.dropped += len(events)
                    if not self._queue_failing:
                        self._queue_failing = True
                        self._report_error(
                            "connector.queue_write_failed",
                            f"the connector could not queue an event ({e.strerror or type(e).__name__}); "
                            "events are being lost",
                        )
                    continue
                if self._queue_failing:
                    self._queue_failing = False
                    log.info("Connector queue writable again")

    def _queued(self) -> int:
        return len(self._queue) + len(self._unwritten)

    # ---- delivering ---------------------------------------------------------------------

    async def run(self) -> None:
        """Beat, deliver, and wait; until ``stop``."""
        self.start()
        while not self._stopped:
            await self.step()
            await self._wait(self._timeout(self._monotonic()))
        await self.flush()

    def start(self) -> None:
        """At start, a receiver learns what is open now (alarms live in memory only)."""
        if self._settings.enabled:
            self._enqueue_state(None)

    async def step(self) -> None:
        """One pass: the heartbeat if due, then batches until the queue is empty or one fails."""
        while not self._stopped:
            now = self._monotonic()
            enabled = self._settings.enabled
            if enabled and now >= self._next_beat:
                self._enqueue_heartbeat()
                self._next_beat = now + self._settings.heartbeat_interval_s
            await self.flush()
            if not (enabled and len(self._queue) and now >= self._retry_at):
                break
            await self._deliver_batch()
            if self._failures:
                break
        self._report_health()

    def stop(self) -> None:
        self._stopped = True
        self._wake.set()

    def _timeout(self, now: float) -> float:
        if not self._settings.enabled:
            return 3600.0
        due = [self._next_beat]
        if self._queued():
            due.append(self._retry_at)
        return max(0.0, min(due) - now)

    async def _wait(self, timeout: float) -> None:
        self._wake.clear()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._wake.wait(), timeout)

    async def _deliver_batch(self) -> None:
        async with self._queue_lock:
            events = self._queue.peek(BATCH_EVENTS, BATCH_BYTES)
        body = make_batch(events, gateway=self._identity(), sent_at=self._now_iso())
        settings = self._settings
        self._last_attempt_at = self._now_iso()
        delivery = await self._transport.post(settings.url, settings.token, json.dumps(body).encode())
        if delivery.ok:
            async with self._queue_lock:
                await asyncio.to_thread(self._queue.drop_through, int(events[-1]["seq"]))
            self._last_delivered_at = self._last_attempt_at
            if self._failures:
                log.info("Connector delivering again after %d failed attempts", self._failures)
            self._failures = 0
            self._retry_at = 0.0
            self._failing_since = None
            self._last_error = None
            self._handle_reply(delivery)
        else:
            self._failed(delivery)

    def _failed(self, delivery: Delivery) -> None:
        reason = delivery.error or (f"HTTP {delivery.status}" if delivery.status is not None else "no response")
        self._last_error = reason
        if self._failures == 0:
            self._failing_since = self._last_attempt_at
            self._report_error(
                "connector.delivery_failed",
                f"the connector's receiver did not accept a batch ({reason}); events are queued and will be retried",
            )
        self._failures += 1
        backoff = min(BACKOFF_FIRST_S * 2 ** (self._failures - 1), BACKOFF_MAX_S)
        self._retry_at = self._monotonic() + backoff

    def _handle_reply(self, delivery: Delivery) -> None:
        raw = (delivery.reply or {}).get("resync_request")
        if raw is None:
            return
        try:
            request = ResyncRequest.model_validate(raw)
        except ValidationError:
            log.info("Connector ignored a malformed resync_request from the receiver")
            return
        now = self._monotonic()
        if request.id in self._resync_served:
            return
        if self._last_resync is not None and now - self._last_resync < RESYNC_MIN_GAP_S:
            log.info("Connector deferred resync %s: one was sent %.0f s ago", request.id, now - self._last_resync)
            return
        self._resync_served[request.id] = None
        while len(self._resync_served) > RESYNC_SERVED_MEMORY:
            self._resync_served.popitem(last=False)
        self._last_resync = now
        self._enqueue_state(request.id)

    # ---- observability ------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self._settings.enabled,
            "queued": self._queued(),
            "dropped": self._queue.dropped,
            "last_attempt_at": self._last_attempt_at,
            "last_delivered_at": self._last_delivered_at,
            "failing_since": self._failing_since,
            "last_error": self._last_error,
        }

    def _report_health(self) -> None:
        if self._health is None:
            return
        with contextlib.suppress(Exception):
            if not self._settings.enabled:
                self._health.report_health(COMPONENT, "UNKNOWN", "off")
            elif self._failures:
                self._health.report_health(COMPONENT, "DEGRADED", f"receiver not accepting: {self._last_error}")
            else:
                self._health.report_health(COMPONENT, "OK", None)

    def _report_error(self, code: str, message: str) -> None:
        log.warning("Connector: %s", message)
        if self._errors is not None:
            with contextlib.suppress(Exception):
                self._errors.report(error_code=code, severity=SEVERITY_MEDIUM, component=COMPONENT, message=message)
