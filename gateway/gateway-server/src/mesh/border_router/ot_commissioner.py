# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway as its Thread network's commissioner, through ``ot-daemon``'s CLI.

A new node joins with MeshCoP: the commissioner is told the node's factory
EUI-64 and its joining code (PSKd), the node proves it holds that code over a
DTLS session, and the commissioner's network hands it the network
credentials. The gateway is on the mesh already, so it is a native (on-mesh)
commissioner: ``commissioner start`` petitions the leader (the gateway itself,
most often) and the commissioner is active a moment later.

The commands, at the OpenThread commit ``deploy/openthread/Dockerfile`` pins:

* ``commissioner state``: ``disabled``, ``petitioning`` or ``active``.
* ``commissioner start``: begin petitioning. ``Already`` when it is running.
* ``commissioner joiner add <eui64> <pskd> <timeout>``: admit one node for
  ``timeout`` seconds. The daemon drops the entry itself when the window ends,
  and a short while after the node has joined.
* ``commissioner joiner remove <eui64>``: stop admitting it; ``NotFound`` when
  the daemon holds no such entry.

``commissioner joiner table`` is never sent: it prints every joining code.
The add is sent with ``redacted`` text, so the code is in no error message;
the daemon's image is built without its CLI log (``build-ot.sh``), so the line
is not in its log either.

The commissioner stops by itself when the leader drops it (no keep-alive
reached the leader: the leader moved, or the mesh re-formed), and a restart
of ot-daemon starts it disabled; either way the daemon's joiner table is
cleared. While any node is pending (added, and not yet joined, removed or
past its window), a watch reads the state every ``WATCH_INTERVAL_S`` and,
finding the commissioner disabled, starts it again and adds each such node
back for the rest of its window. An add that finds it disabled puts the
other pending nodes back the same way. So each pending node's joining code
is held in gateway-server's memory (a ``SecretStr``), and in no file, log
line or answer, until the node joins, is removed, or its window ends
(forgotten within one watch interval).

ot-daemon serves one control session at a time, and a new client (an
``ot-ctl`` on the host) closes the one in use. A command that finds the
session taken is sent up to ``SESSION_TAKEN_TRIES`` times in all before the
radio counts as not answering.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from src.mesh.border_router.contract import CommissionerError, JoinerCommissioner
from src.mesh.border_router.ot_ctl import OtCtlError, OtCtlSessionTakenError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from pydantic import SecretStr

    from src.mesh.border_router.contract import CommissionerState
    from src.mesh.border_router.ot_ctl import OtCtlClient, OtCtlResponse

#: How long the commissioner may take to become active once started. A
#: petition is one exchange with the leader, so this allows for a deep mesh.
START_TIMEOUT_S = 30.0
#: How often its state is read while it petitions.
_POLL_INTERVAL_S = 0.5
#: How often the watch reads the state while a node's window is open. The
#: leader drops a commissioner 50 s after its last keep-alive, so this finds
#: it stopped well within a joiner's window.
WATCH_INTERVAL_S = 10.0
#: How many times in all a command is sent while the daemon's session is taken.
SESSION_TAKEN_TRIES = 6
#: The wait between those tries.
_SESSION_TAKEN_INTERVAL_S = 0.5

log = logging.getLogger(__name__)

_STATES: frozenset[str] = frozenset({"disabled", "petitioning", "active"})


def _error_name(response: OtCtlResponse) -> str:
    """``InvalidState`` from ``Error 13: InvalidState``."""
    return (response.error or "").rsplit(":", 1)[-1].strip()


@dataclass(frozen=True)
class _Admission:
    pskd: SecretStr
    #: ``monotonic`` time its window ends.
    ends_at: float


