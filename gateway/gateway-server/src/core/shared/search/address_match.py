# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Punctuation-insensitive matching for device identifier search.

A technician standing at a field unit identifies the unit in front of them by
whatever identifier is legible: the name someone gave it, the node id the
dashboard shows, or the hardware address printed on the label. The address is
the only one guaranteed to exist on an uncommissioned unit, and it is the one
that gets written down three different ways — ``34:10:F4…`` off a USB console,
``34-10-F4…`` off a spreadsheet, ``3410F4…`` off a label. None of those can be
the one true form the operator has to type.
"""

from __future__ import annotations

#: Characters that separate the bytes of a hardware address, stripped from both
#: sides of the comparison so any punctuation style finds any other.
_ADDRESS_SEPARATORS = str.maketrans("", "", ":-. ")


def matches_address_search(needle: str, *haystacks: str | None) -> bool:
    """Return True if ``needle`` appears in any haystack, ignoring separators.

    The raw substring test runs first and unchanged, so plain name search is a
    plain substring match; only if that misses do both sides get
    their address punctuation stripped and get compared again.

    An all-separator needle (``":::"``) is treated as no match — it would
    otherwise match every haystack, which is worse than matching none.
    """
    lowered = needle.lower()
    bare_needle = lowered.translate(_ADDRESS_SEPARATORS)

    for value in haystacks:
        if not value:
            continue
        haystack = value.lower()
        if lowered in haystack:
            return True
        if bare_needle and bare_needle in haystack.translate(_ADDRESS_SEPARATORS):
            return True

    return False
