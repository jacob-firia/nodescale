# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Periodic structured telemetry emitters.

Each emitter has a pure ``collect() -> dict | None`` method that gathers a
payload from its source, and an ``emit_once()`` method that writes one INFO
log line on ``telemetry.<name>``. Failure isolation: one emitter raising
never stops the others; internal failures land in the ``logging.telemetry``
DEBUG channel without disturbing the producer.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import math
import os
import random
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, ClassVar

from src.core.alarms.use_cases.alarm_record import alarm_record, occurrence_severity
from src.core.observability.error_record import ErrorRecord
from src.core.observability.pack_telemetry import PACK_TELEMETRY
from src.core.observability.ports import TelemetryEmitter
from src.core.observability.severity import Severity
from src.infrastructure.errors.error_store import get_error_store
from src.mesh import ConnectionStatus

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

__all__ = [
    "AlarmCountedSetTelemetryEmitter",
    "AlarmEventTelemetryEmitter",
    "AlarmResender",
    "DeviceEventTelemetryEmitter",
    "MemoryTelemetryEmitter",
    "MeshNodeStatsTelemetryEmitter",
    "MeshStatsTelemetryEmitter",
    "PwrTelemetryEmitter",
    "SyncStatsTelemetryEmitter",
    "TelemetryEmitter",
]

_INTERNAL_LOG = logging.getLogger("logging.telemetry_emitters")
# Operational lines about the emitters themselves, in the human log format.
# Never a ``telemetry.*`` logger: those write bare envelopes to the cloud stream.
_LOG = logging.getLogger(__name__)

_SESSION_ID: str = str(uuid.uuid4())  # one per process; resets on restart
_SEQ = itertools.count(1)  # monotonic per process; single asyncio thread -> no lock


def _resolve_gateway_serial() -> str:
    """Resolve the gateway serial once at import. Degrade to a sentinel rather
    than crash module import if hardware/settings lookup fails."""
    try:
        from src.infrastructure.config import get_settings
        from src.infrastructure.providers.gateway.hardware_id import get_gateway_serial

        return get_gateway_serial(dev_override=get_settings().DEV_GATEWAY_SITE_NAME or None)
    except Exception:  # noqa: BLE001
        return "unknown"


_GATEWAY_SERIAL: str = _resolve_gateway_serial()


def _wrap_envelope(channel: str, data: dict) -> dict:
    """Wrap a raw telemetry payload in the routable cloud envelope.

    Pure read of module state + the passed dict -- never raises. ``seq`` is
    monotonic per process; ``session`` is stable for the process lifetime; both
    reset together on restart so cloud-side gap detection is unambiguous.
    """
    return {
        "stream": "telemetry",
        "channel": channel,
        "seq": next(_SEQ),
        "session": _SESSION_ID,
        "ts": datetime.now(UTC).isoformat(),
        "gateway_serial": _GATEWAY_SERIAL,
        "data": data,
    }


# Docker's journald log driver splits any stdout line longer than 16 KiB into
# partial journal entries. Fluent Bit forwards each piece as a record of its own,
# none of them parses as JSON, and the envelope is lost with nothing said — so a
# per-device channel goes dark on a large site once one line holds every device.
# An envelope that would be split is refused here instead, where it can
# be named. The formatter writes the envelope as compact JSON and nothing else
# (``src/cli/serve/run.py`` ``log_config``), so its serialized size is the line's.
_MAX_LINE_BYTES = 16 * 1024
_OVERSIZE_REPORTED: set[str] = set()  # channels already recorded — the edge, not every tick


def _serialized_bytes(envelope: dict[str, Any]) -> int:
    """Byte length of the line ``JsonPayloadFormatter`` will write for ``envelope``."""
    return len(json.dumps(envelope, separators=(",", ":"), default=str).encode())


def _report_oversize(channel: str, size: int) -> None:
    """Record the first refused envelope on a channel. Every later one on that
    channel is refused the same way; the seq gap it leaves is how the cloud sees them."""
    if channel in _OVERSIZE_REPORTED:
        return
    _OVERSIZE_REPORTED.add(channel)
    message = f"telemetry.{channel} envelope is {size} bytes; journald splits lines over {_MAX_LINE_BYTES}"
    _INTERNAL_LOG.warning("%s — refusing it", message)
    store = get_error_store()
    if store is not None:
        store.record(
            ErrorRecord(
                timestamp=time.time(),
                error_code="telemetry.envelope_oversize",
                severity=Severity.HIGH,
                component="telemetry",
                message=message,
                context={"channel": channel, "bytes": size, "limit": _MAX_LINE_BYTES},
            )
        )


def _safe_emit(channel: str, data: dict) -> None:
    """Emit one telemetry envelope on ``telemetry.<channel>``, the one path every
    emitter writes through. Never raises — an emitter must never disturb the
    producer (poll / ingest) that fired it."""
    try:
        envelope = _wrap_envelope(channel, data)
        size = _serialized_bytes(envelope)
        if size >= _MAX_LINE_BYTES:
            _report_oversize(channel, size)
            return
        logging.getLogger(f"telemetry.{channel}").info(envelope)
    except Exception as exc:  # noqa: BLE001
        _INTERNAL_LOG.debug("telemetry.%s emit failed: %s", channel, type(exc).__name__)


class _TelemetryEmitterBase:
    name: str
    interval_seconds: int

    def collect(self) -> dict | None:
        raise NotImplementedError

    def emit_once(self) -> None:
        try:
            payload = self.collect()
        except Exception as exc:  # noqa: BLE001
            _INTERNAL_LOG.debug("%s.collect failed: %s", self.name, type(exc).__name__)
            return
        if payload is None:
            return
        _safe_emit(self.name, payload)

    async def run_loop(self) -> None:
        """Fire ``emit_once`` every ``interval_seconds``. Cancellable."""
        while True:
            self.emit_once()
            await asyncio.sleep(self.interval_seconds)


class SyncStatsTelemetryEmitter(_TelemetryEmitterBase):
    """Drains sync counters from a ``SyncEventPortAdapter`` into the
    ``telemetry.sync_stats`` channel.

    Source must expose ``get_and_reset_counters() -> dict[str, int]``.
    """

    name = "sync_stats"
    interval_seconds = 60

    def __init__(self, counter_source) -> None:  # type: ignore[no-untyped-def]
        self._source = counter_source

    def collect(self) -> dict | None:
        if self._source is None:
            return None
        return self._source.get_and_reset_counters()


