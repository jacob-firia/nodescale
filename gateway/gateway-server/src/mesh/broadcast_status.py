# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The word every mesh advertisement carries.

Each advertisement the gateway sends carries a 16-bit status word, which every
node that hears it receives at the same moment. What the bits mean, and when
they change, is a product's business, so the mesh gateway only reads the word
from a :class:`BroadcastStatusProvider`. A pack that gives one
(``PackRegistration.broadcast_status_provider``) builds it from the word last
broadcast before a restart and changes it as it decides; with none, the
gateway reads :class:`NullBroadcastStatusProvider` and every advertisement
carries ``0x0000``.

When the word changes, whoever changed it calls the gateway's
``broadcast_word_changed()`` so the next advertisement goes out at once
rather than at the next interval.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class BroadcastStatusProvider(Protocol):
    """The read surface the mesh gateway consumes for each advertisement.

    Minimal by design: the only thing an advertisement needs is the 16-bit
    word to send. How the word is set belongs to the product that gives the
    provider, not to this port.
    """

    def current_status_word(self) -> int:
        """Return the 16-bit broadcast word the next advertisement should carry."""
        ...


class NullBroadcastStatusProvider:
    """Broadcast source for a product whose packs give none: every advert carries ``0x0000``.

    Stateless; there is nothing to update.
    """

    def current_status_word(self) -> int:
        return 0
