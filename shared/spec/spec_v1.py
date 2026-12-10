# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""spec.cbor, version 1: the display hints an application ships beside its feature sets.

A node reads its sets' shape from each set module's ``SCHEMA`` blob and never
reads this file. The gateway does: ``spec.cbor`` in a bundle tells it how to show
the application's properties (label, unit, decimals, range, enum labels, whether
an operator may write one) and which properties make up a set's alarm pattern.

This one module is the format for every consumer, and needs only the standard
library. An application authors ``spec.json`` beside its ``main.py``;
``firmware/python/tools/bundle.py`` checks it against the bundle's sets and
writes ``spec.cbor``. Both it and the gateway read this file through a link
(``tools/spec_v1.py``, ``src/mesh/spec_v1.py``).
The golden vectors in ``vectors/`` are the format's record: ``envsns.spec.json``
encodes to exactly ``envsns.spec.cbor``, and every document in ``invalid.json``
is refused.

The document::

    {"v": 1,
     "sets": {"<set name>": {
         "label": str, "help": str,
         "alarms": {"state": <key>, "active": <key>, "rtn": <key>, "ack": <key>,
                    "bits": {"<bit>": {"label": str, "severity": "info|warning|critical"}}},
         "props": {"<property key>": {
             "label": str, "unit": str, "decimals": int, "min": number, "max": number,
             "enum": {"<value>": str}, "kind": <KINDS>, "writable": bool, "help": str,
             "commission": bool,
             "bits": {"<bit>": {"label": str, "severity": ...}}}}}}}

Hints are keyed by property key, the wire identity, not by name. ``writable``
may only narrow what the set's schema allows, never widen it.

``kind: "mac48"`` marks a 48-bit MAC address carried in the low six bytes of
a uint64, or of each element of a uint64 array: the gateway reads it as text,
``aa:bb:cc:dd:ee:ff``.

``commission: true`` marks a setting that must be written to the node before
the node is put in service (its sample interval, say). The gateway lists every
such setting not yet written and synced on a node's commissioning checklist,
which every client reads. Only a writable setting may carry it: a property the
set's schema or the hint makes read-only, or whose ``kind`` is not ``setting``,
is refused.

The CBOR is deterministic: definite lengths, the shortest integer heads, every
float as a double, and map keys in the order of their encoded bytes (shorter
first, then bytewise), so one document always gives one byte string.
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Mapping
from typing import Any

__all__ = [
    "ALARM_ROLES",
    "KINDS",
    "MAX_BYTES",
    "SEVERITIES",
    "VERSION",
    "SpecError",
    "check",
    "decode",
    "encode",
    "from_json",
]

VERSION = 1
#: The largest spec.cbor a gateway reads.
MAX_BYTES = 16 * 1024

KINDS = frozenset(
    {
        "measurement",
        "setting",
        "state",
        "alarm_state",
        "alarm_bits",
        "alarm_ack",
        "counter",
        "diagnostic",
        "command",
        "mac48",
    }
)
SEVERITIES = frozenset({"info", "warning", "critical"})
ALARM_ROLES = ("state", "active", "rtn", "ack")

_DOC_FIELDS = frozenset({"v", "sets"})
_SET_FIELDS = frozenset({"label", "help", "props", "alarms"})
_ALARM_FIELDS = frozenset({*ALARM_ROLES, "bits"})
_PROP_FIELDS = frozenset(
    {"label", "unit", "min", "max", "decimals", "enum", "kind", "writable", "bits", "help", "commission"}
)
_BIT_FIELDS = frozenset({"label", "severity"})
_TEXT_FIELDS = ("label", "unit", "help")
_MAX_DECIMALS = 9
_MAX_DEPTH = 8


class SpecError(ValueError):
    """The document is not a valid spec v1; the message names the place."""


# ------------------------------------------------------------------ checking


def _digits(key: Any, where: str, limit: int | None = None) -> int:
    if not isinstance(key, str) or not key.isdigit() or (len(key) > 1 and key[0] == "0"):
        raise SpecError(f"{where}: key {key!r} is not a decimal number")
    value = int(key)
    if limit is not None and value >= limit:
        raise SpecError(f"{where}: {value} is not below {limit}")
    return value