class MeshStatsTelemetryEmitter(_TelemetryEmitterBase):
    """Periodic mesh fleet rollup. Replaces the every-5s poll-cycle INFO line.

    ``snapshot_source`` is a callable returning a dict, or None to skip emission
    (the gateway hasn't published a snapshot yet).
    """

    name = "mesh_stats"
    interval_seconds = 60

    def __init__(self, snapshot_source: Callable[[], dict | None]) -> None:
        self._snapshot_source = snapshot_source

    def collect(self) -> dict | None:
        return self._snapshot_source()


class MemoryTelemetryEmitter(_TelemetryEmitterBase):
    """RSS / budget rollup. Replaces ad-hoc memory_watchdog WARNINGs."""

    name = "memory"
    interval_seconds = 60

    def __init__(self, budget_mb: int, watermark_pct: float = 0.9) -> None:
        self._budget_mb = budget_mb
        self._watermark = watermark_pct

    def collect(self) -> dict | None:
        try:
            import psutil  # local import keeps psutil optional at module load
        except ImportError:
            return None
        try:
            rss_bytes = psutil.Process(os.getpid()).memory_info().rss
        except Exception:  # noqa: BLE001
            return None
        rss_mb = round(rss_bytes / (1024 * 1024), 1)
        pct = round(rss_mb / self._budget_mb * 100, 1) if self._budget_mb > 0 else 0.0
        return {
            "rss_mb": rss_mb,
            "budget_mb": self._budget_mb,
            "pct": pct,
            "watermark_breached": pct >= self._watermark * 100,
        }


# ── Shared helpers for the domain-data emitters ──────────────────────────────


def _iso(value: Any) -> Any:
    """ISO-8601-serialize a datetime-like value; pass anything else through."""
    isoformat = getattr(value, "isoformat", None)
    return isoformat() if callable(isoformat) else value


# ── Per-device periodic snapshot emitters ─────────────────────────────────────


class _SnapshotTelemetryEmitter(_TelemetryEmitterBase):
    """Periodic per-device snapshot emitter, one envelope per device.

    ``snapshot_source`` returns the snapshot — its per-device records listed under
    ``records_key``, beside any snapshot-wide scalars — or ``None`` to skip this
    tick (nothing to report yet — no matching devices).

    Each record goes out as its own envelope, carrying the snapshot-wide scalars
    with it, because one line holding the whole site grows with the site until it
    crosses the journald split (see ``_MAX_LINE_BYTES``) and is lost. One device
    per line is bounded by the data model, not by the fleet. The cloud stores an
    envelope whose ``data`` carries a scalar ``node_id`` as one row keyed by
    it — the same row it would have fanned out of a list.
    """

    records_key: ClassVar[str]

    def __init__(self, snapshot_source: Callable[[], dict | None]) -> None:
        self._snapshot_source = snapshot_source

    def collect(self) -> dict | None:
        return self._snapshot_source()

    def emit_once(self) -> None:
        try:
            snapshot = self.collect()
        except Exception as exc:  # noqa: BLE001
            _INTERNAL_LOG.debug("%s.collect failed: %s", self.name, type(exc).__name__)
            return
        if not snapshot:
            return
        shared = {k: v for k, v in snapshot.items() if k != self.records_key}
        for record in snapshot.get(self.records_key) or []:
            _safe_emit(self.name, {**shared, **record})


class MeshNodeStatsTelemetryEmitter(_SnapshotTelemetryEmitter):
    """Per-node mesh reliability, one row per node per 10 minutes.

    Channel ``telemetry.mesh_node``. The ten-minute interval is the point of
    this emitter, not an arbitrary economy: each row is a closed window of
    per-node deltas, so the cloud can chart a node's reliability over weeks
    without the gateway keeping weeks of history on an SD card. It is also why
    the interval must not be shortened casually — the row count scales with
    node count divided by this number.

    Unlike the fleet ``mesh_stats`` channel (one rollup per minute, no node
    dimension), this history cannot be reconstructed after the fact: nothing
    on the gateway stores a per-node ten-minute series, so a window that is
    never emitted is simply gone.
    """

    name = "mesh_node"
    interval_seconds = 600
    records_key = "nodes"


# ── On-change emitters ────────────────────────────────────────────────────────
#
# A pack builds its own on the two bases here, ``_SnapshotTelemetryEmitter``
# for a periodic per-device snapshot (handed to the core as
# ``PackServices.telemetry_emitters``) and ``_OnChangeFeatureEmitter`` for one
# feature set's per-poll diff (subscribed to the mesh by the pack).


class _OnChangeFeatureEmitter:
    """Base for mesh-observer emitters that forward selected props from ONE
    feature set's per-poll diff. Matches ``register_update_callback``'s
    ``(node, update_data)`` signature; considers a diff only when a watched
    prop is present in it, and by default emits every such diff, so the
    firmware's own deadband gating carries through unchanged. A subclass whose
    feature set has no firmware-side gating overrides ``_gate`` to supply one."""

    name: str
    feature_set: str
    fields: tuple[str, ...]

    def __init__(self, resolve_node: Callable[[str], str]) -> None:
        self._resolve_node = resolve_node

    def on_node_update(self, node: Any, update_data: dict[str, Any]) -> None:
        try:
            feature = update_data.get(self.feature_set) if update_data else None
            if not isinstance(feature, dict):
                return
            picked = {k: feature[k] for k in self.fields if k in feature}
            if not picked:
                return
            mac = getattr(node, "mac", None)
            if mac is None:
                return
            data = self._gate(mac, picked)
            if data is None:
                return
            _safe_emit(self.name, {"node_id": self._resolve_node(mac), **data})
        except Exception as exc:  # noqa: BLE001
            _INTERNAL_LOG.debug("%s on_node_update failed: %s", self.name, type(exc).__name__)

    def _gate(self, mac: str, picked: dict[str, Any]) -> dict[str, Any] | None:  # noqa: ARG002 — hook contract; overrides key per-node state by mac
        """Decide whether this node's diff earns a row, and what the row carries.

        ``picked`` is the watched subset of the diff. Return the payload fields
        to ship, or ``None`` to absorb the update. The default ships the diff."""
        return picked


