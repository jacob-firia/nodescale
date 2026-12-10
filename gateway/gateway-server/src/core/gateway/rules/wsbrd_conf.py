# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Read wsbrd.conf and br-info the way wsbrd reads them.

Pure rule. The Wi-SUN card shows the network name and size the radio will use,
so this parser has to agree with wsbrd line for line: a reading that is kinder
or stricter than wsbrd would show a value the mesh never runs. Every rule below
comes from wsbrd's own source (wisun-br-linux v2.10.2, the version the gateway
ships), and the deploy script's ``sed`` line is not one of them -- it disagrees
with wsbrd on spacing, trailing comments and repeated keys.

The rules, from ``common/key_value_storage.c`` and ``common/config.c``:

- ``#`` starts a comment anywhere on a line, with no escape for it.
- A trailing ``\\n`` and then ``\\r`` are cut, so CRLF files work. Blank lines
  are skipped.
- A line must be exactly ``key = value``: spaces around ``=`` are optional, the
  key ends at ``=`` or a space (not a tab), and the value is one token with
  nothing after it. Any other line is logged as a syntax error and **skipped**;
  wsbrd keeps going. So ``network_name = My Net`` sets nothing.
- No quoting (quotes are part of the value) and no ``include``.
- Lines apply in order, so the last of a repeated key wins -- but a value wsbrd
  refuses stops it at that line, whatever comes later.
- ``network_name`` decodes ``\\xNN`` escapes. Any other backslash, a zero byte
  or more than 32 bytes after decoding stops wsbrd, and so does a file with no
  name at all.
- ``size`` ignores case and takes the six names or their abbreviations. Any
  other value stops wsbrd; no ``size`` line means AUTO.

br-info is the file wsbrd writes into its storage folder. It uses the same line
rules and writes the name with every byte that is not a letter or digit as a
lowercase ``\\xNN`` escape, so ``Lab-Net-3`` is stored as ``Lab\\x2dNet\\x2d3``.

wsbrd reads lines into a 256-byte buffer, so a longer line is split in two.
Nothing a person writes into these two keys comes near that, and it is not
modelled.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Optional

#: The deploy placeholder the repo's wsbrd.conf ships with. wsbrd accepts it as
#: a name, so it is not a config problem; it means the gateway was never named.
UNCONFIGURED_NETWORK_NAME = "UNCONFIGURED"

#: wsbrd holds the name in a 33-byte buffer: 32 bytes and a terminator.
MAX_NETWORK_NAME_BYTES = 32

#: Size names as wsbrd prints them (D-Bus ``WisunSize`` reports these).
WISUN_SIZES: tuple[str, ...] = ("CERT", "SMALL", "MEDIUM", "LARGE", "XLARGE", "AUTO")

# wsbrd's size table (app_wsbrd/app/commandline_values.c), matched ignoring case.
_SIZE_BY_NAME: dict[str, str] = {
    "CERT": "CERT",
    "SMALL": "SMALL",
    "S": "SMALL",
    "MEDIUM": "MEDIUM",
    "M": "MEDIUM",
    "LARGE": "LARGE",
    "L": "LARGE",
    "XLARGE": "XLARGE",
    "XL": "XLARGE",
    "AUTO": "AUTO",
    "A": "AUTO",
}

# The rule for a name a person may choose. Stricter than wsbrd on purpose: a
# space splits the node's `wisun name` command line, a backslash starts an escape
# in wsbrd.conf, and `#` starts a comment there. The deploy script, the rename
# routes, the mesh config schema and the console apply the same rule.
#: One character a person may put in a network name.
NETWORK_NAME_CHARACTER = r"[A-Za-z0-9._-]"
#: A whole network name a person may choose, as a regular expression (and an OpenAPI ``pattern``).
NETWORK_NAME_PATTERN = rf"^{NETWORK_NAME_CHARACTER}{{1,{MAX_NETWORK_NAME_BYTES}}}$"
_NAME_RULE = re.compile(NETWORK_NAME_PATTERN)

# C isspace(), which is what sscanf's whitespace directive and %s use.
_C_SPACE = " \t\n\v\f\r"

# A value wsbrd's escape decoder takes: strtol(base 16) over the two characters
# after \x, which also allows a sign.
_ESCAPE_DIGITS = re.compile(r"[+-]?[0-9A-Fa-f]+")

ConfProblemKind = Literal[
    "name_missing",
    "name_unreadable",
    "name_bad_escape",
    "name_too_long",
    "size_invalid",
]


