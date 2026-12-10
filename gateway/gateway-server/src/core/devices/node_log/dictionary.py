# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The tokenized log's dictionary: every format string the gateway has been given.

A record names its format by a hash of the format's text (``log_record.token``),
so a dictionary is only a set of strings: two merge by union, and a string kept
from one release to the next keeps its token. The gateway keeps one, keyed by
source (core, coprocessor, application) as well as token, append-only, and never needs
to know which release a node runs to decode it.

Where the strings come from:

* the core's: ``log_formats_core.json`` beside the data model, every format the
  node core has logged to its ring in any build (``firmware/tools/log_formats.py``);
* an application's: each bundle (``.fpk``) at upload, and those already in the
  library at startup. Every string literal of every module is taken, so the
  formats ``nodescale.sys.log`` was given are among them: a ``.mpy``'s from its qstr
  and constant tables, a source module's from its syntax tree. The strings that
  are no format cost a few bytes each and decode nothing.

Pure: no I/O but what its caller passes in.
"""

from __future__ import annotations

import ast
import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.mesh.log_record import SRC_APP, SRC_CORE, token
from src.mesh.mpy_tables import read_mpy_tables

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

log = logging.getLogger(__name__)

__all__ = [
    "LogDictionary",
    "LogFormat",
    "core_formats",
    "strings_in_bundle",
    "strings_in_mpy",
    "strings_in_source",
]

#: A string longer than any format worth keeping (a record's format is a line).
MAX_FORMAT_LEN = 512


@dataclass(frozen=True, slots=True)
class LogFormat:
    """One format the gateway knows, and where it came from."""

    source: int
    fmt: str
    origin: str


class LogDictionary:
    """``{source: {token: [format, ...]}}``, append-only."""

    def __init__(self) -> None:
        self._by_token: dict[int, dict[int, list[str]]] = {}
        self._known: set[tuple[int, str]] = set()

    def __len__(self) -> int:
        return len(self._known)

    def add(self, source: int, fmt: str) -> bool:
        """Add one format; True when it was new."""
        key = (source, fmt)
        if key in self._known:
            return False
        self._known.add(key)
        self._by_token.setdefault(source, {}).setdefault(token(fmt), []).append(fmt)
        return True

    def add_all(self, formats: Iterable[LogFormat]) -> list[LogFormat]:
        """Add these; returns the ones that were new."""
        return [f for f in formats if self.add(f.source, f.fmt)]

    def candidates(self, source: int, tok: int) -> list[str]:
        """The formats of this source whose token is @p tok: none, one, or a collision's several."""
        return self._by_token.get(source, {}).get(tok, [])

    def count(self, source: int) -> int:
        return sum(len(v) for v in self._by_token.get(source, {}).values())


def core_formats(document: str, origin: str = "core dictionary") -> list[LogFormat]:
    """The formats of ``log_formats_core.json``'s text."""
    doc = json.loads(document)
    return [LogFormat(SRC_CORE, f, origin) for f in doc.get("formats", []) if isinstance(f, str)]


# ------------------------------------------------------------------ .mpy


def strings_in_mpy(data: bytes) -> list[str]:
    """The strings of a ``.mpy`` (version 6): its qstr table, then its constant table.

    The module's code follows the tables and is not read: every string the code
    loads is in one of them. A qstr the VM already holds (a static qstr, by
    index) carries no text, and is skipped.
    """
    tables = read_mpy_tables(data)
    return tables.qstrs + tables.strs


def strings_in_source(text: str) -> list[str]:
    """The string literals of a Python module. An f-string's pieces are no format, and are skipped."""
    tree = ast.parse(text)
    joined = {id(v) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for v in node.values}
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in joined
    ]


def _bundle_files(blob: bytes) -> Iterator[tuple[str, bytes]]:
    from src.core.firmware.rules.bundle_rules import parse_bundle

    header = parse_bundle(blob)  # checks the hash and the sizes
    at = 8 + int.from_bytes(blob[4:8], "little")  # past the magic, the header's length and the header
    for path, size in header.files:
        yield path, blob[at : at + size]
        at += size


def strings_in_bundle(blob: bytes, origin: str) -> list[LogFormat]:
    """An application bundle's strings, as the application's formats.

    A module that does not parse is skipped with a warning: its records then
    decode as tokens, and the rest of the bundle's still decode.
    """
    found: dict[str, None] = {}
    for path, body in _bundle_files(blob):
        try:
            if path.endswith(".mpy"):
                strings = strings_in_mpy(body)
            elif path.endswith(".py"):
                strings = strings_in_source(body.decode("utf-8"))
            else:
                continue
        except (ValueError, SyntaxError) as e:
            log.warning("node log: no strings from %s's %s: %s", origin, path, e)
            continue
        for s in strings:
            if 0 < len(s) <= MAX_FORMAT_LEN:
                found.setdefault(s)
    return [LogFormat(SRC_APP, s, origin) for s in found]