def _map(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SpecError(f"{where}: not a map")
    return value


def _fields(value: Mapping[str, Any], allowed: frozenset[str], where: str) -> None:
    extra = set(value) - allowed
    if extra:
        raise SpecError(f"{where}: unknown field(s) {sorted(extra)}")


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _check_bits(bits: Any, where: str) -> None:
    for bit, b in _map(bits, where).items():
        here = f"{where}.{bit}"
        _digits(bit, here, 64)
        b = _map(b, here)
        _fields(b, _BIT_FIELDS, here)
        if not isinstance(b.get("label"), str) or not b["label"] or b.get("severity") not in SEVERITIES:
            raise SpecError(f"{here}: needs a label and a severity ({', '.join(sorted(SEVERITIES))})")


def _check_prop(h: Mapping[str, Any], where: str, writable: bool | None) -> None:  # noqa: C901 -- one rule per hint
    _fields(h, _PROP_FIELDS, where)
    for name in _TEXT_FIELDS:
        if name in h and not isinstance(h[name], str):
            raise SpecError(f"{where}.{name}: not text")
    if "decimals" in h and (
        not isinstance(h["decimals"], int) or isinstance(h["decimals"], bool) or not 0 <= h["decimals"] <= _MAX_DECIMALS
    ):
        raise SpecError(f"{where}.decimals: not a whole number 0 to {_MAX_DECIMALS}")
    for name in ("min", "max"):
        if name in h and not _number(h[name]):
            raise SpecError(f"{where}.{name}: not a finite number")
    if "min" in h and "max" in h and h["min"] > h["max"]:
        raise SpecError(f"{where}: min {h['min']} is above max {h['max']}")
    if "enum" in h:
        for value, label in _map(h["enum"], f"{where}.enum").items():
            _digits(value, f"{where}.enum")
            if not isinstance(label, str) or not label:
                raise SpecError(f"{where}.enum.{value}: not a label")
    if "kind" in h and h["kind"] not in KINDS:
        raise SpecError(f"{where}.kind: {h['kind']!r} is not one of {', '.join(sorted(KINDS))}")
    if "writable" in h:
        if not isinstance(h["writable"], bool):
            raise SpecError(f"{where}.writable: not true or false")
        if h["writable"] and writable is False:
            raise SpecError(f"{where}.writable: the set's schema says read-only")
    if "commission" in h:
        if not isinstance(h["commission"], bool):
            raise SpecError(f"{where}.commission: not true or false")
        if h["commission"] and (writable is False or h.get("writable") is False or h.get("kind", "setting") != "setting"):
            raise SpecError(f"{where}.commission: only a writable setting can be required at commissioning")
    if "bits" in h:
        _check_bits(h["bits"], f"{where}.bits")


def check(doc: Any, sets: Mapping[str, Mapping[int, bool] | None] | None = None) -> Mapping[str, Any]:
    """Check a decoded document; returns it.

    *sets*, when given, names each set the document may describe and, by
    property key, whether its schema lets the property be written: a document
    that names another set or property, or widens a read-only one, is refused.
    A set mapped to None is one whose properties are not known here; only its
    name is checked.
    """
    doc = _map(doc, "spec")
    _fields(doc, _DOC_FIELDS, "spec")
    if doc.get("v") != VERSION:
        raise SpecError(f"spec: not version {VERSION} (v = {doc.get('v')!r})")
    for name, hints in _map(doc.get("sets", {}), "spec.sets").items():
        where = f"spec.sets.{name}"
        if sets is not None and name not in sets:
            raise SpecError(f"{where}: the bundle carries no such set")
        props = sets[name] if sets is not None else None
        hints = _map(hints, where)
        _fields(hints, _SET_FIELDS, where)
        for field in ("label", "help"):
            if field in hints and not isinstance(hints[field], str):
                raise SpecError(f"{where}.{field}: not text")
        alarms = _map(hints.get("alarms", {}), f"{where}.alarms")
        _fields(alarms, _ALARM_FIELDS, f"{where}.alarms")
        for role in ALARM_ROLES:
            if role in alarms:
                key = alarms[role]
                if not isinstance(key, int) or isinstance(key, bool) or (props is not None and key not in props):
                    raise SpecError(f"{where}.alarms.{role}: no property key {key!r}")
        if "bits" in alarms:
            _check_bits(alarms["bits"], f"{where}.alarms.bits")
        for pk, h in _map(hints.get("props", {}), f"{where}.props").items():
            key = _digits(pk, f"{where}.props")
            if props is not None and key not in props:
                raise SpecError(f"{where}.props: no property key {key}")
            _check_prop(
                _map(h, f"{where}.props.{pk}"), f"{where}.props.{pk}", None if props is None else props.get(key)
            )
    return doc


def from_json(text: str) -> Mapping[str, Any]:
    """An authored spec.json, checked (without its sets: ``bundle.py`` checks those)."""
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SpecError(f"spec.json: not JSON: {exc}") from exc
    return check(doc)


# ------------------------------------------------------------------ CBOR


def _head(major: int, n: int) -> bytes:
    if n < 24:
        return bytes([major << 5 | n])
    for code, fmt in ((24, ">B"), (25, ">H"), (26, ">I"), (27, ">Q")):
        if n < 1 << (8 * struct.calcsize(fmt)):
            return bytes([major << 5 | code]) + struct.pack(fmt, n)
    raise SpecError(f"integer {n} does not fit CBOR")


def _enc(value: Any, depth: int = 0) -> bytes:
    if depth > _MAX_DEPTH:
        raise SpecError("spec: nested too deep")
    if value is None:
        return b"\xf6"
    if isinstance(value, bool):
        return b"\xf5" if value else b"\xf4"
    if isinstance(value, int):
        return _head(0, value) if value >= 0 else _head(1, -1 - value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SpecError("spec: a number is not finite")
        return b"\xfb" + struct.pack(">d", value)
    if isinstance(value, str):
        raw = value.encode("utf-8")
        return _head(3, len(raw)) + raw
    if isinstance(value, list | tuple):
        return _head(4, len(value)) + b"".join(_enc(v, depth + 1) for v in value)
    if isinstance(value, Mapping):
        items = sorted(
            ((_enc(k, depth + 1), _enc(v, depth + 1)) for k, v in value.items()), key=lambda kv: (len(kv[0]), kv[0])
        )
        return _head(5, len(items)) + b"".join(k + v for k, v in items)
    raise SpecError(f"spec: cannot encode {type(value).__name__}")


def encode(doc: Mapping[str, Any]) -> bytes:
    """The document as deterministic CBOR (see the module docstring)."""
    raw = _enc(doc)
    if len(raw) > MAX_BYTES:
        raise SpecError(f"spec.cbor of {len(raw)} B exceeds {MAX_BYTES} B")
    return raw


class _Reader:
    def __init__(self, raw: bytes) -> None:
        self.raw = raw
        self.i = 0

    def take(self, n: int) -> bytes:
        if self.i + n > len(self.raw):
            raise SpecError("spec.cbor: truncated")
        out = self.raw[self.i : self.i + n]
        self.i += n
        return out

    def arg(self, info: int) -> int:
        if info < 24:
            return info
        sizes = {24: 1, 25: 2, 26: 4, 27: 8}
        if info not in sizes:
            raise SpecError("spec.cbor: indefinite or reserved length")
        return int.from_bytes(self.take(sizes[info]), "big")

    def item(self, depth: int = 0) -> Any:  # noqa: C901 -- one branch per CBOR major type
        if depth > _MAX_DEPTH:
            raise SpecError("spec.cbor: nested too deep")
        first = self.take(1)[0]
        major, info = first >> 5, first & 0x1F
        if major == 0:
            return self.arg(info)
        if major == 1:
            return -1 - self.arg(info)
        if major == 3:
            try:
                return self.take(self.arg(info)).decode("utf-8")
            except UnicodeDecodeError as exc:
                raise SpecError("spec.cbor: text is not UTF-8") from exc
        if major == 4:
            return [self.item(depth + 1) for _ in range(self.arg(info))]
        if major == 5:
            out: dict[Any, Any] = {}
            for _ in range(self.arg(info)):
                key = self.item(depth + 1)
                if not isinstance(key, str | int) or key in out:
                    raise SpecError("spec.cbor: a map key is repeated or not text")
                out[key] = self.item(depth + 1)
            return out
        if major == 7:
            simple = {20: False, 21: True, 22: None}
            if info in simple:
                return simple[info]
            floats = {25: ">e", 26: ">f", 27: ">d"}
            if info in floats:
                fmt = floats[info]
                return float(struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0])
        raise SpecError(f"spec.cbor: CBOR type {major}/{info} is not used by a spec")


def decode(raw: bytes) -> Mapping[str, Any]:
    """Read spec.cbor (any valid CBOR of the types a spec uses, not only ``encode``'s); not checked."""
    if len(raw) > MAX_BYTES:
        raise SpecError(f"spec.cbor of {len(raw)} B exceeds {MAX_BYTES} B")
    reader = _Reader(bytes(raw))
    doc = reader.item()
    if reader.i != len(raw):
        raise SpecError("spec.cbor: bytes after the document")
    return _map(doc, "spec")
