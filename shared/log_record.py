# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The tokenized log's record: its token, its encoding and its decoding.

One definition for the node's encoder (``firmware/core/log_ring.c``, checked
against this module by the core's host tests) and the gateway's decoder, which
imports it as ``src.mesh.log_record`` (a symlink, as for the data model).

A record, as the node keeps it in its ring and sends it in an ``lget`` reply::

    len      1 byte: the bytes that follow
    token    4 bytes, little-endian: token(format)
    meta     1 byte: level (bits 0-2), source (bits 4-5), verbatim (bit 6),
             truncated (bit 7)
    uptime   varint: milliseconds since the node booted, when it was logged
    args     one per conversion in the format, in order:
               integers (d i u x X o c p, and a * width or precision)
                        zigzag varint of the value as a signed 64-bit integer
               floats   (f F e E g G a A) IEEE 754 single, little-endian
               strings  (s, r)  varint length, then that many bytes of UTF-8

The token is FNV-1a over the format's bytes, so it depends on the text alone:
a format kept from one release to the next keeps its token, and dictionaries
from any number of releases merge by union. Truncated means the record's
arguments were cut to fit RECORD_MAX: those present decode, the rest do not.
Verbatim means the format is the message itself, shown as is: an application's
``nodescale.sys.log(level, msg)`` with no arguments, whose text may hold a '%' that
is no conversion.

The format is C's printf for the core (length modifiers allowed) and Python's
``%`` for an application; both use the conversions above. ``%%`` takes no
argument.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from typing import Any, Iterator, Sequence

# Levels: app_log's, which number downward from CRITICAL.
CRITICAL, ERROR, WARNING, INFO, DEBUG = range(5)
LEVEL_NAMES = ("CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG")

# Sources: who logged the record.
SRC_CORE, SRC_COPROC, SRC_APP = 0, 1, 2
SOURCE_NAMES = ("core", "coproc", "app")

# A record's bytes after its length byte, at most (LOG_RING_RECORD_MAX).
RECORD_MAX = 96
# A string argument's bytes, at most (LOG_RING_STR_MAX).
STR_MAX = 32

FNV_OFFSET = 0x811C9DC5
FNV_PRIME = 0x01000193

META_LEVEL_MASK = 0x07
META_SRC_SHIFT = 4
META_SRC_MASK = 0x30
META_VERBATIM = 0x40
META_TRUNCATED = 0x80

# One conversion: flags, width, precision, length modifier, conversion.
_SPEC = re.compile(
    r"%(?P<flags>[-+ #0]*)(?P<width>\*|\d+)?(?:\.(?P<prec>\*|\d+))?"
    r"(?P<length>hh|h|ll|l|j|z|t|L|q)?(?P<conv>[diouxXcpsrfFeEgGaA%])"
)
_INT, _FLOAT, _STR = "i", "f", "s"
_KIND = {**{c: _INT for c in "diouxXcp"}, **{c: _FLOAT for c in "fFeEgGaA"}, "s": _STR, "r": _STR}


def token(fmt: str | bytes) -> int:
    """FNV-1a, 32-bit, over the format's UTF-8 bytes."""
    data = fmt.encode() if isinstance(fmt, str) else fmt
    h = FNV_OFFSET
    for b in data:
        h = ((h ^ b) * FNV_PRIME) & 0xFFFFFFFF
    return h


def arg_kinds(fmt: str) -> list[str]:
    """The arguments a format takes, in order: "i", "f" or "s" each."""
    kinds = []
    for m in _SPEC.finditer(fmt):
        if m.group("conv") == "%":
            continue
        if m.group("width") == "*":
            kinds.append(_INT)
        if m.group("prec") == "*":
            kinds.append(_INT)
        kinds.append(_KIND[m.group("conv")])
    return kinds


# ------------------------------------------------------------------ varints

def put_varint(out: bytearray, value: int) -> None:
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            return


