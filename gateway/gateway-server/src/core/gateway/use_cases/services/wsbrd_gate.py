# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One gate for every operation that stops, starts or rewrites wsbrd.

wsbrd, the Wi-SUN border router, is the mesh radio. Several things in
gateway-server change it: an RCP network reset, the automatic Ring 3 restart,
a network size change, starting or restarting the radio from the Wi-SUN card,
and a network rename. Any two at once go wrong -- a reset stopping the radio
while a size change waits for it to come up reads as a failed size change, and
the undo then restarts it a third time. So all of them pass this one gate.

The gate never queues. A second caller is refused at once with
``WsbrdBusyError``, which names what holds the gate; the HTTP layer turns that
into a 409. An operator who pressed a button learns now that it cannot run,
rather than minutes later when the first operation ends and theirs starts on
a mesh that has changed under them.

There is exactly one gate per process, on ``app.state``. gateway-server runs
as one uvicorn process with one event loop, so one ``asyncio.Lock`` is enough.

Two ways to hold it:

- ``async with gate.hold(holder):`` for an operation that runs inside one call
  (an RCP reset, a Ring 3 restart);
- ``hold = await gate.acquire(holder)`` ... ``hold.release()`` for one that
  outlives the request that started it -- a background job, or a rename that
  keeps the radio to itself from the first node push until the switch is
  done, across several requests. Whoever holds the ``WsbrdGateHold`` owns the
  gate until it releases it.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Optional

from src.core.gateway.exceptions import WsbrdBusyError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


class WsbrdGateHold:
    """Proof of holding the gate; ``release()`` gives it up (once)."""

    def __init__(self, gate: WsbrdGate, holder: str) -> None:
        self._gate = gate
        self.holder = holder
        self._released = False

    @property
    def released(self) -> bool:
        """Whether this hold has been given up."""
        return self._released

    def release(self) -> None:
        """Give up the gate. A second call does nothing."""
        if self._released:
            return
        self._released = True
        self._gate._release(self)


class WsbrdGate:
    """The single lock every wsbrd operation takes, refusing rather than waiting."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._hold: Optional[WsbrdGateHold] = None

    @property
    def holder(self) -> Optional[str]:
        """What holds the gate now, or None when it is free."""
        return self._hold.holder if self._hold is not None else None

    def is_held(self) -> bool:
        """Whether some operation holds the gate."""
        return self._lock.locked()

    async def acquire(self, holder: str) -> WsbrdGateHold:
        """Take the gate, or raise ``WsbrdBusyError`` naming what holds it.

        Args:
            holder: What is taking it, as a phrase that completes "The mesh
                radio is busy with ...", e.g. "a network size change".

        Raises:
            WsbrdBusyError: The gate is held.
        """
        if self._lock.locked():
            raise WsbrdBusyError(self.holder or "another operation")
        # Cannot wait: the lock is free and nothing awaits between the check
        # and this call, so acquiring it completes without suspending.
        await self._lock.acquire()
        self._hold = WsbrdGateHold(self, holder)
        return self._hold

    @asynccontextmanager
    async def hold(self, holder: str) -> AsyncIterator[WsbrdGateHold]:
        """Hold the gate for the body of an ``async with``; see ``acquire``."""
        held = await self.acquire(holder)
        try:
            yield held
        finally:
            held.release()

    def _release(self, hold: WsbrdGateHold) -> None:
        # A hold released after the gate passed to someone else must not free
        # the new holder's gate; release() runs once per hold, so this only
        # guards against a hold outliving its turn.
        if hold is not self._hold:
            return
        self._hold = None
        self._lock.release()
