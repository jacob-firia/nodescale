# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""An application's own feature set, declared in its folder: ``sets/<name>.json``.

A set the core or a pack compiles in is defined in ``shared/features_<pack>.py``. An
application's own set is not: the application declares it beside its code, and the bundle
tool turns the declaration into the module the application imports,
``lib/nodescale_features/<name>.py``. That module carries the set's ``SCHEMA`` blob, version 1,
which the node registers the set from (``firmware/core/dm_schema.c``) and which the gateway
reads at upload to learn the set. So a new reading reaches the node, the gateway and the
console with no change to ``shared/``, no firmware and no gateway release. How a property is
shown (label, unit, range) is ``spec.json``'s, in ``spec_v1``.

This module needs only the standard library and ``bundle_limits`` beside it, for the set's
name rule. The bundle tool and the SDK read it through a link
(``firmware/python/tools/set_v1.py``), beside the link to ``bundle_limits``. The blob is byte for byte what
``shared/feature_encoder.py`` writes for a compiled set:
``firmware/python/tests/test_set_declarations.py`` holds the two together over every
committed module.

The declaration::

    {"key": 80,                                  # 32 to 239, an application pack's range
     "description": "Readings from the climate board",
     "props": {                                   # in this order in the blob
       "<property key>": {
         "name": "air_temp",                      # [a-z][A-Za-z0-9_]*, unique in the set
         "type": "float",                         # TYPES
         "access": "read",                        # ACCESS: read, write, rw, rw_nv, read_vol
         "change": "deadband_1_0",                # CHANGES; default exact
         "count": 8,                              # arrays and text: element or byte capacity
         "count_prop": "n_samples",               # optional: the unsigned property counting it
         "init": 0,                               # a number or a bool; default the type's
         "description": "Air temperature (C)"}},
     "constants": {"MAX_SAMPLES": 8}}             # optional: names the module exports

Property keys are 1 to 255 and unique in the set. The set's name is its file name.
"""

from __future__ import annotations

import json
import math
import re
import struct
from collections.abc import Mapping
from typing import Any

from bundle_limits import SET_NAME, SET_NAME_MAX

__all__ = [
    "ACCESS",
    "APP_KEYS",
    "CHANGES",
    "NO_POSITION",
    "PROP_NAME",
    "SCHEMA_VERSION",
    "TYPES",
    "DeclarationError",
    "check",
    "from_json",
    "module_source",
    "schema_blob",
]

SCHEMA_VERSION = 1
#: The enable-mask position byte of a set with none, which every application set is.
NO_POSITION = 0xFF
#: An application pack's set keys (shared/feature_allocation.lock.yaml): above the core's.
APP_KEYS = range(32, 0xF0)
#: firmware/core's set limit (FEATURE_SET_MAX_PROPERTIES).
MAX_PROPERTIES = 64

#: The format's numbers for a property's type, access and change detection. The encoder's
#: PropType, PropAccess and ChangeDetect (shared/feature_encoder.py; prop_type_t and its kin
#: in C) hold the same: firmware/python/tests/test_set_declarations.py checks them.
TYPES = {
    "bool": 0, "uint8": 1, "uint16": 2, "uint32": 3, "int32": 4, "uint64": 5, "int64": 6,
    "float": 7, "float_array": 8, "uint8_array": 9, "uint64_array": 10, "byte_string": 11,
    "text": 12,
}
#: PropAccess: READ 1, WRITE 2, NV 4 (persists), VOLATILE 8 (read on demand only).
ACCESS = {"read": 0x01, "write": 0x02, "rw": 0x03, "rw_nv": 0x07, "read_vol": 0x09}
#: ChangeDetect: when a reading counts as changed for a differential report.
CHANGES = {"exact": 0, "deadband_default": 1, "deadband_1_0": 2}

_ARRAYS = frozenset({"float_array", "uint8_array", "uint64_array", "byte_string", "text"})
_FLOATS = frozenset({"float", "float_array"})
_COUNTERS = frozenset({"uint8", "uint16", "uint32"})
#: A property's name: a letter, then letters, digits and _.
PROP_NAME = re.compile(r"^[a-z][A-Za-z0-9_]{0,63}$")
_CONST_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
_SET_FIELDS = frozenset({"key", "description", "props", "constants"})
_PROP_FIELDS = frozenset({"name", "type", "access", "change", "count", "count_prop", "init", "description"})
_RESERVED = frozenset({"NAME", "KEY", "BIT", "SCHEMA"})


class DeclarationError(ValueError):
    """A declaration the node would refuse, or that names a set no application may own."""


def _int(value: Any, where: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise DeclarationError("%s: %r is not a whole number from %d to %d" % (where, value, low, high))
    return value


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str):
        raise DeclarationError("%s: %r is not text" % (where, value))
    return value


def const_name(name: str) -> str:
    """``airTemp``, ``air_temp`` and ``meshRssi`` become AIR_TEMP and MESH_RSSI (as the encoder names them)."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).upper()


