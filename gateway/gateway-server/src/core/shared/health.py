# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Component health registry — what is broken *now*, as distinct from what broke.

The gateway already records typed error *events* to the ErrorStore ring. Those
answer "what happened at 03:12". They cannot answer "is this site degraded
right now", and no amount of reading them will: a ring of past events cannot
tell a fault that recovered from one that is still live, and a bounded ring
silently forgets an outage that started long enough ago.

So health is tracked separately, as state. One in-memory map of
``component -> (state, reason, since)``, one worst-wins roll-up, and a read
surface the operator UI and the cloud heartbeat both consume.

**Two ways in, on purpose.** Most components have a transition seam — a place
in the code that already knows the moment the thing changed — and those *push*
via ``report_health``. A few only expose counters or a cached status probe with
no seam to hook (the RCP service, a status row a pack adds), so they register a
*supplier* callable that the registry reads at snapshot time. Both kinds land
in the same table and count the same way toward the roll-up; the difference is
invisible to every reader.

**UNKNOWN is not bad news.** A gateway with no key configured for an outside
data provider has a component for it that has never reported. Treating that as DOWN would
make every minimally-configured site read as broken, which makes the roll-up
useless to alert on. UNKNOWN is therefore excluded from the roll-up entirely
and never appears in the non-OK list. An all-UNKNOWN registry rolls up UNKNOWN
rather than OK, because "nothing has been measured" is not "everything is
fine".
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from src.core.shared.clock import Clock

_log = logging.getLogger(__name__)

# The four states, as plain strings. Deliberately not an Enum: the reporting
# port takes ``state: str`` so a bounded context can name a level without
# importing this module, exactly as ErrorReportingPort takes a plain int
# severity. The constants exist for call sites that would rather not retype
# a literal.
OK: Final = "OK"
DEGRADED: Final = "DEGRADED"
DOWN: Final = "DOWN"
UNKNOWN: Final = "UNKNOWN"

VALID_STATES: Final[frozenset[str]] = frozenset({OK, DEGRADED, DOWN, UNKNOWN})

# Worst wins. UNKNOWN is absent by construction — it is filtered out before
# any comparison, so giving it a rank would only invite someone to use it.
_RANK: Final[dict[str, int]] = {OK: 0, DEGRADED: 1, DOWN: 2}


@dataclass(frozen=True, slots=True)
class ComponentHealth:
    """One component's current state.

    ``since`` is when the component entered ``state`` — not when it was last
    heard from. A component that has been DOWN for six hours keeps the
    six-hour-old timestamp no matter how many times the same DOWN is
    re-reported, which is what makes "degraded since 03:12" truthful.
    """

    component: str
    state: str
    reason: str | None
    since: datetime


class HealthRegistry:
    """In-memory component health, with a worst-wins roll-up.

    Thread-safe: pushed reports arrive from a pack's periodic evaluation (which
    may run under its own lock on the poll loop) while snapshots are served from
    request handlers, and FastAPI may run a sync route in a worker thread.
    The lock is uncontended in practice and guards a dict update.
    """

    __slots__ = ("_clock", "_lock", "_state", "_suppliers")

    def __init__(self, *, clock: Clock | None = None) -> None:
        self._state: dict[str, ComponentHealth] = {}
        self._suppliers: dict[str, Callable[[], tuple[str, str | None]]] = {}
        self._clock = clock
        self._lock = threading.Lock()

    # ── Write side ───────────────────────────────────────────────────────

    def report_health(self, component: str, state: str, reason: str | None = None) -> None:
        """Record *component*'s current state.

        Idempotent by design: call it every evaluation cycle. ``since`` moves
        only when ``state`` actually changes, so the caller never has to
        detect the edge itself — unlike the error path, where the edge is the
        whole point and an ``EdgeLatch`` supplies it.

        Raises:
            ValueError: if *state* is not one of the four valid states. A
                typo'd state would otherwise sit in the table reading as
                neither OK nor broken, and silently drop out of the roll-up.
        """
        if state not in VALID_STATES:
            msg = f"invalid health state {state!r}; expected one of {sorted(VALID_STATES)}"
            raise ValueError(msg)
        with self._lock:
            self._apply(component, state, reason)

    def register_supplier(
        self,
        component: str,
        supplier: Callable[[], tuple[str, str | None]],
    ) -> None:
        """Register a pull-only component, read at snapshot time.

        For components with no transition seam to push from — a cached status
        probe, a counter. *supplier* returns ``(state, reason)`` and must not
        block: it runs on every health read, on the event loop, with the
        registry's lock held. A component whose state takes I/O to learn has
        a background task probe it and the supplier return the last answer.
        It may raise; the registry reports UNKNOWN rather than letting one bad
        probe deny the operator every other component's state.
        """
        with self._lock:
            self._suppliers[component] = supplier

    # ── Read side ────────────────────────────────────────────────────────

    def snapshot(self) -> dict[str, ComponentHealth]:
        """Every known component's current state, suppliers included."""
        with self._lock:
            self._poll_suppliers()
            return dict(self._state)

    def rollup(self) -> str:
        """The worst state across all components, ignoring UNKNOWN.

        Returns UNKNOWN when nothing is known — an empty registry, or one
        where every component is UNKNOWN.
        """
        with self._lock:
            self._poll_suppliers()
            ranked = [_RANK[h.state] for h in self._state.values() if h.state in _RANK]
        if not ranked:
            return UNKNOWN
        worst = max(ranked)
        return next(state for state, rank in _RANK.items() if rank == worst)

    def non_ok_components(self, *, limit: int | None = None) -> list[ComponentHealth]:
        """Components that are DEGRADED or DOWN, worst first.

        The exception list, not the whole table: this is what the heartbeat
        carries, and a payload that grows with the component count would make
        every gateway's heartbeat a function of its configuration. UNKNOWN is
        excluded for the same reason it is excluded from the roll-up.
        """
        with self._lock:
            self._poll_suppliers()
            entries = [h for h in self._state.values() if h.state in (DEGRADED, DOWN)]
        entries.sort(key=lambda h: -_RANK[h.state])  # stable: insertion order within a rank
        return entries[:limit] if limit is not None else entries

    # ── Internals ────────────────────────────────────────────────────────

    def _apply(self, component: str, state: str, reason: str | None) -> None:
        """Update one row, moving ``since`` only on a state change. Caller holds the lock."""
        previous = self._state.get(component)
        if previous is not None and previous.state == state:
            if previous.reason != reason:
                # Same state, new explanation: keep the original ``since``.
                # A source that goes from "no_comms" to "auth_invalid" has not
                # started being down again, it has only become explicable.
                self._state[component] = ComponentHealth(
                    component=component, state=state, reason=reason, since=previous.since
                )
            return
        self._state[component] = ComponentHealth(component=component, state=state, reason=reason, since=self._now())

    def _poll_suppliers(self) -> None:
        """Read every pull component into the table. Caller holds the lock."""
        for component, supplier in self._suppliers.items():
            try:
                state, reason = supplier()
            except Exception:  # noqa: BLE001  # a probe that cannot answer proves nothing
                _log.debug("health supplier for %s failed", component, exc_info=True)
                state, reason = UNKNOWN, "supplier_error"
            if state not in VALID_STATES:
                _log.debug("health supplier for %s returned %r", component, state)
                state, reason = UNKNOWN, "supplier_error"
            self._apply(component, state, reason)

    def _now(self) -> datetime:
        if self._clock is not None:
            return self._clock.now()
        from src.core.shared.clock import get_clock

        return get_clock().now()