def get_varint(data: bytes, i: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if i >= len(data) or shift > 63:
            raise ValueError("varint runs off the record")
        b = data[i]
        i += 1
        value |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            return value, i


def zigzag(v: int) -> int:
    v = ((v + (1 << 63)) & 0xFFFFFFFFFFFFFFFF) - (1 << 63)   # as a signed 64-bit integer
    return ((v << 1) ^ (v >> 63)) & 0xFFFFFFFFFFFFFFFF


def unzigzag(z: int) -> int:
    return (z >> 1) ^ -(z & 1)


# ------------------------------------------------------------------ encode

def encode(fmt: str, args: Sequence[Any], *, level: int, source: int, uptime_ms: int,
           verbatim: bool = False) -> bytes:
    """One record, length byte included, as the node encodes it."""
    body = bytearray(struct.pack("<I", token(fmt)))
    body.append(0)   # meta, below
    put_varint(body, uptime_ms)
    truncated = False
    kinds = [] if verbatim else arg_kinds(fmt)
    for kind, arg in zip(kinds, args):
        piece = bytearray()
        if kind == _INT:
            put_varint(piece, zigzag(int(arg)))
        elif kind == _FLOAT:
            piece += struct.pack("<f", float(arg))
        else:
            text = (arg if isinstance(arg, (bytes, bytearray)) else str(arg).encode())[:STR_MAX]
            put_varint(piece, len(text))
            piece += text
        if len(body) + len(piece) > RECORD_MAX:
            truncated = True
            break
        body += piece
    if len(args) < len(kinds):
        truncated = True
    body[4] = (level & META_LEVEL_MASK) | ((source << META_SRC_SHIFT) & META_SRC_MASK) | (
        META_TRUNCATED if truncated else 0) | (META_VERBATIM if verbatim else 0)
    return bytes([len(body)]) + bytes(body)


# ------------------------------------------------------------------ decode

@dataclass(frozen=True)
class Record:
    token: int
    level: int
    source: int
    truncated: bool
    verbatim: bool
    uptime_ms: int
    args: bytes   # undecoded, until a format says how

    @property
    def level_name(self) -> str:
        return LEVEL_NAMES[self.level] if self.level < len(LEVEL_NAMES) else str(self.level)

    @property
    def source_name(self) -> str:
        return SOURCE_NAMES[self.source] if self.source < len(SOURCE_NAMES) else str(self.source)


def split(data: bytes) -> Iterator[Record]:
    """The records in an ``lget`` reply's bytes, in order."""
    i = 0
    while i < len(data):
        n = data[i]
        body = data[i + 1:i + 1 + n]
        if n < 6 or len(body) < n:
            raise ValueError("record at %d: %d bytes, %d present" % (i, n, len(body)))
        meta = body[4]
        uptime, at = get_varint(body, 5)
        yield Record(
            token=struct.unpack_from("<I", body)[0],
            level=meta & META_LEVEL_MASK,
            source=(meta & META_SRC_MASK) >> META_SRC_SHIFT,
            truncated=bool(meta & META_TRUNCATED),
            verbatim=bool(meta & META_VERBATIM),
            uptime_ms=uptime,
            args=bytes(body[at:]),
        )
        i += 1 + n


def decode_args(fmt: str, data: bytes) -> list[Any]:
    """The arguments of a record of @p fmt, as far as they are present.

    Raises ValueError when the bytes do not fit the format: the wrong format
    for the token (a collision), or a damaged record.
    """
    out: list[Any] = []
    i = 0
    for kind in arg_kinds(fmt):
        if i >= len(data):
            break
        if kind == _INT:
            z, i = get_varint(data, i)
            out.append(unzigzag(z))
        elif kind == _FLOAT:
            if i + 4 > len(data):
                raise ValueError("float runs off the record")
            out.append(struct.unpack_from("<f", data, i)[0])
            i += 4
        else:
            n, i = get_varint(data, i)
            if i + n > len(data):
                raise ValueError("string runs off the record")
            out.append(data[i:i + n].decode("utf-8", "replace"))
            i += n
    if i != len(data):
        raise ValueError("%d bytes left over" % (len(data) - i))
    return out


def render(fmt: str, args: Sequence[Any], truncated: bool = False, verbatim: bool = False,
           source: int = SRC_CORE) -> str:
    """The record's text: the format with its arguments, as printf would print
    it, near enough, or as Python's ``%`` would for an application's record
    (``"%x" % -1`` is ``-1`` there, ``ffffffffffffffff`` from C). An argument
    missing from a truncated record shows as "…"; a verbatim record's format
    is its text."""
    if verbatim:
        return fmt.rstrip("\n")
    it = iter(args)
    missing = object()

    def take():
        return next(it, missing)

    def one(m: re.Match) -> str:
        conv = m.group("conv")
        if conv == "%":
            return "%"
        width = m.group("width")
        prec = m.group("prec")
        if width == "*":
            w = take()
            width = None if w is missing else str(w)
        if prec == "*":
            p = take()
            prec = None if p is missing else str(p)
        value = take()
        if value is missing:
            return "…"
        spec = "%" + m.group("flags") + (width or "") + ("." + prec if prec is not None else "")
        if source != SRC_APP and conv in "uoxXp" and isinstance(value, int) and value < 0:
            value += 1 << 64   # an unsigned conversion of a value sent as signed
        if conv == "u":
            conv = "d"
        elif conv == "p":
            return "0x%x" % value
        elif conv == "r":
            conv = "s"
        elif conv == "c":
            value = chr(value) if isinstance(value, int) and 0 <= value < 0x110000 else "?"
            conv = "s"
        elif conv in "aA":
            conv = "e"
        try:
            return (spec + conv) % (value,)
        except (TypeError, ValueError):
            return str(value)

    text = _SPEC.sub(one, fmt).rstrip("\n")
    return text + (" …" if truncated else "")
