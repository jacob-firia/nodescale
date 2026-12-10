# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The tables of a compiled MicroPython module (``.mpy``, version 6).

An application bundle carries its modules compiled by ``mpy-cross``. Each
``.mpy`` opens with two tables before its code: the qstr table (the
identifiers and strings the module interns) and the constant table (the
string, bytes, number and tuple literals it loads). The gateway and the SDK read
those tables, never the code: every string and bytes literal the code uses is in
one of them. The format is MicroPython's ``py/persistentcode.c``.

Pure: no I/O, and only the standard library. The gateway reads it through
``src/mesh/mpy_tables.py``, and the bundle tool and the SDK through
``firmware/python/tools/mpy_tables.py``. Both are links to this file.
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = ["MpyTables", "read_mpy_tables"]

# py/persistentcode.h's MP_PERSISTENT_OBJ_*: the ones with no payload, and str/bytes/tuple.
_OBJ_NO_PAYLOAD = (0, 1, 2, 3, 4)
_OBJ_STR, _OBJ_BYTES, _OBJ_TUPLE = 5, 6, 10


@dataclass(frozen=True, slots=True)
class MpyTables:
    """A module's strings and bytes literals, each list in file order.

    ``qstrs`` leaves out a qstr the VM already holds (a static qstr, stored
    as an index, not text). A tuple's members are listed with the rest.
    """

    qstrs: list[str] = field(default_factory=list)
    strs: list[str] = field(default_factory=list)
    bytes_consts: list[bytes] = field(default_factory=list)


def _uint(data: bytes, i: int) -> tuple[int, int]:
    """MicroPython's mp_uint: 7 bits a byte, most significant first."""
    value = 0
    while True:
        if i >= len(data):
            raise ValueError("varint runs off the file")
        b = data[i]
        i += 1
        value = (value << 7) | (b & 0x7F)
        if not b & 0x80:
            return value, i


def read_mpy_tables(data: bytes) -> MpyTables:  # noqa: C901 -- one walk of two tables
    """The qstr and constant tables of a ``.mpy``; ValueError if it is not one."""
    if len(data) < 4 or data[0] != ord("M") or data[1] != 6:
        raise ValueError("not a version 6 .mpy")
    i = 4
    if data[2] & 0x40:  # MPY_FEATURE_ARCH_FLAGS: a native arch's flags follow
        _, i = _uint(data, i)
    n_qstr, i = _uint(data, i)
    n_obj, i = _uint(data, i)
    out = MpyTables()
    for _ in range(n_qstr):
        n, i = _uint(data, i)
        if n & 1:
            continue
        n >>= 1
        out.qstrs.append(data[i : i + n].decode("utf-8", "replace"))
        i += n + 1  # and its NUL

    def obj(i: int) -> int:
        kind = data[i]
        i += 1
        if kind in _OBJ_NO_PAYLOAD:
            return i
        n, i = _uint(data, i)
        if kind == _OBJ_TUPLE:
            for _ in range(n):
                i = obj(i)
            return i
        if kind == _OBJ_STR:
            out.strs.append(data[i : i + n].decode("utf-8", "replace"))
            return i + n + 1
        if kind == _OBJ_BYTES:
            if i + n > len(data):
                raise ValueError("a bytes constant runs off the file")
            out.bytes_consts.append(bytes(data[i : i + n]))
            return i + n + 1
        return i + n  # an int, float or complex, as text

    for _ in range(n_obj):
        if i >= len(data):
            raise ValueError("constant table runs off the file")
        i = obj(i)
    return out
