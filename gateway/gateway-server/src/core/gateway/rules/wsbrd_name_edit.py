# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Set the network name in the text of wsbrd.conf, changing nothing else.

Pure rule: text in, text out, like ``wsbrd_size_edit``. Two callers need it:
a rename writes the operator's new name, and a radio that cannot start is
recovered by writing back the name its saved network data belongs to. That
second name is whatever wsbrd once stored, so the edit takes the name as
bytes and can write any of them: a letter, digit, ``.``, ``_`` or ``-`` as
itself, and every other byte as ``\\xNN``, which wsbrd decodes
(``common/config.c``). ``# `` would start a comment, a space would end the
value and a backslash would start an escape, so none of them may appear
bare.

wsbrd reads lines as ``wsbrd_conf.py`` describes, and the last
``network_name`` line it reads wins. The edit:

- replaces the value on **every** line wsbrd reads as ``network_name``,
  keeping indent, spacing, trailing comment and line ending -- replacing
  only the last would let an earlier one take over if the last is deleted;
- also rewrites a ``network_name = ...`` line wsbrd skips as a syntax error
  (``network_name = Lab Net 5``). That line is a hand edit of the name that
  stopped the radio; leaving it beside the corrected one would leave two
  names in the file for the next person to puzzle over;
- appends ``network_name = X`` when the file has no name line at all;
- never uncomments a line.

It then reads the result back as wsbrd would and refuses an edit that does
not come out as exactly that name with the size unchanged.
"""

from __future__ import annotations

import re

from src.core.gateway.rules.wsbrd_conf import (
    _C_SPACE,
    MAX_NETWORK_NAME_BYTES,
    NETWORK_NAME_CHARACTER,
    _parse_key_value,
    _skipped_value,
    _strip_line,
    decode_network_name_bytes,
    parse_wsbrd_conf,
)
from src.core.gateway.rules.wsbrd_size_edit import _replace_value

_NAME_KEY = "network_name"

# The bytes written as themselves: the characters a person may choose for a
# name. Everything else goes as \xNN.
_SAFE_BYTES = frozenset(b for b in range(128) if re.fullmatch(NETWORK_NAME_CHARACTER, chr(b)))

_NAME_PROBLEMS = frozenset({"name_missing", "name_unreadable", "name_bad_escape", "name_too_long"})


class NameEditError(ValueError):
    """The name is not one wsbrd can hold, or the edit did not come out as that name."""


def encode_network_name(name: bytes) -> str:
    """The value to write in wsbrd.conf for ``name``: safe characters as they are, the rest as ``\\xNN``."""
    return "".join(chr(b) if b in _SAFE_BYTES else f"\\x{b:02x}" for b in name)


def _rewrite_skipped(raw_line: str, value: str) -> str:
    """Put ``value`` after the ``=`` of a name line wsbrd skips; keep the key, spacing, comment and CR."""
    cut = raw_line.find("#")
    body, rest = (raw_line[:cut], raw_line[cut:]) if cut >= 0 else (raw_line, "")
    if not rest and body.endswith("\r"):
        body, rest = body[:-1], "\r"
    left, _, right = body.partition("=")
    lead = right[: len(right) - len(right.lstrip(_C_SPACE))]
    trail = right[len(right.rstrip(_C_SPACE)) :]
    return f"{left}={lead}{value}{trail}{rest}"


def set_wsbrd_network_name(text: str, name: bytes) -> str:
    """Return ``text`` with the network name set to ``name``.

    Args:
        text: wsbrd.conf as read (line endings and undecodable bytes kept).
        name: The name wsbrd should run, as the bytes it will hold.

    Raises:
        NameEditError: ``name`` is empty, longer than 32 bytes or holds a
            zero byte (wsbrd cannot hold it), or the result does not read
            back as that name with the same size.
    """
    if not name or len(name) > MAX_NETWORK_NAME_BYTES or b"\x00" in name:
        raise NameEditError(f"{name!r} is not a network name wsbrd can hold")
    value = encode_network_name(name)

    lines = text.split("\n")
    touched = False
    for i, raw in enumerate(lines):
        stripped = _strip_line(raw)
        parsed = _parse_key_value(stripped)
        if parsed is not None:
            if parsed.key == _NAME_KEY:
                lines[i] = _replace_value(raw, parsed.value, value)
                touched = True
        elif _skipped_value(stripped, _NAME_KEY) is not None:
            lines[i] = _rewrite_skipped(raw, value)
            touched = True

    if touched:
        edited = "\n".join(lines)
    else:
        eol = "\r\n" if "\r\n" in text else "\n"
        if text and not text.endswith("\n"):
            text += eol
        edited = f"{text}{_NAME_KEY} = {value}{eol}"

    before, after = parse_wsbrd_conf(text), parse_wsbrd_conf(edited)
    name_problems = [p for p in after.problems if p.kind in _NAME_PROBLEMS]
    written = (
        decode_network_name_bytes(after.network_name_text) if after.network_name_text and not name_problems else None
    )
    if written != name or (after.size, after.size_text) != (before.size, before.size_text):
        raise NameEditError(f"Setting the network name to {value} did not come out as that name in wsbrd.conf")
    return edited
