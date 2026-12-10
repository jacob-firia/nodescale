# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarms of a learned feature set, from the alarm block of its application's spec.

An application bundle's ``spec.cbor`` (``src/mesh/spec_v1.py``) may give each
of its sets an alarm block: which property holds the active bits, which the
return-to-normal (RTN) bits, which takes an acknowledgement, and a label and a
severity per bit. This module turns that block into what the alarm engine
needs, so a set the gateway learned from a bundle raises, returns to normal
and is acknowledged like a compiled board:

- :func:`view_for` reads one set's block into a :class:`LearnedAlarmView`
  (the properties by name, the bits), cached per bundle and schema, since two
  bundles may carry one set with different bits.
- :data:`LEARNED_ALARMS` remembers, per device, the views of the sets that
  device's running bundle declares, so the engine can ask, for an alarm it
  holds, which type it is (:meth:`LearnedAlarmRegistry.is_learned`), which
  severity its bit was given (:meth:`~LearnedAlarmRegistry.bit_severity`) and
  which property an acknowledgement writes (:meth:`~LearnedAlarmRegistry.ack_prop`).
- :func:`learned_alarm_events` reads a node's data for those sets and returns
  the raise and RTN events for its bits.

A learned set's alarms come only from its spec's alarm block, never from a
hand-written catalog entry, and a compiled set keeps its name: the caller
passes the compiled board names and those sets are skipped.

This module imports no other bounded context: the learned sets arrive as
anything shaped like :class:`LearnedSetLike`.
"""

from __future__ import annotations

import threading
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

__all__ = [
    "APP_ALARM_TYPE",
    "LEARNED_ALARMS",
    "SEVERITY_TIERS",
    "LearnedAlarmRegistry",
    "LearnedAlarmView",
    "LearnedBit",
    "LearnedEvent",
    "bit_tiers",
    "learned_alarm_events",
    "view_for",
]

#: The one alarm type every learned alarm carries; its bit's label says what it is.
APP_ALARM_TYPE = "app_alarm"

#: A spec severity -> the engine's tier. The names happen to match; the map is
#: the contract, and a test holds it to every severity the spec format allows.
SEVERITY_TIERS: Mapping[str, str] = {"info": "info", "warning": "warning", "critical": "critical"}

#: The tier of a bit the alarm block does not describe.
_UNDESCRIBED_TIER = "warning"
#: Bits a set's alarm properties can carry (a UINT64 mask).
_MAX_BITS = 64


class _PropLike(Protocol):
    name: str


class _FeatureSetLike(Protocol):
    name: str

    def get_prop_by_key(self, key: int) -> _PropLike | None: ...


class LearnedSetLike(Protocol):
    """A learned set of the bundle a node runs: its shape, origin and spec hints."""

    @property
    def feature_set(self) -> _FeatureSetLike: ...
    @property
    def bundle_sha(self) -> str: ...
    @property
    def schema_sha(self) -> str: ...
    @property
    def hints(self) -> Mapping[str, Any]: ...


@dataclass(frozen=True, slots=True)
class LearnedBit:
    label: str
    tier: str


@dataclass(frozen=True, slots=True)
class LearnedAlarmView:
    """One learned set's alarm block, with property names in place of keys."""

    set_name: str
    label: str
    active: str
    rtn: str | None
    ack: str | None
    state: str | None
    bits: Mapping[int, LearnedBit] = field(default_factory=dict)

    def message(self, bit: int) -> str:
        described = self.bits.get(bit)
        return described.label if described is not None else f"{self.label} alarm {bit}"

    def tier(self, bit: int) -> str:
        described = self.bits.get(bit)
        return described.tier if described is not None else _UNDESCRIBED_TIER


@dataclass(frozen=True, slots=True)
class LearnedEvent:
    """A bit to raise (``is_active``) or to return to normal, with its label."""

    feature_set: str
    alarm_id: int
    is_active: bool
    message: str


_views: dict[tuple[str, str], LearnedAlarmView | None] = {}
_views_lock = threading.Lock()
#: Kept bundles never change, so a view never goes stale; this bounds the cache.
_MAX_VIEWS = 512


def view_for(learned: LearnedSetLike) -> LearnedAlarmView | None:
    """The set's alarm view, or None when its spec gives it no active-bits property."""
    key = (learned.bundle_sha, learned.schema_sha)
    with _views_lock:
        if key in _views:
            return _views[key]
    view = _read_view(learned)
    with _views_lock:
        if len(_views) >= _MAX_VIEWS:
            _views.clear()
        _views[key] = view
    return view