@dataclass(frozen=True)
class ConfProblem:
    """One value in the file that keeps wsbrd from starting.

    ``text`` is the value as written, for the message the card shows; it is
    None only for ``name_missing``.
    """

    kind: ConfProblemKind
    text: Optional[str]


@dataclass(frozen=True)
class WsbrdConf:
    """The network name and size wsbrd will start with, and why it may not.

    Attributes:
        network_name: The decoded name wsbrd uses, or None when the file has
            no name wsbrd accepts.
        network_name_text: The name as the file writes it (escapes not
            decoded), from the last ``network_name`` line wsbrd reads or, when
            there is none, the last one it skips. For display only.
        size: One of ``WISUN_SIZES``; ``AUTO`` when no line sets it; None when
            the last ``size`` line holds a value wsbrd refuses.
        size_text: The size as written, or None when no line sets it.
        ignored_size_text: The value of a ``size`` line wsbrd skips as a syntax
            error (``size = Large Net``). wsbrd then runs AUTO, so this is not
            a problem, but it is not what the person who wrote it meant.
        problems: Every value that keeps wsbrd from starting, in file order.
    """

    network_name: Optional[str]
    network_name_text: Optional[str]
    size: Optional[str]
    size_text: Optional[str]
    ignored_size_text: Optional[str]
    problems: tuple[ConfProblem, ...]


def normalize_size(value: str) -> Optional[str]:
    """wsbrd's name for a size as written (any case, or abbreviated), else None."""
    return _SIZE_BY_NAME.get(value.upper())


def is_valid_network_name(name: str) -> bool:
    """True for a name a person may give the network.

    1 to 32 characters from letters, digits, ``.``, ``_`` and ``-``, case kept
    as typed. The deploy placeholder is refused, because it is not a network.
    """
    return bool(_NAME_RULE.fullmatch(name)) and name != UNCONFIGURED_NETWORK_NAME


class NetworkNameEscapeError(ValueError):
    """A backslash wsbrd cannot decode."""


class NetworkNameTooLongError(ValueError):
    """More than ``MAX_NETWORK_NAME_BYTES`` once decoded."""


def decode_network_name_bytes(raw: str) -> bytes:
    """Decode ``\\xNN`` escapes as wsbrd's ``parse_escape_sequences`` does, to the bytes wsbrd holds.

    Raises:
        NetworkNameEscapeError: a backslash not followed by ``x`` and two characters that
            make a non-zero byte. (One character after ``\\x`` at the end of
            the value makes wsbrd read past the end of the string; that is
            undefined, and is refused here.)
        NetworkNameTooLongError: more than 32 bytes after decoding.
    """
    source = raw.encode("utf-8", errors="surrogateescape")
    out = bytearray()
    i = 0
    while i < len(source):
        if len(out) >= MAX_NETWORK_NAME_BYTES:
            raise NetworkNameTooLongError(raw)
        if source[i] == ord("\\"):
            digits = source[i + 2 : i + 4].decode("latin-1")
            if source[i + 1 : i + 2] != b"x" or len(digits) != 2 or not _ESCAPE_DIGITS.fullmatch(digits):
                raise NetworkNameEscapeError(raw)
            byte = int(digits, 16) & 0xFF
            if byte == 0:
                raise NetworkNameEscapeError(raw)
            out.append(byte)
            i += 4
        else:
            out.append(source[i])
            i += 1
    return bytes(out)


def decode_network_name(raw: str) -> str:
    """Decode ``\\xNN`` escapes as wsbrd does, as text.

    Raises:
        NetworkNameEscapeError, NetworkNameTooLongError: as ``decode_network_name_bytes``.
    """
    # backslashreplace keeps two different non-UTF-8 names different, which a
    # replacement character would not.
    return decode_network_name_bytes(raw).decode("utf-8", errors="backslashreplace")


@dataclass(frozen=True)
class _Line:
    key: str
    value: str


def _strip_line(line: str) -> str:
    """Cut the comment and one trailing CR, as wsbrd does before parsing."""
    line = line.split("#", 1)[0]
    return line.removesuffix("\r")


