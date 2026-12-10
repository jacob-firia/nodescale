# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Set the network size in the text of wsbrd.conf, changing nothing else.

Pure rule: text in, text out. The rest of the file is the operator's -- the
radio device, certificates, regulatory domain, comments -- and some of it the
Wi-SUN card never shows, so the edit touches only what decides the size.

wsbrd reads lines as ``wsbrd_conf.py`` describes. A line sets the size when
wsbrd reads it as ``size = <value>``: the key exactly ``size`` (``pan_size``,
``#size`` and ``size<tab>=`` are other keys or comments to wsbrd), one value,
nothing after it but a comment. Those are the active lines, and the last one
wins, so the edit:

- replaces the value on **every** active line, keeping its indent, spacing,
  trailing comment and line ending -- replacing only the last would leave an
  earlier line to become the effective one if the last is ever deleted;
- inserts ``size = X`` after the last active ``network_name`` line when there
  is no active size line (the file then runs AUTO), or appends it when there
  is no name line either;
- never uncomments a line, and leaves a ``size`` line wsbrd skips as a syntax
  error (``size = Large Net``) as it is.

It writes the size's full name, whatever abbreviation or case it was given,
then reads the result back as wsbrd would and refuses an edit that does not
come out as that size with the same network name.
"""

from __future__ import annotations

from src.core.gateway.rules.wsbrd_conf import (
    _C_SPACE,
    _parse_key_value,
    _strip_line,
    normalize_size,
    parse_wsbrd_conf,
)

_SIZE_KEY = "size"
_NAME_KEY = "network_name"


class SizeEditError(ValueError):
    """The size is not one wsbrd knows, or the edit did not come out as that size."""


def _active(raw_line: str) -> tuple[str, str] | None:
    """The key and value wsbrd reads from this line, or None when it reads none."""
    parsed = _parse_key_value(_strip_line(raw_line))
    return (parsed.key, parsed.value) if parsed is not None else None


def _replace_value(raw_line: str, value: str, size: str) -> str:
    """Swap ``value``, the last token before any comment, for ``size``; keep every other character."""
    cut = raw_line.find("#")
    body, rest = (raw_line[:cut], raw_line[cut:]) if cut >= 0 else (raw_line, "")
    if not rest and body.endswith("\r"):
        body, rest = body[:-1], "\r"
    value_end = len(body.rstrip(_C_SPACE))
    return body[: value_end - len(value)] + size + body[value_end:] + rest


def set_wsbrd_size(text: str, size: str) -> str:
    """Return ``text`` with the network size set to ``size``.

    Args:
        text: wsbrd.conf as read (line endings and undecodable bytes kept).
        size: A size wsbrd takes, in any case or abbreviated (``l``).

    Raises:
        SizeEditError: ``size`` is not one wsbrd knows, or the result does not
            read back as that size with the same network name.
    """
    canonical = normalize_size(size)
    if canonical is None:
        raise SizeEditError(f"{size!r} is not a network size wsbrd knows")

    lines = text.split("\n")
    active = [_active(line) for line in lines]
    size_rows = [(i, kv[1]) for i, kv in enumerate(active) if kv is not None and kv[0] == _SIZE_KEY]

    if size_rows:
        for i, value in size_rows:
            lines[i] = _replace_value(lines[i], value, canonical)
        edited = "\n".join(lines)
    else:
        name_rows = [i for i, kv in enumerate(active) if kv is not None and kv[0] == _NAME_KEY]
        new_line = f"{_SIZE_KEY} = {canonical}"
        if name_rows:
            anchor = name_rows[-1]
            lines.insert(anchor + 1, new_line + ("\r" if lines[anchor].endswith("\r") else ""))
            edited = "\n".join(lines)
        else:
            eol = "\r\n" if "\r\n" in text else "\n"
            if text and not text.endswith("\n"):
                text += eol
            edited = text + new_line + eol

    before, after = parse_wsbrd_conf(text), parse_wsbrd_conf(edited)
    if after.size != canonical or after.network_name != before.network_name:
        raise SizeEditError(f"Setting the size to {canonical} did not come out as {canonical} in wsbrd.conf")
    return edited