def _check_prop(where: str, p: Any) -> None:
    if not isinstance(p, Mapping):
        raise DeclarationError("%s: a property is an object" % where)
    unknown = sorted(set(p) - _PROP_FIELDS)
    if unknown:
        raise DeclarationError("%s: unknown field %s" % (where, ", ".join(unknown)))
    name = _text(p.get("name"), where + ".name")
    if not PROP_NAME.match(name):
        raise DeclarationError("%s.name: %r: a letter, then letters, digits and _" % (where, name))
    kind = p.get("type")
    if kind not in TYPES:
        raise DeclarationError("%s.type: %r is not one of %s" % (where, kind, ", ".join(TYPES)))
    if p.get("access") not in ACCESS:
        raise DeclarationError("%s.access: %r is not one of %s" % (where, p.get("access"), ", ".join(ACCESS)))
    if p.get("change", "exact") not in CHANGES:
        raise DeclarationError("%s.change: %r is not one of %s" % (where, p.get("change"), ", ".join(CHANGES)))
    if kind in _ARRAYS:
        _int(p.get("count"), where + ".count", 1, 0xFFFF)
    elif "count" in p or "count_prop" in p:
        raise DeclarationError("%s: a %s has no count" % (where, kind))
    if "description" in p:
        _text(p["description"], where + ".description")
    init = p.get("init")
    if init is None:
        return
    if init == "nan" and kind in _FLOATS:
        return
    if isinstance(init, bool) or not isinstance(init, (int, float)):
        raise DeclarationError("%s.init: %r is not a number" % (where, init))
    if kind not in _FLOATS and (isinstance(init, float) or not -(1 << 63) <= init < 1 << 64):
        raise DeclarationError("%s.init: %r is not a whole number" % (where, init))


def check(name: str, decl: Any, *, app: bool = True) -> Mapping[str, Any]:
    """*decl* if it declares a set the node registers; raises DeclarationError naming the field.

    *app* holds the key to an application pack's range; the encoder's own sets are checked
    with it off.
    """
    if not SET_NAME.match(name):
        raise DeclarationError("set %r: its name is [a-z0-9_], 1 to %d characters" % (name, SET_NAME_MAX))
    if not isinstance(decl, Mapping):
        raise DeclarationError("%s: a declaration is an object" % name)
    unknown = sorted(set(decl) - _SET_FIELDS)
    if unknown:
        raise DeclarationError("%s: unknown field %s" % (name, ", ".join(unknown)))
    key = decl.get("key")
    if app:
        if isinstance(key, bool) or not isinstance(key, int) or key not in APP_KEYS:
            raise DeclarationError("%s.key: %r: an application's set takes a key from %d to %d"
                                   % (name, key, APP_KEYS.start, APP_KEYS.stop - 1))
    else:
        _int(key, name + ".key", 1, 0xFF)
    if "description" in decl:
        _text(decl["description"], name + ".description")
    props = decl.get("props")
    if not isinstance(props, Mapping) or not 1 <= len(props) <= MAX_PROPERTIES:
        raise DeclarationError("%s.props: 1 to %d properties" % (name, MAX_PROPERTIES))
    names: dict[str, str] = {}
    exported = dict.fromkeys(_RESERVED, "the module")
    for k, p in props.items():
        where = "%s.props.%s" % (name, k)
        if not isinstance(k, str) or not k.isdigit() or not 1 <= int(k) <= 0xFF or k != str(int(k)):
            raise DeclarationError("%s: a property key is a whole number from 1 to 255" % where)
        _check_prop(where, p)
        if p["name"] in names:
            raise DeclarationError("%s: name %r is also property %s" % (where, p["name"], names[p["name"]]))
        names[p["name"]] = k
        cname = const_name(p["name"])
        if cname in exported:
            raise DeclarationError("%s: its module name %s is also %s" % (where, cname, exported[cname]))
        exported[cname] = "property " + k
    for k, p in props.items():
        counter = p.get("count_prop")
        if counter is None:
            continue
        if counter not in names or props[names[counter]]["type"] not in _COUNTERS:
            raise DeclarationError("%s.props.%s.count_prop: %r is no unsigned integer property of the set"
                                   % (name, k, counter))
    constants = decl.get("constants", {})
    if not isinstance(constants, Mapping):
        raise DeclarationError("%s.constants: an object of names and whole numbers" % name)
    for cname, value in constants.items():
        if not _CONST_NAME.match(cname):
            raise DeclarationError("%s.constants: %r: capitals, digits and _" % (name, cname))
        if cname in exported:
            raise DeclarationError("%s.constants.%s: also %s" % (name, cname, exported[cname]))
        _int(value, "%s.constants.%s" % (name, cname), -(1 << 31), (1 << 32) - 1)
        exported[cname] = "a constant"
    return decl