def _parse_key_value(line: str) -> Optional[_Line]:
    """sscanf(line, " %256[^= ] = %256s %c") == 2, in Python.

    Returns None for a line wsbrd reports as a syntax error.
    """
    i, end = 0, len(line)
    while i < end and line[i] in _C_SPACE:
        i += 1
    key_start = i
    while i < end and line[i] not in "= ":
        i += 1
    key = line[key_start:i]
    while i < end and line[i] in _C_SPACE:
        i += 1
    if not key or i >= end or line[i] != "=":
        return None
    i += 1
    while i < end and line[i] in _C_SPACE:
        i += 1
    value_start = i
    while i < end and line[i] not in _C_SPACE:
        i += 1
    value = line[value_start:i]
    while i < end and line[i] in _C_SPACE:
        i += 1
    if not value or i < end:
        return None
    return _Line(key=key, value=value)


def _skipped_value(line: str, key: str) -> Optional[str]:
    """The value of a skipped ``key = ...`` line, for display, else None."""
    left, sep, right = line.partition("=")
    if not sep or left.strip(_C_SPACE) != key:
        return None
    return right.strip(_C_SPACE)


def _lines(text: str) -> list[tuple[str, Optional[_Line]]]:
    """Every non-blank line, cut of its comment, with its parse (None = skipped)."""
    result: list[tuple[str, Optional[_Line]]] = []
    for raw in text.split("\n"):
        line = _strip_line(raw)
        if line.strip(_C_SPACE):
            result.append((line, _parse_key_value(line)))
    return result


def wsbrd_conf_values(text: str) -> dict[str, str]:
    """Every key wsbrd reads from the text of wsbrd.conf, with the last value it reads for it.

    A line wsbrd skips as a syntax error sets nothing, as in wsbrd. The value
    is as written: ``network_name`` escapes are not decoded (``parse_wsbrd_conf``
    does that).
    """
    return {parsed.key: parsed.value for _line, parsed in _lines(text) if parsed is not None}


def parse_wsbrd_conf(text: str) -> WsbrdConf:
    """Read the network name and size from the text of wsbrd.conf."""
    problems: list[ConfProblem] = []
    name: Optional[str] = None
    name_text: Optional[str] = None
    skipped_name_text: Optional[str] = None
    size: Optional[str] = "AUTO"
    size_text: Optional[str] = None
    ignored_size_text: Optional[str] = None

    for line, parsed in _lines(text):
        if parsed is None:
            skipped_name = _skipped_value(line, "network_name")
            if skipped_name is not None:
                skipped_name_text = skipped_name
            skipped_size = _skipped_value(line, "size")
            if skipped_size is not None:
                ignored_size_text = skipped_size
            continue
        if parsed.key == "network_name":
            name_text = parsed.value
            try:
                name = decode_network_name(parsed.value)
            except NetworkNameTooLongError:
                name = None
                problems.append(ConfProblem(kind="name_too_long", text=parsed.value))
            except NetworkNameEscapeError:
                name = None
                problems.append(ConfProblem(kind="name_bad_escape", text=parsed.value))
        elif parsed.key == "size":
            size_text = parsed.value
            size = normalize_size(parsed.value)
            if size is None:
                problems.append(ConfProblem(kind="size_invalid", text=parsed.value))

    if name_text is None:
        name_text = skipped_name_text
        if skipped_name_text is not None:
            problems.append(ConfProblem(kind="name_unreadable", text=skipped_name_text))
        else:
            problems.append(ConfProblem(kind="name_missing", text=None))

    return WsbrdConf(
        network_name=name,
        network_name_text=name_text,
        size=size,
        size_text=size_text,
        ignored_size_text=ignored_size_text,
        problems=tuple(problems),
    )


def stored_network_name_bytes(text: Optional[str]) -> Optional[bytes]:
    """The exact bytes of the network name wsbrd last stored in br-info, or None when unknown.

    ``parse_br_info`` gives the same name as text, for display; these bytes
    are what writing it back into wsbrd.conf must reproduce, including any
    that are not UTF-8.
    """
    if not text:
        return None
    stored: Optional[bytes] = None
    for _, parsed in _lines(text):
        if parsed is not None and parsed.key == "network_name":
            try:
                stored = decode_network_name_bytes(parsed.value)
            except ValueError:
                stored = None
    return stored


def parse_br_info(text: Optional[str]) -> Optional[str]:
    """The decoded network name wsbrd last stored, or None when unknown.

    None covers a missing file, an empty one (wsbrd rewrites it in place, so a
    read can land between the truncate and the write), a file with no
    ``network_name`` line, and a name that will not decode. None never means a
    mismatch: wsbrd itself accepts any configured name when its storage holds
    none.
    """
    stored = stored_network_name_bytes(text)
    return stored.decode("utf-8", errors="backslashreplace") if stored is not None else None
