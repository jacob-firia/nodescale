# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The word the gateway's sentences use for a product's devices.

The core's sentences about many devices at once (the mesh health headline,
"All 12 devices reachable.") say "devices". A product whose people call its
devices something else names its noun, in the plural
(``PackRegistration.device_noun``), and those sentences use it. Two packs
naming one stop startup.

Pure module: no imports beyond the standard library.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["CORE_DEVICE_NOUN", "DEVICE_NOUN", "DeviceNoun"]

#: The core's word for many devices.
CORE_DEVICE_NOUN = "devices"


class DeviceNoun:
    """The composed product's noun for its devices, installed once per composed app."""

    def __init__(self) -> None:
        self._plural = CORE_DEVICE_NOUN

    def install(self, nouns: Mapping[str, str]) -> None:
        """Make this pack's noun the product's, replacing any installed before.

        ``nouns`` maps each pack that names a noun to it. Raises ``ValueError``
        naming the packs when more than one does, or naming the pack whose noun
        is blank, and then leaves the installed noun as it was.
        """
        if len(nouns) > 1:
            raise ValueError(f"more than one pack names the device noun: {sorted(nouns)}")
        if blank := sorted(pack for pack, noun in nouns.items() if not noun.strip()):
            raise ValueError(f"pack(s) {blank} name a blank device noun")
        self._plural = next(iter(nouns.values()), CORE_DEVICE_NOUN)

    def reset(self) -> None:
        self.install({})

    @property
    def plural(self) -> str:
        """The noun for many devices: the pack's, else ``devices``."""
        return self._plural


#: The noun of the product the process composed.
DEVICE_NOUN = DeviceNoun()
