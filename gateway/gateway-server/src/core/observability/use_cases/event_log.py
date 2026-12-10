# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-device event log backed by ring buffers.

Captures two types of events per mesh device:
- reported_diff: property changes reported by the device during a poll
- command_sent: desired property writes sent to the device

Each device gets one ring buffer per feature set, ensuring noisy feature
sets (e.g. node, pwr) cannot crowd out rare but valuable events (e.g.
an application's mode changes). A global buffer aggregates events across all
devices for fleet-wide queries. All data is in-memory and lost on restart.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass
from typing import Any, Literal, Optional

from src.core.shared.ring_buffer import RingBuffer


@dataclass(slots=True)
class DeviceEvent:
    """A single event in the device event log."""

    timestamp: float
    device_id: str
    event_type: Literal["reported_diff", "command_sent"]
    feature_set: str
    properties: dict[str, Any]
    previous_properties: Optional[dict[str, Any]] = None
    source: Optional[str] = None
    # Monotonic append order, assigned by the log. One poll records several
    # events in the same clock tick, so timestamp alone does not order them.
    # Internal only -- the routers map DeviceEvent to their response schemas
    # field by field, so this never reaches the API surface.
    seq: int = 0


class DeviceEventLog:
    """Bounded in-memory event log with per-device-per-feature-set ring buffers."""

    def __init__(
        self,
        per_feature_set_capacity: int = 100,
        global_capacity: int = 2000,
    ) -> None:
        self._per_fs_capacity = per_feature_set_capacity
        self._buffers: dict[tuple[str, str], RingBuffer[DeviceEvent]] = {}
        self._global_buffer: RingBuffer[DeviceEvent] = RingBuffer(global_capacity)
        self._previous_state: dict[str, dict[str, dict[str, Any]]] = {}
        self._known_devices: set[str] = set()
        self._seq = itertools.count()

    def _get_buffer(self, device_id: str, feature_set: str) -> RingBuffer[DeviceEvent]:
        """Get or create the ring buffer for a (device, feature_set) pair."""
        key = (device_id, feature_set)
        buf = self._buffers.get(key)
        if buf is None:
            buf = RingBuffer(self._per_fs_capacity)
            self._buffers[key] = buf
            self._known_devices.add(device_id)
        return buf

    def record_diff(
        self,
        device_id: str,
        diff_data: dict[str, dict[str, Any]] | None,
    ) -> None:
        """Record reported property diffs from a poll response.

        Compares incoming data against the previous snapshot to extract
        only the properties that actually changed, then creates one
        DeviceEvent per feature set with changes. This handles both true
        differentials (old mesh path) and full twin snapshots (current
        path where the adapter passes accumulated state).
        """
        if not diff_data:
            return
        ts = time.time()
        device_prev = self._previous_state.get(device_id, {})

        for feature_set, props in diff_data.items():
            if not props:
                continue

            fs_prev = device_prev.get(feature_set)

            # Filter to only properties that actually changed
            if fs_prev:
                changed = {k: v for k, v in props.items() if k not in fs_prev or fs_prev[k] != v}
            else:
                changed = dict(props)

            if not changed:
                continue

            # Build previous values for the changed properties
            prev_props: dict[str, Any] | None = None
            if fs_prev:
                prev_props = {k: fs_prev[k] for k in changed if k in fs_prev}
                if not prev_props:
                    prev_props = None

            event = DeviceEvent(
                timestamp=ts,
                device_id=device_id,
                event_type="reported_diff",
                feature_set=feature_set,
                properties=changed,
                previous_properties=prev_props,
                seq=next(self._seq),
            )
            self._get_buffer(device_id, feature_set).append(event)
            self._global_buffer.append(event)

        # Update the previous state cache from the incoming data
        for fs, props in diff_data.items():
            if props:
                device_prev.setdefault(fs, {}).update(props)
        self._previous_state[device_id] = device_prev

    def record_command(
        self,
        device_id: str,
        feature_set: str,
        prop: str,
        value: Any,
        *,
        source: Optional[str] = None,
    ) -> None:
        """Record a desired property write sent to a device."""
        event = DeviceEvent(
            timestamp=time.time(),
            device_id=device_id,
            event_type="command_sent",
            feature_set=feature_set,
            properties={prop: value},
            source=source,
            seq=next(self._seq),
        )
        self._get_buffer(device_id, feature_set).append(event)
        self._global_buffer.append(event)

    def get_device_events(
        self,
        device_id: str,
        limit: int = 50,
        event_type: Optional[str] = None,
    ) -> list[DeviceEvent]:
        """Return events for one device, newest first.

        Merges events from all feature set buffers for this device,
        sorts by timestamp, and returns newest first.
        """
        if device_id not in self._known_devices:
            return []

        # Gather events from all feature set buffers for this device
        all_events: list[DeviceEvent] = []
        for (dev, _fs), buf in self._buffers.items():
            if dev == device_id:
                all_events.extend(buf.get_all())

        if event_type:
            all_events = [e for e in all_events if e.event_type == event_type]

        # Sort by timestamp (oldest first), then take last N and reverse.
        # `seq` breaks ties: the buffers are merged in dict-insertion order,
        # which is the order feature sets were first seen, and a stable sort
        # on timestamp alone hands that order straight through. Events from a
        # single poll share a clock tick, so a device with more than one
        # feature set returned them in a different order on every boot.
        all_events.sort(key=lambda e: (e.timestamp, e.seq))
        return list(reversed(all_events[-limit:]))

    def get_recent_events(
        self,
        limit: int = 50,
        event_type: Optional[str] = None,
    ) -> list[DeviceEvent]:
        """Return recent events across all devices, newest first."""
        events = self._global_buffer.get_all()
        if event_type:
            events = [e for e in events if e.event_type == event_type]
        return list(reversed(events[-limit:]))

    def get_stats(self) -> dict[str, Any]:
        """Fleet-wide event log statistics."""
        total_events = sum(len(buf) for buf in self._buffers.values())
        return {
            "device_count": len(self._known_devices),
            "buffer_count": len(self._buffers),
            "total_events": total_events,
            "global_buffer_size": len(self._global_buffer),
            "global_buffer_capacity": self._global_buffer._buffer.maxlen,
            "per_feature_set_capacity": self._per_fs_capacity,
        }

    def get_device_stats(self, device_id: str) -> dict[str, Any]:
        """Event log statistics for one device."""
        if device_id not in self._known_devices:
            return {"error": f"no events for device {device_id}"}

        fs_stats: dict[str, int] = {}
        total = 0
        diff_count = 0
        cmd_count = 0
        for (dev, fs), buf in self._buffers.items():
            if dev == device_id:
                count = len(buf)
                fs_stats[fs] = count
                total += count
                events = buf.get_all()
                diff_count += sum(1 for e in events if e.event_type == "reported_diff")
                cmd_count += sum(1 for e in events if e.event_type == "command_sent")

        return {
            "device_id": device_id,
            "event_count": total,
            "diff_count": diff_count,
            "command_count": cmd_count,
            "per_feature_set_capacity": self._per_fs_capacity,
            "feature_sets": fs_stats,
        }

    def remove(self, device_id: str) -> None:
        """Drop all event log data for *device_id* on delete."""
        keys_to_remove = [k for k in self._buffers if k[0] == device_id]
        for key in keys_to_remove:
            del self._buffers[key]
        self._previous_state.pop(device_id, None)
        self._known_devices.discard(device_id)
