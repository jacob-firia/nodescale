# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A 48-bit MAC address as an int and as text.

A node carries a BLE MAC in the low six bytes of a uint64; the asset-tag
registry keys tags by that int. The mesh codec, the API and the persistence
layer show it as lowercase colon-separated hex. These two functions are the
one conversion between the forms.
"""

from __future__ import annotations

_MAC48_MASK = 0xFFFFFFFFFFFF


def format_mac48(value: int) -> str:
    """Render a raw 48-bit MAC as lowercase colon-separated hex."""
    masked = value & _MAC48_MASK
    return ":".join(f"{(masked >> shift) & 0xFF:02x}" for shift in (40, 32, 24, 16, 8, 0))


def parse_mac48(text: str) -> int | None:
    """Parse a colon- or dash-separated 48-bit MAC string to its raw int.

    Case-insensitive. Returns ``None`` for anything that is not exactly
    12 hex digits after separator removal (callers decide whether that is
    a 422 or a skip).
    """
    cleaned = text.replace(":", "").replace("-", "")
    if len(cleaned) != 12 or not all(c in "0123456789abcdefABCDEF" for c in cleaned):
        return None
    return int(cleaned, 16)
