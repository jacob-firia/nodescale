# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SyncEventPortAdapter — implements SyncEventPort by writing to DeviceEventRing.

Stamps each emission with a fresh UUID and UTC timestamp. Swallows internal
exceptions so a broken ring never breaks the write path.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from src.core.observability.use_cases.device_event import DeviceEvent
from src.core.observability.use_cases.event_kind import EventKind
from src.core.shared.clock import now

if TYPE_CHECKING:
    from src.core.observability.use_cases.device_event_ring import DeviceEventRing
    from src.core.observability.use_cases.event_kind import Outcome
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )

log = logging.getLogger(__name__)

_COUNTER_BUCKETS = {
    EventKind.PROPERTY_SENT: "fire_and_forget_count",
    EventKind.PROPERTY_SYNCED: "synced_count",
    EventKind.PROPERTY_ERROR: "not_synced_count",
    EventKind.REPORTED_DRIFT: "drifted_count",
    EventKind.PROPERTY_OFFLINE_QUEUED: "offline_queued_count",
}

_COUNTER_KEYS: tuple[str, ...] = (
    "fire_and_forget_count",
    "synced_count",
    "not_synced_count",
    "drifted_count",
    "offline_queued_count",
)


class SyncEventPortAdapter:
    """Implements SyncEventPort by appending DeviceEvents to a DeviceEventRing.

    Also tracks per-EventKind counters for the periodic ``telemetry.sync_stats``
    envelope. Counters are emitter-agnostic — drained on each call to
    :meth:`get_and_reset_counters`.
    """

    def __init__(self, ring: DeviceEventRing) -> None:
        self._ring = ring
        self._counters: defaultdict[str, int] = defaultdict(int)

    def emit(
        self,
        *,
        device_id: str,
        event_kind: EventKind,
        feature_set: str,
        property_name: str,
        value: Any | None,
        previous_value: Any | None,
        source_kind: SourceKind,
        source_subsystem: SourceSubsystem,
        source_actor: str | None,
        request_id: str | None,
        client_ip: str | None = None,
        auth_source: str | None = None,
        outcome: Outcome,
        message: str | None = None,
    ) -> None:
        try:
            event = DeviceEvent(
                event_id=uuid4(),
                timestamp=now(),
                device_id=device_id,
                event_kind=event_kind,
                feature_set=feature_set,
                property_name=property_name,
                value=value,
                previous_value=previous_value,
                source_kind=source_kind,
                source_subsystem=source_subsystem,
                source_actor=source_actor,
                request_id=request_id,
                outcome=outcome,
                message=message,
                client_ip=client_ip,
                auth_source=auth_source,
            )
            self._ring.append(event)
            bucket = _COUNTER_BUCKETS.get(event_kind)
            if bucket is not None:
                self._counters[bucket] += 1
        except Exception as exc:  # noqa: BLE001 — adapter must never raise
            log.warning("SyncEventPortAdapter.emit failed: %s", exc, exc_info=True)

    def get_and_reset_counters(self) -> dict[str, int]:
        """Snapshot the current counters and reset to zero.

        Returns a dict with every key in ``_COUNTER_KEYS`` populated (defaulting
        to 0) so downstream telemetry has a stable shape regardless of which
        events fired in the window.
        """
        snapshot = {key: self._counters.get(key, 0) for key in _COUNTER_KEYS}
        self._counters.clear()
        return snapshot