class OtJoinerCommissioner(JoinerCommissioner):
    """``JoinerCommissioner`` over one ``ot-daemon``'s control client.

    Args:
        ctl: The daemon's control client.
        start_timeout_s: How long ``add_joiner`` waits for the commissioner to
            become active.
        watch_interval_s: How often the watch reads the state.
        sleep, monotonic: The clock, for tests.
        watch_sleep: The watch's wait between reads, for tests.
    """

    def __init__(
        self,
        ctl: OtCtlClient,
        *,
        start_timeout_s: float = START_TIMEOUT_S,
        watch_interval_s: float = WATCH_INTERVAL_S,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        watch_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._ctl = ctl
        self._start_timeout_s = start_timeout_s
        self._sleep = sleep
        self._monotonic = monotonic
        self._watch_interval_s = watch_interval_s
        self._watch_sleep = watch_sleep
        self._lock = asyncio.Lock()
        #: EUI-64 -> its code and window, for each pending node.
        self._admitted: dict[str, _Admission] = {}
        self._watch_task: asyncio.Task[None] | None = None

    async def _run(self, command: str, *, redacted: str | None = None) -> OtCtlResponse:
        for attempt in range(1, SESSION_TAKEN_TRIES + 1):
            try:
                return await self._ctl.run(command, redacted=redacted)
            except OtCtlSessionTakenError:
                if attempt == SESSION_TAKEN_TRIES:
                    break
                await self._sleep(_SESSION_TAKEN_INTERVAL_S)
            except OtCtlError:
                break
        raise CommissionerError("The Thread radio did not answer. Try again in a minute.", reason="unavailable")

    async def _read_state(self) -> str:
        response = await self._run("commissioner state")
        if _error_name(response) == "InvalidCommand":
            raise CommissionerError(
                "This gateway's Thread radio service has no commissioner. Update its openthread image.",
                reason="unsupported",
            )
        if response.error is not None or len(response.lines) != 1 or response.lines[0] not in _STATES:
            raise CommissionerError(
                "The Thread radio gave an answer this gateway does not understand. Try again in a minute.",
                reason="unavailable",
            )
        return response.lines[0]

    async def state(self) -> CommissionerState:
        try:
            state = await self._read_state()
        except CommissionerError as exc:
            return "unsupported" if exc.reason == "unsupported" else "unavailable"
        # _read_state answers only one of _STATES.
        return cast("CommissionerState", state)

    async def _ensure_active(self) -> bool:
        """Start the commissioner unless it is running, and wait for it. Returns whether it was disabled."""
        state = await self._read_state()
        if state == "active":
            return False
        started = state == "disabled"
        if started:
            response = await self._run("commissioner start")
            name = _error_name(response)
            if name == "InvalidState":
                raise CommissionerError(
                    "The gateway is not on a Thread network yet. Turn the radio on and wait for the network to form.",
                    reason="not_ready",
                )
            if response.error is not None and name != "Already":
                raise CommissionerError(
                    f"The Thread radio would not start its commissioner ({name}).", reason="unavailable"
                )
        deadline = self._monotonic() + self._start_timeout_s
        while (state := await self._read_state()) != "active":
            if state == "disabled" or self._monotonic() >= deadline:
                raise CommissionerError(
                    "The network's leader did not accept this gateway as its commissioner. "
                    "Another commissioner may be running; try again in a minute.",
                    reason="unavailable",
                )
            await self._sleep(_POLL_INTERVAL_S)
        return started

    async def _send_add(self, eui64: str, pskd: SecretStr, timeout_s: int) -> OtCtlResponse:
        return await self._run(
            f"commissioner joiner add {eui64} {pskd.get_secret_value()} {timeout_s}",
            redacted=f"commissioner joiner add {eui64} <joining code> {timeout_s}",
        )

    async def add_joiner(self, eui64: str, pskd: SecretStr, timeout_s: int) -> None:
        async with self._lock:
            if await self._ensure_active():
                await self._add_back(skip=eui64)
            response = await self._send_add(eui64, pskd, timeout_s)
            if response.error is None:
                self._admitted[eui64] = _Admission(pskd, self._monotonic() + timeout_s)
                self._start_watch()
        name = _error_name(response)
        if name == "NoBufs":
            raise CommissionerError(
                "The commissioner holds as many nodes as it can. Remove one, or wait for one to join or expire.",
                reason="full",
            )
        if response.error is not None:
            raise CommissionerError(
                f"The Thread radio would not add the node ({name}). Try again in a minute.", reason="unavailable"
            )

    async def remove_joiner(self, eui64: str) -> None:
        async with self._lock:
            response = await self._run(f"commissioner joiner remove {eui64}")
        # NotFound: the daemon dropped it already (it joined, or its window
        # ended). InvalidState: the commissioner is not running, so it admits
        # no one. Either way the node is no longer admitted.
        if _error_name(response) == "InvalidCommand":
            raise CommissionerError(
                "This gateway's Thread radio service has no commissioner. Update its openthread image.",
                reason="unsupported",
            )
        if response.error is not None and _error_name(response) not in {"NotFound", "InvalidState"}:
            raise CommissionerError(
                f"The Thread radio would not remove the node ({_error_name(response)}).", reason="unavailable"
            )
        self._admitted.pop(eui64, None)

    def forget(self, eui64: str) -> None:
        self._admitted.pop(eui64, None)

    def _start_watch(self) -> None:
        if self._watch_task is None or self._watch_task.done():
            self._watch_task = asyncio.ensure_future(self._watch())

    async def _watch(self) -> None:
        """While any node is pending, start a stopped commissioner again and add those nodes back."""
        while True:
            await self._watch_sleep(self._watch_interval_s)
            async with self._lock:
                now = self._monotonic()
                self._admitted = {eui64: a for eui64, a in self._admitted.items() if a.ends_at > now}
                if not self._admitted:
                    return
                try:
                    if await self._ensure_active():
                        log.warning(
                            "Thread commissioner had stopped with %d node(s) pending; started it again",
                            len(self._admitted),
                        )
                        await self._add_back()
                except CommissionerError as exc:
                    log.warning("Thread commissioner: could not keep it running for the nodes pending: %s", exc)
                except Exception:
                    log.exception("Thread commissioner: the watch over pending nodes failed a check")

    async def _add_back(self, skip: str | None = None) -> None:
        """Add each pending node back for the rest of its window, after the commissioner restarted."""
        for eui64, admission in list(self._admitted.items()):
            if eui64 == skip:
                continue
            remaining = math.ceil(admission.ends_at - self._monotonic())
            if remaining <= 0:
                continue
            response = await self._send_add(eui64, admission.pskd, remaining)
            if response.error is not None:
                log.warning("Thread commissioner: could not add %s back (%s)", eui64, _error_name(response))

    async def close(self) -> None:
        """Stop the watch and forget every node's code."""
        task, self._watch_task = self._watch_task, None
        self._admitted.clear()
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
