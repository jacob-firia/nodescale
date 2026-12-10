# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Read a feature set's version 1 schema blob: the ``SCHEMA`` of its ``nodescale_features`` module.

The node builds a set from this blob when an application registers it; the fakes build their
in-memory set from the same bytes, so a property's type, access and initial value are the
node's. The layout is the one ``set_v1.schema_blob`` writes (and ``shared/feature_encoder.py``
for a compiled set): a header, then one record per property.
"""

from __future__ import annotations

import functools
import math
import struct
from dataclasses import dataclass
from types import ModuleType


@functools.cache
def _set_v1() -> ModuleType:
    """The format's own codec, ``set_v1``, beside the bundle tool: its tables of types and access."""
    from ..check import codecs
    from ..cli import bundle_tool

    return codecs(bundle_tool()).set_v1


#: An integer type's inclusive range.
RANGES = {
    "uint8": (0, 0xFF), "uint16": (0, 0xFFFF), "uint32": (0, 0xFFFF_FFFF), "int32": (-(1 << 31), (1 << 31) - 1),
    "uint64": (0, (1 << 64) - 1), "int64": (-(1 << 63), (1 << 63) - 1),
}
ARRAYS = frozenset({"float_array", "uint8_array", "uint64_array"})


@dataclass(frozen=True)
class Prop:
    key: int
    name: str
    type: str
    access: int
    count: int
    init: object

    @property
    def gateway_writes(self) -> bool:
        """The gateway writes it (``RW``, ``RW_NV``, ``WRITE``); the application may not."""
        return bool(self.access & _set_v1().ACCESS["write"])


@dataclass(frozen=True)
class Schema:
    name: str
    key: int
    position: int
    props: tuple[Prop, ...]

    @property
    def core(self) -> bool:
        """A set the core compiles in: it has an enable-mask position."""
        return self.position != _set_v1().NO_POSITION

    def prop(self, key: int) -> Prop | None:
        return next((p for p in self.props if p.key == key), None)

    def named(self, name: str) -> Prop | None:
        return next((p for p in self.props if p.name == name), None)


def _init(kind: str, raw: bytes) -> object:
    if kind in ("float", "float_array"):
        value = struct.unpack("<f", raw[:4])[0]
        return [] if kind == "float_array" else value
    if kind in ARRAYS:
        return []
    if kind == "byte_string":
        return b""
    if kind == "text":
        return ""
    value = struct.unpack("<q", raw)[0]
    if kind == "bool":
        return bool(value)
    if kind == "uint64" and value < 0:
        value += 1 << 64
    return value


def decode(blob: bytes) -> Schema:
    """The set *blob* describes.

    :raises ValueError: for a blob that is not version 1, or is cut short.
    """
    types = {code: name for name, code in _set_v1().TYPES.items()}
    try:
        if blob[0] != 1:
            raise ValueError("schema version %d, not 1" % blob[0])
        key, position, count, name_len = blob[1], blob[2], blob[3], blob[4]
        at = 5
        name = blob[at:at + name_len].decode("ascii")
        at += name_len
        props = []
        for _ in range(count):
            pkey, ptype, access, _change, pcount, _counter, plen = struct.unpack_from("<BBBBHBB", blob, at)
            at += 8
            pname = blob[at:at + plen].decode("ascii")
            at += plen
            kind = types[ptype]
            props.append(Prop(pkey, pname, kind, access, pcount, _init(kind, blob[at:at + 8])))
            at += 8
    except (IndexError, KeyError, struct.error) as e:
        raise ValueError("a schema blob cut short or malformed: %s" % e) from None
    if at != len(blob):
        raise ValueError("%d bytes after the last property" % (len(blob) - at))
    return Schema(name, key, position, tuple(props))


def single(value: float) -> float:
    """*value* as the node stores a float: single precision."""
    if math.isnan(value):
        return value
    return struct.unpack("<f", struct.pack("<f", value))[0]