def _read_view(learned: LearnedSetLike) -> LearnedAlarmView | None:
    fs = learned.feature_set
    block = learned.hints.get("alarms")
    if not isinstance(block, Mapping):
        return None

    def name_of(role: str) -> str | None:
        key = block.get(role)
        if not isinstance(key, int) or isinstance(key, bool):
            return None
        prop = fs.get_prop_by_key(key)
        return prop.name if prop is not None else None

    active = name_of("active")
    if active is None:
        return None
    bits: dict[int, LearnedBit] = {}
    for bit, described in _described_bits(block):
        label = described.get("label")
        bits[bit] = LearnedBit(
            label if isinstance(label, str) and label else f"{fs.name} alarm {bit}", _tier(described)
        )
    label = learned.hints.get("label")
    return LearnedAlarmView(
        set_name=fs.name,
        label=label if isinstance(label, str) and label else fs.name,
        active=active,
        rtn=name_of("rtn"),
        ack=name_of("ack"),
        state=name_of("state"),
        bits=bits,
    )


def _described_bits(block: Mapping[str, Any]) -> Iterable[tuple[int, Mapping[str, Any]]]:
    """Each bit an alarm block describes, with its description; a malformed entry is skipped."""
    raw_bits = block.get("bits")
    for bit, described in raw_bits.items() if isinstance(raw_bits, Mapping) else ():
        if isinstance(bit, str) and bit.isdigit() and int(bit) < _MAX_BITS and isinstance(described, Mapping):
            yield int(bit), described


def _tier(described: Mapping[str, Any]) -> str:
    return SEVERITY_TIERS.get(str(described.get("severity")), _UNDESCRIBED_TIER)


def bit_tiers(block: Mapping[str, Any]) -> dict[int, str]:
    """The engine's tier for each bit a spec's alarm block describes (``bits.<n>.severity``).

    A compiled set's pack reads its own spec's block with this for its alarm
    catalog entry (``AlarmCatalogEntry.severities``), so a compiled board and a
    learned set tier their bits by one rule.
    """
    return {bit: _tier(described) for bit, described in _described_bits(block)}


class LearnedAlarmRegistry:
    """Per device, the alarm views of the learned sets its running bundle declares."""

    def __init__(self) -> None:
        self._by_device: dict[str, dict[str, LearnedAlarmView]] = {}
        self._lock = threading.Lock()

    def record(self, device_id: str, views: Iterable[LearnedAlarmView]) -> None:
        by_set = {v.set_name: v for v in views}
        with self._lock:
            if by_set:
                self._by_device[device_id] = by_set
            else:
                self._by_device.pop(device_id, None)

    def is_learned(self, feature_set: str) -> bool:
        """Whether some device's running bundle declares alarms for a set of this name."""
        with self._lock:
            return any(feature_set in sets for sets in self._by_device.values())

    def view(self, device_id: str, feature_set: str) -> LearnedAlarmView | None:
        with self._lock:
            return self._by_device.get(device_id, {}).get(feature_set)

    def ack_prop(self, device_id: str, feature_set: str, default: str) -> str | None:
        """The property an acknowledgement writes: the set's ack role for a learned
        set (None when its block names none), *default* for any other set."""
        view = self.view(device_id, feature_set)
        if view is None:
            return default
        return view.ack

    def bit_severity(self, device_id: str, feature_set: str, alarm_id: int) -> str | None:
        """The tier the spec gave this learned bit; None for an alarm of another set."""
        view = self.view(device_id, feature_set)
        return view.tier(alarm_id) if view is not None else None

    def reset(self) -> None:
        with self._lock:
            self._by_device.clear()


#: The registry the alarm engine reads; the alarm handler records into it each poll.
LEARNED_ALARMS = LearnedAlarmRegistry()


def learned_alarm_events(
    device_id: str,
    node_data: Mapping[str, Mapping[str, Any] | None],
    node_sets: Iterable[LearnedSetLike],
    compiled: Collection[str],
    registry: LearnedAlarmRegistry = LEARNED_ALARMS,
) -> list[LearnedEvent]:
    """The raise and RTN events of a node's learned sets, from their alarm blocks.

    *node_data* is the node's accumulated data by set name, then property name.
    A set named like a compiled board (*compiled*) is skipped: the compiled set
    keeps its name and its own alarm code. RTN never reports a bit that is
    still active, as for the compiled boards whose firmware leaves both set.
    """
    views = [v for s in node_sets if s.feature_set.name not in compiled and (v := view_for(s)) is not None]
    registry.record(device_id, views)
    events: list[LearnedEvent] = []
    for view in views:
        data = node_data.get(view.set_name)
        if not data:
            continue
        active = _mask(data.get(view.active))
        rtn = _mask(data.get(view.rtn)) & ~active if view.rtn is not None else 0
        for bit in range(_MAX_BITS):
            mask = 1 << bit
            if active & mask:
                events.append(LearnedEvent(view.set_name, bit, True, view.message(bit)))
            elif rtn & mask:
                events.append(LearnedEvent(view.set_name, bit, False, view.message(bit)))
    return events


def _mask(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return int(value) & ((1 << _MAX_BITS) - 1)