@dataclass
class _PwrNode:
    """What the pwr emitter remembers about one node, keyed by MAC."""

    latest: dict[str, Any] = field(default_factory=dict)  # merged watched state, raw
    alive: bool = True  # the node's status on its last poll was not OFFLINE
    emitted_at: float | None = None  # clock at the last row
    emitted: dict[str, Any] | None = None  # raw state the last row carried


class PwrTelemetryEmitter(_OnChangeFeatureEmitter):
    """Power state per node, deadbanded. Channel ``telemetry.pwr``.

    The gateway's own record of a battery pack's voltage history is an
    in-memory ring that a restart empties; the cloud's ``telemetry_events`` is
    keep-forever. A row here is therefore the evidence a dead battery pack is
    diagnosed from:
    how fast it fell and whether input was present while it happened.

    Two producers feed one per-node record. The poll observer
    (``on_node_update``) merges each ``pwr`` diff and decides whether the
    change itself earns a row. The timer (``run_loop`` → ``emit_once``) ships
    a snapshot of every live node whose last row is ≥ ``SNAPSHOT_SECONDS``
    old. The timer owns the periodic row because polls are differential and
    ``vBat``/``iBat``/``vIn`` carry a firmware deadband: a node whose readings
    sit inside it all night produces no ``pwr`` diff at all, and a snapshot
    that waited for one would be a gap exactly where the line should be flat.

    A diff earns a row, named in ``cause``, by any of:

    - **first** sight of a node this process lifetime;
    - a **deadband** step on ``vBat`` (≥ 0.1 V) or ``iBat`` (≥ 0.05 A), measured
      against the value last *emitted* for the node, not the previous poll, so
      a slow drift still crosses;
    - a **state** change in ``chgStat``, ``batSoc``, the row's staleness, or
      ``chgWhy`` outside ``CHGWHY_CHATTER``. The charge-paused bit brackets
      every pause the node's own load asks for and the two input-limit bits
      follow the input power poll to poll, so those ride along but never
      trigger; every other bit and field of the word does.

    The timer's row is ``periodic``. ``vIn`` and ``coprocAge`` ride along on every
    row but never trigger one: the first follows the input source all day, the
    second is a stopwatch.

    **Stale rows are shipped as stale.** Every ``pwr.*`` value is ``coprocAge``
    seconds old; a row whose coprocessor is dead serves the same numbers
    indefinitely while ``batSoc`` (computed by the main processor) drifts on them.
    ``coprocAge`` above ``STALE_SECONDS``, or never-answered, makes the row
    ``stale: true``; while stale, the deadband and state rules are off —
    frozen inputs cannot step and a drifting SoC is not a measurement — and
    only the periodic snapshot ships, tagged. The transition in or out of
    stale is itself a state row. Pre-7.0 firmware has no ``coprocAge``; ``stale``
    is ``null`` there and the cloud cannot tell.

    **Sentinels are nulled at the wire.** ``vIn`` 65.534 is the firmware's
    invalid-reading marker, not a voltage; ``coprocAge`` 0xFFFFFFFF means the coprocessor has
    never answered this boot. A consumer plotting input voltage or averaging
    link age reads ``null`` there, not a number.

    Each row carries the node's *merged* watched state (diffs are partial).
    A node the gateway has marked OFFLINE gets no periodic row: its last state
    is already on the wire, and its absence from this channel is the signal —
    ``offline`` and the board's link alarm name it in ``alarm_event``. Per-node
    state is one small record keyed by MAC; the fleet bounds it.
    """

    name = "pwr"
    feature_set = "pwr"
    fields = ("vBat", "iBat", "vIn", "chgStat", "chgWhy", "batSoc", "coprocAge")
    interval_seconds = 60  # the timer's tick; SNAPSHOT_SECONDS is the row cadence

    DEADBAND: ClassVar[dict[str, float]] = {"vBat": 0.1, "iBat": 0.05}
    STATE_FIELDS: ClassVar[tuple[str, ...]] = ("chgStat", "chgWhy", "batSoc")
    SNAPSHOT_SECONDS: ClassVar[float] = 300.0
    STALE_SECONDS: ClassVar[int] = 300  # pwr.coprocAge: ">300 s = stale" (features_desc)
    COPROC_AGE_NEVER: ClassVar[int] = 0xFFFFFFFF  # pwr.coprocAge: coprocessor never answered this boot
    VIN_INVALID: ClassVar[float] = 65.534  # the firmware's invalid-reading sentinel for vIn
    # chgWhy bits that flip in normal operation and say nothing new: the input
    # voltage and input current limit bits (3, 4) follow the input power; the
    # charge-paused bit (11) brackets every pause the node's load asks for.
    CHGWHY_CHATTER: ClassVar[int] = (1 << 3) | (1 << 4) | (1 << 11)

    def __init__(
        self,
        resolve_node: Callable[[str], str],
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(resolve_node)
        self._clock = clock
        self._nodes: dict[str, _PwrNode] = {}

    # ── poll observer ───────────────────────────────────────────────────────

    def on_node_update(self, node: Any, update_data: dict[str, Any]) -> None:
        # Every poll, answered or not, reaches here with the node's status
        # already settled; that status is the liveness the timer honours.
        mac = getattr(node, "mac", None)
        rec = self._nodes.get(mac) if mac is not None else None
        if rec is not None:
            rec.alive = getattr(node, "status", None) != ConnectionStatus.OFFLINE
        super().on_node_update(node, update_data)

    def _gate(self, mac: str, picked: dict[str, Any]) -> dict[str, Any] | None:
        rec = self._nodes.setdefault(mac, _PwrNode())  # a pwr diff means the poll was answered
        rec.latest.update(picked)
        cause = self._cause(rec)
        if cause is None:
            return None
        return self._row(rec, cause, self._clock())

    def _cause(self, rec: _PwrNode) -> str | None:
        if rec.emitted is None:
            return "first"
        ref = rec.emitted
        stale = self._staleness(rec.latest)
        if stale != self._staleness(ref):
            return "state"
        if stale:
            return None
        for name, band in self.DEADBAND.items():
            if name in rec.latest and _stepped(rec.latest[name], ref.get(name), band):
                return "deadband"
        for name in self.STATE_FIELDS:
            if name in rec.latest and self._state_key(name, rec.latest[name]) != self._state_key(name, ref.get(name)):
                return "state"
        return None

    def _state_key(self, name: str, value: Any) -> Any:
        if name == "chgWhy" and isinstance(value, int):
            return value & ~self.CHGWHY_CHATTER
        return value

    # ── timer ───────────────────────────────────────────────────────────────

    def emit_once(self) -> None:
        now = self._clock()
        for mac, rec in self._nodes.items():
            if not rec.alive or rec.emitted_at is None or now - rec.emitted_at < self.SNAPSHOT_SECONDS:
                continue
            try:
                _safe_emit(self.name, {"node_id": self._resolve_node(mac), **self._row(rec, "periodic", now)})
            except Exception as exc:  # noqa: BLE001
                _INTERNAL_LOG.debug("%s snapshot failed for %s: %s", self.name, mac, type(exc).__name__)

    async def run_loop(self) -> None:
        """Fire ``emit_once`` every ``interval_seconds``. Cancellable."""
        while True:
            self.emit_once()
            await asyncio.sleep(self.interval_seconds)

    # ── the row ─────────────────────────────────────────────────────────────

    def _row(self, rec: _PwrNode, cause: str, now: float) -> dict[str, Any]:
        rec.emitted_at = now
        rec.emitted = dict(rec.latest)
        row = dict(rec.latest)
        if row.get("coprocAge") == self.COPROC_AGE_NEVER:
            row["coprocAge"] = None
        v_in = row.get("vIn")
        if isinstance(v_in, int | float) and abs(v_in - self.VIN_INVALID) < 5e-4:
            row["vIn"] = None
        return {**row, "stale": self._staleness(rec.latest), "cause": cause}

    def _staleness(self, state: dict[str, Any]) -> bool | None:
        """``True``/``False`` from ``coprocAge``; ``None`` when the node does not report it."""
        age = state.get("coprocAge")
        if not isinstance(age, int | float):
            return None
        return age == self.COPROC_AGE_NEVER or age > self.STALE_SECONDS


def _stepped(value: Any, reference: Any, band: float) -> bool:
    """Whether ``value`` has moved at least ``band`` from ``reference``.

    A missing or non-numeric reference counts as a step: the emitter has no
    honest baseline for that field, so it ships rather than guesses."""
    if not isinstance(value, int | float) or not isinstance(reference, int | float):
        return True
    return abs(value - reference) >= band


# ── Device-event and alarm-transition emitters (device_event, alarm_event) ────


class DeviceEventTelemetryEmitter:
    """One ``telemetry.device_event`` envelope per FEED-WORTHY DeviceEvent.

    An additional observer on the DeviceEventRing, beside the log emitter —
    the log line serves search, this envelope becomes a queryable cloud row
    (the console's "Recent activity" feed reads them newest-first).

    Only an ALLOWLIST of event kinds ships. The ring's bread and butter is
    per-property sync chatter (``property_sent`` / ``property_synced`` fire on
    every write, thousands per hour during commissioning), which is telemetry
    nobody reads as "activity" and which would bloat a keep-forever cloud
    table. What ships is the exceptional: commands entering and failing,
    properties giving up, and the kinds the composed packs add
    (``PackRegistration.feed_events``), each line with the fields its pack
    gives it from the event. Everything else still reaches the ring
    and the log pipe exactly as before.

    Kinds are compared by their string VALUE so this module needs no import
    from core; a unit test cross-checks every allowlist entry against
    ``EventKind`` so a renamed kind fails the build instead of silently
    dropping out of the feed.

    Three screens run inside the allowlist, because an allowed kind is not
    always something a person did or needs to know:

    - **Reconciliation is dropped.** A ``command_issued`` whose source is
      ``sync`` is the gateway keeping its own records — recording the
      settings a device already has when it first appears, re-queueing writes
      for a device that came back. On a gateway restart it arrives once per
      setting per device, so shipping it filled the feed with "Command
      started" rows for commands nobody started. Only that kind is screened:
      ``property_stuck``, and any kind of a pack's the sync machinery
      notices, is also filed with source ``sync``, and those are exactly the
      warnings a person has to see.
    - **A command ships once, not once per target.** CommandService emits one
      event per target device, and the property writes it drives emit their
      own ``command_issued`` beneath it. The envelope goes out for the first
      target event of each (command, kind) and names every target in
      ``targets``; the per-target repeats and the child writes stay local.
    - **A quiet command ships as the event it records.** A pack names the
      commands (``PackRegistration.feed_quiet_commands``) whose
      ``command_issued`` and a later event of the pack's describe one act,
      where only the later event says what was done; the command's own line
      stays local.

    Every envelope also names the device — ``node_id`` (the id the
    dashboard's device pages are keyed by) and ``device_name`` — through the
    ``identity`` lookup, so a reader is never handed a MAC to decode.
    """

    name = "device_event"

    _FEED_KINDS: ClassVar[frozenset[str]] = frozenset(
        {
            "command_issued",
            "command_cancelled",
            "command_failed",
            "property_error",
            "property_stuck",
        }
    )

    _COMMAND_LIFECYCLE_KINDS: ClassVar[frozenset[str]] = frozenset(
        {"command_issued", "command_cancelled", "command_failed"}
    )

    # A command naming more devices than this still reports its full count in
    # `target_count`; only the named list is cut, so one envelope stays small.
    _TARGET_CAP: ClassVar[int] = 100

    # (command, kind) pairs already shipped. Per-target events of one command
    # arrive back to back, so a short memory is enough, and a bound keeps it
    # from growing for the life of the process.
    _SHIPPED_CAP: ClassVar[int] = 512

    def __init__(self, identity: Callable[[str], tuple[str | None, str | None]] | None = None) -> None:
        self._identity = identity or (lambda _device_id: (None, None))
        self._shipped: OrderedDict[tuple[str, str], None] = OrderedDict()

    def on_device_event(self, event: Any) -> None:
        """Ring observer — synchronous, never raises into the producer."""
        try:
            data = self._envelope(event)
            if data is not None:
                _safe_emit(self.name, data)
        except Exception as exc:  # noqa: BLE001
            _INTERNAL_LOG.debug("device_event emit failed: %s", type(exc).__name__)

    def _envelope(self, event: Any) -> dict[str, Any] | None:
        kind = getattr(event.event_kind, "value", str(event.event_kind))
        pack_events = PACK_TELEMETRY.feed_events()
        if kind not in self._FEED_KINDS and kind not in pack_events:
            return None
        source_kind = getattr(event.source_kind, "value", None)
        if kind == "command_issued" and source_kind == "sync":
            return None

        request_id = getattr(event, "request_id", None)
        value = getattr(event, "value", None)
        summary = (
            value
            if kind in self._COMMAND_LIFECYCLE_KINDS and isinstance(value, dict) and "command_kind" in value
            else None
        )
        is_command_child = isinstance(request_id, str) and request_id.startswith("cmd:")
        if kind == "command_issued" and summary is None and is_command_child:
            return None
        if summary is not None:
            if kind == "command_issued" and summary["command_kind"] in PACK_TELEMETRY.quiet_commands():
                return None
            if request_id and not self._first_of(request_id, kind):
                return None

        node_id, device_name = self._identity(event.device_id)
        data: dict[str, Any] = {
            "event_id": str(event.event_id),
            "event_kind": kind,
            "device_id": event.device_id,
            "node_id": node_id,
            "device_name": device_name,
            "feature_set": event.feature_set,
            "property_name": event.property_name,
            "source_kind": source_kind,
            "source_actor": event.source_actor,
            "outcome": getattr(event.outcome, "value", None),
            "message": event.message,
            "request_id": request_id,
        }
        if summary is not None:
            targets = tuple(summary.get("targets") or ())
            data["command_kind"] = summary["command_kind"]
            # The parameters a pack names for its commands' summaries, in the
            # order the summary holds them, never over a core field.
            for key, value in summary.items():
                if key not in ("command_kind", "targets") and key not in data:
                    data[key] = value
            data["target_count"] = len(targets)
            data["targets"] = [self._named(t) for t in targets[: self._TARGET_CAP]]
        pack_fields = pack_events.get(kind)
        if pack_fields is not None:
            self._add_pack_fields(data, pack_fields, event)
        return data

    @staticmethod
    def _add_pack_fields(data: dict[str, Any], pack_fields: Callable[[Any], Mapping[str, Any]], event: Any) -> None:
        """Add what the event's pack gives its line, after the core's fields and never over one.

        A pack's fields that fail to build cost only themselves: the line ships
        with the core's."""
        try:
            extra = pack_fields(event)
        except Exception as exc:  # noqa: BLE001
            _INTERNAL_LOG.debug("device_event pack fields failed: %s", type(exc).__name__)
            return
        for name, field_value in extra.items():
            data.setdefault(name, field_value)

    def _first_of(self, request_id: str, kind: str) -> bool:
        key = (request_id, kind)
        if key in self._shipped:
            return False
        self._shipped[key] = None
        if len(self._shipped) > self._SHIPPED_CAP:
            self._shipped.popitem(last=False)
        return True

    def _named(self, target: str) -> dict[str, str | None]:
        node_id, name = self._identity(target)
        return {"node_id": node_id or target, "name": name}


class AlarmEventTelemetryEmitter:
    """One ``telemetry.alarm_event`` envelope per alarm TRANSITION, pre-derived.

    A new emitter *category* — unlike the periodic and mesh-diff emitters, this
    subscribes to AlarmManager *domain* transitions (post-classification) as an
    alarm-transition listener (``AlarmRegistry.add_transition_listener``). It
    puts every subsystem's trip / re-trip / escalation / RTN / ack on the wire
    with severity + human label already derived, so the cloud never
    re-interprets firmware bits.

    Mechanics that shape this design:

    - The alarm manager calls ``on_transition`` **synchronously inside** the
      transition, with the live ``AlarmState``. It stays O(1) (it reads live
      state and emits one line — no async work). A line it cannot build raises
      to the alarm manager, which logs it at ERROR with its traceback and
      carries on with the transition.
    - Only 3 event types exist (``alarm_triggered`` / ``alarm_cleared`` /
      ``alarm_acknowledged``). ``retrip`` vs ``escalation`` is **derived here**
      from ``occurrence_count`` + a per-key severity cache this emitter owns.
    - A listener is not told of transitions made before it was added, and
      boot-time transitions fire before this emitter is wired — so on registration
      the emitter **snapshots ``AlarmManager.active_alarms`` directly** and emits
      a ``snapshot`` marker per active alarm. Alarms
      live in memory only, so after a restart this is how a reader learns which
      alarms are still open. ``emit_state`` writes it.

    ``emit_state`` also serves a resend of the whole alarm state, asked for by
    the cloud when its alarm list falls short of the gateway's count, or sent
    on a slow timer as a backup. A resend writes the same lines as the boot
    snapshot plus ``resync_id`` — the cloud's request id passed through, or the
    timer's own — so a reader can tell a resend from a boot and find where it
    ends. A boot or live line has no ``resync_id`` key at all.

    Identity is ``(node_id, feature_set, alarm_id)`` — the raw firmware bit,
    matching the subsystem-aware AlarmManager key.

    ``counted`` says whether the alarm's device counts toward the site at the
    moment the line is sent — the gateway's own rule (``alarm_scope``), so the
    cloud never re-derives it. It is a fact about the device, not about whether
    this alarm is open: an ``rtn`` on an in-service device says ``true``. A
    device taken out of service mid-alarm sends no line of its own, so its later ``rtn`` and
    ``ack`` carry ``false``. Listeners run synchronously inside the
    transition, after the poll that caused it has been merged into the node, so
    the value is right for the poll that produced the line. The field is
    omitted when no ``in_scope`` lookup was given, or when the lookup fails; a
    reader treats a missing ``counted`` as counted.

    Every line also carries the alarm's state and times, so a reader that
    missed the line which opened the alarm can still say "since when":
    ``started_at`` (first occurrence this process saw; a retrip keeps it),
    ``tripped_at`` (start of the current occurrence — the same value on its
    trip, rtn and ack lines, moved only by a retrip), ``returned_to_normal`` +
    ``rtn_at``, and ``acknowledged`` + ``acknowledged_at``. Times are the
    gateway's UTC clock at the poll that saw the change, ISO-8601 with an
    offset; they are for display, and ordering stays ``(session, seq)``. Alarms
    live in memory only, so after a restart the times restart at the first poll
    that sees the alarm. An alarm first seen already returned has no real start:
    its ``started_at`` equals its ``rtn_at``. ``acknowledged: true`` on an
    ``rtn`` line is a system clear (reconciliation or the offline alarm's
    auto-clear), after which the alarm is gone. Who acknowledged is not sent:
    a user id stays off the telemetry rail.
    """

    name = "alarm_event"
    _SEVERITY_RANK: ClassVar[dict[str, int]] = {"info": 0, "warning": 1, "critical": 2}

    def __init__(
        self,
        alarm_registry: Any,
        identity: Callable[[str], tuple[str | None, str | None]] | None = None,
        *,
        in_scope: Callable[[str], bool] | None = None,
    ) -> None:
        self._registry = alarm_registry
        # Names the device on each envelope, so the cloud can say which device
        # without holding a roster of its own. Optional: no lookup, no name.
        self._identity = identity or (lambda _node_id: (None, None))
        # Whether a node counts toward the site, asked once per line. Must
        # stay O(1): it runs inside the alarm transition.
        self._in_scope = in_scope
        # Last severity emitted per (node_id, feature_set, alarm_id); owned
        # here because AlarmState has no severity field to diff against.
        self._severity_by_key: dict[tuple[str, str, int], str] = {}

    def register(self) -> bool:
        """Subscribe to alarm transitions and emit boot ``snapshot`` markers.

        Returns whether the registry now holds the listener. The composition
        root asserts this (a failure to wire a late emitter is otherwise
        logged and skipped)."""
        self._registry.add_transition_listener(self.on_transition)
        self.emit_state()
        return self.on_transition in self._registry.transition_listeners()

    # ── alarm state ──────────────────────────────────────────────────────────

    def emit_state(self, resync_id: str | None = None) -> int:
        """Emit one ``snapshot`` line per alarm that has not returned to normal.

        Returns the number of lines sent. ``resync_id`` tags every line of a
        resend; the boot snapshot passes none and its lines carry no such key.
        Synchronous and never raises: each line takes its ``seq`` as it is
        written, so no other line can land between them.

        Each alarm is guarded on its own. One alarm whose line cannot be built
        costs only that line; the rest of the restatement still goes out, which
        is the point of a resend."""
        sent = 0
        failed = 0
        try:
            managers = list(self._registry.all_managers().values()) if self._registry is not None else []
        except Exception as exc:  # noqa: BLE001
            _INTERNAL_LOG.warning("alarm_event state snapshot could not list alarms: %s", type(exc).__name__)
            return 0
        for manager in managers:
            for alarm in list(manager.active_alarms.values()):
                if alarm.returned_to_normal:
                    # Left out on purpose. A reader folds every ``snapshot``
                    # line as an opening transition, whatever its flags say,
                    # so sending an alarm that has already cleared would
                    # reopen it there and could raise a first alert for an
                    # alarm that is over. No site count includes it either:
                    # only alarms that have not returned to normal count.
                    continue
                try:
                    self._emit(alarm, "snapshot", resync_id=resync_id)
                except Exception as exc:  # noqa: BLE001
                    failed += 1
                    _INTERNAL_LOG.debug("alarm_event snapshot line failed: %s", type(exc).__name__)
                    continue
                sent += 1
        if failed:
            _INTERNAL_LOG.warning("alarm_event state snapshot skipped %d of %d alarms", failed, sent + failed)
        return sent

    # ── transition listener (synchronous, O(1)) ──────────────────────────────

    def on_transition(self, event_type: str, alarm: Any) -> None:
        """Emit one line for an alarm transition; the alarm manager calls this."""
        if event_type == "alarm_triggered":
            transition = self._classify_trigger(alarm)
        elif event_type == "alarm_cleared":
            transition = "rtn"
        elif event_type == "alarm_acknowledged":
            transition = "ack"
        else:
            return
        self._emit(alarm, transition)
        if transition == "ack":
            self._severity_by_key.pop(self._key(alarm), None)

    @staticmethod
    def _key(alarm: Any) -> tuple[str, str, int]:
        return (alarm.node_id, alarm.feature_set, alarm.alarm_id)

    def _classify_trigger(self, alarm: Any) -> str:
        """Distinguish trip / retrip / escalation for an ``alarm_triggered`` event.

        ``alarm_triggered`` comes for both a brand-new alarm
        (``occurrence_count == 1``) and a re-trigger after RTN
        (``occurrence_count`` incremented). Escalation = a re-trigger whose
        severity rose above the last severity we emitted for this key.

        A cached ``prev`` severity is the record that the cloud has already seen a
        trip/snapshot for this key. Its absence on a re-trigger means the first
        occurrence was a *recovered* alarm (RTN with no prior ACTIVE — created
        already-cleared, so it reached the cloud only as an ``rtn``, which does not
        seed this cache): the cloud has never seen this key active, so its first
        visible signal must be a ``trip``, not a ``retrip`` that dangles with no
        antecedent. Both escalation and retrip therefore gate on
        ``prev is not None``."""
        key = self._key(alarm)
        severity = occurrence_severity(alarm)
        prev = self._severity_by_key.get(key)
        self._severity_by_key[key] = severity
        if prev is not None and self._SEVERITY_RANK.get(severity, 0) > self._SEVERITY_RANK.get(prev, 0):
            return "escalation"
        if prev is not None and alarm.occurrence_count > 1:
            return "retrip"
        return "trip"

    def _emit(self, alarm: Any, transition: str, *, resync_id: str | None = None) -> None:
        # The ids, label, tier, state and times every outward wire shares, so each line stands alone.
        data = alarm_record(alarm, occurrence_severity(alarm))
        if transition == "snapshot":
            # Seed the cache so a later re-trip can detect escalation across boot.
            self._severity_by_key.setdefault(self._key(alarm), data["severity"])
        data["device_name"] = self._identity(alarm.node_id)[1]
        data["transition"] = transition
        data["sensor_error"] = bool(getattr(alarm, "has_sensor_error", False))
        data["causality"] = alarm.causality
        counted = self._counted(alarm.node_id)
        if counted is not None:
            data["counted"] = counted
        if resync_id is not None:
            data["resync_id"] = resync_id
        _safe_emit(self.name, data)

    def _counted(self, node_id: str) -> bool | None:
        if self._in_scope is None:
            return None
        try:
            return bool(self._in_scope(node_id))
        except Exception as exc:  # noqa: BLE001 — a scope lookup must never cost the line
            _INTERNAL_LOG.debug("alarm_event in_scope failed: %s", type(exc).__name__)
            return None


class AlarmCountedSetTelemetryEmitter:
    """``telemetry.alarm_counted_set``: the UUIDs of every alarm the site counts.

    ``alarm_event`` says what changed; this restates the whole counted set, so
    the cloud's alarm list shows exactly what the gateway counts. It also carries
    the changes no alarm line announces — a device taken out of or put back in
    service, a device commissioned or removed — and repairs anything the cloud
    missed. The set is ``counted_alarm_uuids``, the device alarms the heartbeat's
    ``alarm_annunciated_count`` tallies plus the gateway's site alarms, so
    its length is that number plus the site alarms up. The cloud flags a list
    only when it holds fewer alarms than the count, never more.

    Payload per line: ``{snapshot_id, part, parts, alarm_uuids}``. A snapshot of
    more than ``UUIDS_PER_PART`` UUIDs is split into parts that share one
    ``snapshot_id``, numbered from 1; the cloud applies it only when every part
    has arrived. An empty set is one part with ``alarm_uuids: []`` — "no alarms"
    is stated, not implied. At 39 bytes a UUID on the line, a full part is about
    8 KB, half the 16 KB a journald line holds.

    **Cadence.** ``tick`` runs every ``check_seconds``. It sends a snapshot when
    ``interval_seconds`` have passed since the last one, or when something
    marked the set dirty and the recomputed set differs from the last one sent.
    A dirty tick whose set is unchanged sends nothing. The triggers only mark the
    set dirty and never compute it: mesh update callbacks run in no fixed order,
    so this one can fire before the poll has been merged into the node and would
    read the old mode, and one sweep can move hundreds of alarms, which becomes
    one line a second instead of hundreds.

    Triggers, wired by the composition root: every alarm transition (an
    alarm-transition listener, added after the ``alarm_event`` emitter's, so it
    runs after it); a poll diff carrying a property a pack names in
    ``PackRegistration.alarm_scope_properties`` (one that takes a device out of
    service or puts it back, read from what the device reports, never from what
    was written to it); and any ``NodeConfig`` put or delete. Whatever they
    miss, the minute snapshot corrects.

    **Order.** All parts of one snapshot are written in one synchronous loop.
    ``seq`` is a process counter on a single asyncio thread, so no other line can
    take a ``seq`` between them, and every part comes after the alarm line that
    made the set dirty. If a part were ever refused as oversize, the snapshot is
    incomplete, the cloud discards it, and the next one corrects it.
    """

    name = "alarm_counted_set"
    interval_seconds = 60
    check_seconds = 1
    UUIDS_PER_PART: ClassVar[int] = 200

    def __init__(
        self,
        collect: Callable[[], list[str]],
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._collect = collect
        self._clock = clock
        self._dirty = False
        self._last_sent: list[str] | None = None
        self._last_sent_at: float | None = None

    def mark_dirty(self, *_args: Any) -> None:
        """Note that the set may have changed. O(1); fits every trigger's signature."""
        self._dirty = True

    def on_node_update(self, node: Any, update_data: Any) -> None:  # noqa: ARG002 — mesh callback contract
        """Mark dirty when a poll diff reports a property a pack names in ``alarm_scope_properties``."""
        try:
            if not isinstance(update_data, dict):
                return
            for feature_set, prop_name in PACK_TELEMETRY.scope_properties():
                reported = update_data.get(feature_set)
                if isinstance(reported, dict) and prop_name in reported:
                    self._dirty = True
                    return
        except Exception as exc:  # noqa: BLE001
            _INTERNAL_LOG.debug("%s on_node_update failed: %s", self.name, type(exc).__name__)

    def tick(self) -> None:
        """One pass: send a snapshot if one is due or the set changed. Never raises."""
        try:
            now = self._clock()
            due = self._last_sent_at is None or now - self._last_sent_at >= self.interval_seconds
            if not due and not self._dirty:
                return
            try:
                uuids = sorted(self._collect())
            except Exception as exc:  # noqa: BLE001
                # Stay dirty: the next tick tries again.
                _INTERNAL_LOG.debug("%s collect failed: %s", self.name, type(exc).__name__)
                return
            self._dirty = False
            if not due and uuids == self._last_sent:
                return
            self._send(uuids)
            self._last_sent = uuids
            self._last_sent_at = now
        except Exception as exc:  # noqa: BLE001
            _INTERNAL_LOG.debug("%s tick failed: %s", self.name, type(exc).__name__)

    def send_now(self, resync_id: str | None = None) -> int:
        """Send the set at once, due or not, and return the number of parts.

        A resend calls this straight after its alarm lines, in the same
        synchronous block, so the set's ``seq`` is above every line it
        follows. The minute restarts from here, so no duplicate set follows a
        second later. Raises if the collect raises, and leaves the set dirty
        so the next tick tries again."""
        try:
            uuids = sorted(self._collect())
        except Exception:
            self._dirty = True
            raise
        parts = self._send(uuids, resync_id)
        self._last_sent = uuids
        self._last_sent_at = self._clock()
        self._dirty = False
        return parts

    def _send(self, uuids: list[str], resync_id: str | None = None) -> int:
        size = self.UUIDS_PER_PART
        chunks = [uuids[i : i + size] for i in range(0, len(uuids), size)] or [[]]
        snapshot_id = str(uuid.uuid4())
        for part, chunk in enumerate(chunks, start=1):
            data: dict[str, Any] = {
                "snapshot_id": snapshot_id,
                "part": part,
                "parts": len(chunks),
                "alarm_uuids": chunk,
            }
            if resync_id is not None:
                data["resync_id"] = resync_id
            _safe_emit(self.name, data)
        return len(chunks)

    async def run_loop(self) -> None:
        """``tick`` every ``check_seconds``. Cancellable."""
        while True:
            self.tick()
            await asyncio.sleep(self.check_seconds)


class AlarmResender:
    """Resends the whole alarm state: every open alarm, then the counted set.

    The gateway tells the cloud about alarms when they change, and alarms live
    in memory only, so a line the cloud lost is not sent again until
    gateway-server restarts. The cloud can see its alarm list is short (its
    count falls below the heartbeat's), so it asks for a resend in its reply to
    the heartbeat; the sidecar passes the request to ``handle_request``. A slow
    timer resends on its own as a backup, for the loss a count cannot see — a
    lost escalation leaves the count equal. Boot is the third way in: the
    alarm-event emitter's own snapshot at registration, which this object
    counts as its first resend.

    A resend writes ``emit_state`` lines and then one counted set, both tagged
    with the same ``resync_id``: the cloud's id passed through, or
    ``hourly-<uuid4>`` from the timer. Alarms that have returned to normal are
    not sent, as on boot; ``emit_state`` says why.

    **One synchronous block.** ``resend`` never awaits. Every line takes its
    ``seq`` as it is written, live transitions reach the emitter on the same
    event-loop thread, and the resync route is an ``async def`` handler (a plain
    ``def`` would run in a worker thread). So the resend's lines and its set
    take one unbroken run of ``seq`` values, no live trip, clear or
    acknowledgement can land between them, and the set's ``seq`` is above every
    line it restates. Making any of this async would break that.

    **What a request answers.** ``sent``; ``already_served`` for an id served
    before (this process remembers the last ``SERVED_MEMORY`` ids); ``deferred``
    with ``retry_after_s`` inside ``MIN_GAP_SECONDS`` of the last resend of any
    kind, without consuming the id, so the cloud's next beat repeats it and is
    served then; ``ignored`` when ``alarms`` is not asked for. Unknown domains
    are listed and logged, never refused, so a newer cloud can ask for more.

    The served ids live in process memory only. A restart forgets them, which
    costs at most one duplicate resend if the cloud repeats an id; the restart
    has already sent its boot snapshot, so the cloud usually stops asking.

    **Cost.** One resend is about 0.7 KB a line per open alarm plus one set
    part. The floor caps a cloud that mints a fresh id every beat at twelve
    resends an hour. ``interval_seconds=0`` switches the timer off
    (``ALARM_RESEND_INTERVAL_S``); requests are still served.
    """

    name = "alarm_resend"
    KNOWN_DOMAINS: ClassVar[frozenset[str]] = frozenset({"alarms"})
    MIN_GAP_SECONDS: ClassVar[int] = 300
    SERVED_MEMORY: ClassVar[int] = 32

    def __init__(
        self,
        events: Any,
        counted_set: Any | None,
        *,
        interval_seconds: int = 3600,
        jitter_seconds: float = 300,
        clock: Callable[[], float] = time.monotonic,
        rng: Callable[[], float] = random.random,
        new_hourly_id: Callable[[], str] | None = None,
    ) -> None:
        self._events = events
        self._counted_set = counted_set
        self._interval_seconds = interval_seconds
        # Gateways restarted together by a fleet update would otherwise all
        # resend in the same minute of every hour.
        self._jitter_seconds = jitter_seconds
        self._clock = clock
        self._rng = rng
        self._new_hourly_id = new_hourly_id or (lambda: f"hourly-{uuid.uuid4()}")
        # Built right after the alarm-event emitter registers, so this is the
        # boot snapshot: the first resend the floor and the hour count from.
        self._last_at = clock()
        self._served: OrderedDict[tuple[str, str], None] = OrderedDict()
        self._stopping = False

    def resend(self, resync_id: str) -> tuple[int, int]:
        """Send every open alarm, then the counted set. Returns ``(lines, parts)``.

        Synchronous on purpose (see the class docstring). A counted-set failure
        costs the set, not the lines: the set is marked dirty and its own loop
        sends it within a second."""
        lines = self._events.emit_state(resync_id)
        parts = 0
        if self._counted_set is not None:
            try:
                parts = self._counted_set.send_now(resync_id)
            except Exception as exc:  # noqa: BLE001 — the lines are already out
                self._counted_set.mark_dirty()
                _INTERNAL_LOG.debug("%s counted set failed: %s", self.name, type(exc).__name__)
        self._last_at = self._clock()
        return lines, parts

    def handle_request(self, request_id: str, domains: list[str]) -> dict[str, Any]:
        """Answer one resync request from the cloud. Synchronous; never awaits."""
        ignored = sorted(set(domains) - self.KNOWN_DOMAINS)
        if ignored:
            _LOG.warning("Resync request %s asks for unknown domains %s; ignoring them", request_id, ignored)
        result: dict[str, Any] = {
            "resync_id": request_id,
            "status": "sent",
            "alarm_lines": 0,
            "counted_set_parts": 0,
            "ignored_domains": ignored,
            "retry_after_s": None,
        }
        key = ("alarms", request_id)
        since_last = self._clock() - self._last_at
        if "alarms" not in domains:
            result["status"] = "ignored"
        elif key in self._served:
            result["status"] = "already_served"
        elif since_last < self.MIN_GAP_SECONDS:
            result["status"] = "deferred"
            result["retry_after_s"] = math.ceil(self.MIN_GAP_SECONDS - since_last)
        else:
            result["alarm_lines"], result["counted_set_parts"] = self.resend(request_id)
            self._served[key] = None
            while len(self._served) > self.SERVED_MEMORY:
                self._served.popitem(last=False)
        _LOG.info(
            "Resync request %s: %s (%d alarm lines, %d counted-set parts)",
            request_id,
            result["status"],
            result["alarm_lines"],
            result["counted_set_parts"],
        )
        return result

    def tick_hourly(self) -> None:
        """Resend if ``interval_seconds`` have passed since the last resend of any kind."""
        if self._interval_seconds <= 0 or self._clock() - self._last_at < self._interval_seconds:
            return
        resync_id = self._new_hourly_id()
        lines, parts = self.resend(resync_id)
        _LOG.info("Hourly alarm resend %s (%d alarm lines, %d counted-set parts)", resync_id, lines, parts)

    def stop(self) -> None:
        """Ask ``run_loop`` to end at the top of its next pass."""
        self._stopping = True

    async def run_loop(self) -> None:
        """Sleep until the next resend is due, plus jitter, then tick. Cancellable.

        Measured from the last resend of any kind, so a requested resend
        re-arms the hour. ``asyncio.sleep`` rather than the core clock's sleep,
        as the sibling loops do: the test clock's sleep returns at once and
        would spin this loop hot."""
        if self._interval_seconds <= 0:
            return
        while not self._stopping:
            due_in = self._last_at + self._interval_seconds - self._clock()
            await asyncio.sleep(max(1.0, due_in) + self._rng() * self._jitter_seconds)
            if self._stopping:
                return
            try:
                self.tick_hourly()
            except Exception as exc:  # noqa: BLE001 — one failed pass must not end the timer
                _INTERNAL_LOG.debug("%s tick failed: %s", self.name, type(exc).__name__)
