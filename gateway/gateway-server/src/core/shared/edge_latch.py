# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""EdgeLatch — report a failure once per outage, not once per attempt.

A polling loop re-observes the same broken state every tick. Recording an
error on each observation turns one outage into hundreds of records, evicts
unrelated history from the bounded ErrorStore ring, and makes any count the
cloud computes meaningless.

This latch collapses that to the transition. ``latch(key)`` returns True only
on the working-to-broken edge; every repeat while still broken returns False.
``release(key)`` re-arms, so the next genuine outage reports again.

There is deliberately no time cap. A code that never re-arms is a bug in the
caller's recovery detection, and hiding it behind an expiry would make that
bug invisible. Add a cap only if field data shows real flapping.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Hashable


class EdgeLatch:
    """Tracks which subjects are currently in a reported-broken state."""

    __slots__ = ("_broken",)

    def __init__(self) -> None:
        self._broken: set[Hashable] = set()

    def latch(self, key: Hashable) -> bool:
        """Mark *key* broken. True only if this call is the transition.

        Callers use the return value as the "should I report this?" decision:

            if self._latch.latch("provider"):
                self._reporter.report(...)
        """
        if key in self._broken:
            return False
        self._broken.add(key)
        return True

    def release(self, key: Hashable) -> None:
        """Mark *key* recovered, re-arming it. A no-op if it was not latched."""
        self._broken.discard(key)

    def is_latched(self, key: Hashable) -> bool:
        """Whether *key* is currently in the reported-broken state."""
        return key in self._broken

    def latched_keys(self) -> frozenset[Hashable]:
        """Snapshot of every currently-broken subject.

        Callers that must re-arm by *absence* — a poll result that no longer
        lists a source it listed last tick — diff against this.
        """
        return frozenset(self._broken)
