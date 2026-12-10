# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The response fields a pack fills from the wall clock when it answers.

Some fields of a pack's responses carry the moment the request was answered
rather than anything the gateway recorded: a summary window's start, counted
back from now, say. A recorded answer cannot reproduce one, so whatever replays
recorded answers and compares them (the golden master's normalizer) masks each
field the composed packs name in ``PackRegistration.wall_clock_fields``, by
its serialized name, wherever it appears.

Pure module: no imports beyond the standard library.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["WALL_CLOCK_FIELDS", "WallClockFields"]


class WallClockFields:
    """The wall-clock fields the composed packs name, installed once per composed app."""

    def __init__(self) -> None:
        self._names: frozenset[str] = frozenset()

    def install(self, names: Iterable[str]) -> None:
        """Make these the wall-clock fields, replacing any installed before."""
        self._names = frozenset(names)

    def reset(self) -> None:
        self.install(())

    def names(self) -> frozenset[str]:
        """The serialized names of every wall-clock field the composed packs fill."""
        return self._names


#: The wall-clock fields of the product the process composed.
WALL_CLOCK_FIELDS = WallClockFields()