def from_json(name: str, text: str) -> Mapping[str, Any]:
    """The declaration in *text* (``sets/<name>.json``), checked."""
    try:
        decl = json.loads(text)
    except ValueError as e:
        raise DeclarationError("%s: not JSON: %s" % (name, e)) from None
    return check(name, decl)


def _init(p: Mapping[str, Any]) -> bytes:
    init = p.get("init")
    kind = p["type"]
    if kind in _FLOATS:
        if init is None:
            value = math.nan if kind == "float_array" else 0.0
        else:
            value = math.nan if init == "nan" else float(init)
        return struct.pack("<f", value) + bytes(4)
    value = 0 if init is None else int(init)
    if value >= 1 << 63:
        value -= 1 << 64                          # a uint64 past i64's range, as two's complement
    return struct.pack("<q", value)


def schema_blob(name: str, decl: Mapping[str, Any], position: int = NO_POSITION) -> bytes:
    """The version 1 schema blob the node registers the declared set from.

    *decl* must have passed check(). *position* is the set's enable-mask bit; an
    application's set has none.
    """
    props = decl["props"]
    order = {p["name"]: i for i, p in enumerate(props.values())}
    raw = name.encode("ascii")
    out = bytearray([SCHEMA_VERSION, decl["key"], position, len(props), len(raw)]) + raw
    for k, p in props.items():
        counter = p.get("count_prop")
        pname = p["name"].encode("ascii")
        out += struct.pack(
            "<BBBBHB",
            int(k),
            TYPES[p["type"]],
            ACCESS[p["access"]],
            CHANGES[p.get("change", "exact")],
            p.get("count", 0),
            0xFF if counter is None else order[counter],
        )
        out += bytes([len(pname)]) + pname + _init(p)
    return bytes(out)


def module_source(name: str, decl: Mapping[str, Any], source: str) -> str:
    """``nodescale_features/<name>.py`` for the declared set: its blob and its names.

    *source* names the declaration in the module's header (``sets/<name>.json``).
    """
    lines = [
        "# nodescale_features.%s: generated by the bundle tool from the application's" % name,
        "#   %s. Edit that file, not this one." % source,
        '"""%s"""' % (decl.get("description") or name),
        "from micropython import const",
        "",
        'NAME = "%s"' % name,
        "KEY = const(%d)" % decl["key"],
        "# What nodescale.dm.register() builds the set from.",
        "SCHEMA = %r" % schema_blob(name, decl),
        "",
        "# Property keys",
    ]

    def add(cname: str, value: int, comment: str) -> None:
        text = "%s = const(%d)" % (cname, value)
        lines.append("%-40s # %s" % (text, comment) if comment else text)

    for k, p in decl["props"].items():
        add(const_name(p["name"]), int(k), p.get("description", ""))
    constants = decl.get("constants", {})
    if constants:
        lines += ["", "# Constants"]
        for cname, value in constants.items():
            add(cname, value, "")
    lines.append("")
    return "\n".join(lines)
