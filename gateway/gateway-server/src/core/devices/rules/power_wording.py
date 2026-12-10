# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The words a product gives the core's power readings.

The ``pwr`` feature set is the core's, but what some of its values should be
called depends on the board a product puts behind it: what a heater mode
(``pwr.htrMode``) names, say, is whatever that board's heater does in it. The
core labels none of them; a pack's ``PackRegistration.heater_mode_labels``
labels each mode for its product, and a mode no pack labels reads ``Unknown``.

Pure module: no imports beyond the standard library.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = [
    "POWER_WORDING",
    "UNKNOWN_HEATER_MODE",
    "PowerWording",
]

#: The label of a heater mode no one labels.
UNKNOWN_HEATER_MODE = "Unknown"


class PowerWording:
    """The words the composed packs give the power readings, installed once per composed app."""

    def __init__(self) -> None:
        self._heater_modes: Mapping[int, str] = MappingProxyType({})

    def install(self, *, heater_mode_labels: Iterable[tuple[int, str]] = ()) -> None:
        """Make these the packs' words, replacing any installed before.

        Raises ``ValueError`` naming each heater mode two packs label, and then
        leaves the installed words as they were.
        """
        modes: dict[int, str] = {}
        twice: list[int] = []
        for mode, label in heater_mode_labels:
            if mode in modes:
                twice.append(mode)
            modes[mode] = label
        if twice:
            raise ValueError(f"more than one pack labels heater mode(s) {sorted(set(twice))}")
        self._heater_modes = MappingProxyType(modes)

    def reset(self) -> None:
        self.install()

    def heater_mode_label(self, mode: int) -> str:
        """The label of a heater mode: a pack's, else ``Unknown``."""
        return self._heater_modes.get(mode, UNKNOWN_HEATER_MODE)


#: The words of the product the process composed.
POWER_WORDING = PowerWording()
