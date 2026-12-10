# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Maintained device-summary read model.

The device list endpoint builds a ``NodeSummaryFlat`` for every device in
the fleet on every request, then filters, sorts and slices it down to one page:
its cost grows with the fleet even when nothing has changed between requests,
and every open dashboard pays it again at each poll.

This model moves that cost off the request path. It keeps the summaries and
rebuilds only the ones something has reported a change to, so the steady-state
cost of a list request is a dict read rather than a fleet walk.

## Rebuild on read, not on write

Changes arrive in bursts — a poll sweep touches every node in the fleet within
a few hundred milliseconds — and reads are comparatively rare. Rebuilding on
each write would do the work N times between two reads; rebuilding on read does
it once, no matter how many marks arrived. The marks are therefore cheap
(a set insert) and the rebuild is lazy.

It also keeps this module a pure state-holder: it never reaches for a store, a
registry or a clock of its own. The two callables it is constructed with are
the only way it learns anything, which is what makes it exercisable in unit
tests with a dict standing in for the fleet.

## Rebuild on write, for the one write that is every poll

A poll ingest changes its device's row (connectivity counters, last-seen,
uptime move on every poll), and in a fleet every device is polled between
any two reads. Marking the row and rebuilding it on the next read therefore
put one build per device on every read -- the fleet walk this model exists to
take off the request path, merely deferred. So the poll path calls ``refresh``
instead: the one polled row is rebuilt there and then, on the write path, and
the next read finds nothing to do. It is the same trade the view-model cache
makes. The other triggers (an alarm, a configuration write, a context change)
are rare and still mark rows for the next read.

## The version moves only when a row does

``fleet_version`` is a change token for readers that memoize over the rows.
A rebuild that reproduces the row it replaces is not a change, so the version
moves only when a rebuilt row differs from the one it replaces, or a device
joins or leaves. Bumping on every rebuild would make a token that moves on
every poll, and a memo keyed on it would never hit.

## Why there is a staleness backstop

A summary is built from seven inputs: the device's config, its node (feature
data and connectivity), its alarm counts, its effective NV view, its live write
sync state, and whether it is commissioned. Most have a natural trigger — a
poll ingest, a write settling, an alarm transition. Live write sync state does
not: it is read straight from the commands manager, which nothing observes.

Rather than claim a trigger set that is complete and quietly serve stale rows
where it is not, ``max_stale_seconds`` bounds the error. With it set, an input
nobody marks is wrong for at most that interval instead of until the next
restart. It is a safety valve, not the mechanism, and it is kept per row: a
row older than the bound is rebuilt on the next read. A polled device's row is
rebuilt on every poll and so never reaches it; the rows it catches are those
of devices the gateway has stopped hearing from, a handful at a time rather
than the whole fleet at once.

Pure-Python core module: no I/O, all inputs as constructor parameters.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Generic, TypeVar

from src.core.shared import clock

if TYPE_CHECKING:
    from collections.abc import Callable

#: The summary type. Generic so the model can be unit-tested with a plain dict
#: standing in for ``NodeSummaryFlat``, and so this module needs no import
#: from the schema layer.
S = TypeVar("S")


class SummaryReadModel(Generic[S]):
    """Per-device summaries, kept current by invalidation rather than rebuild.

    Args:
        list_device_ids: The fleet's current device ids, in the order the list
            should hold them. Called on every read — it must be cheap (an id
            listing, not a summary build). This is also how the model learns
            about a device that appeared with nothing to mark it.
        build_one: Builds one device's summary, or returns None if the device
            is no longer there. Called only for devices needing a rebuild.
        max_stale_seconds: If set, a row this long past its last build is
            rebuilt on the next read. Bounds the error from an input with no
            trigger. None (the default) disables it — correct for tests and for
            any caller that can account for every input.
        monotonic: Clock source. Defaults to the shared injectable clock, so a
            test's ``TestClock`` decides when the staleness sweep falls due.
    """

    def __init__(
        self,
        *,
        list_device_ids: Callable[[], list[str]],
        build_one: Callable[[str], S | None],
        max_stale_seconds: float | None = None,
        monotonic: Callable[[], float] = clock.monotonic,
    ) -> None:
        self._list_device_ids = list_device_ids
        self._build_one = build_one
        self._max_stale_seconds = max_stale_seconds
        self._monotonic = monotonic

        self._summaries: dict[str, S] = {}
        self._dirty: set[str] = set()
        self._fleet_version = 0
        # When each held row was last built, for the staleness backstop.
        self._built_at: dict[str, float] = {}

        # Observability — cheap counters, read by the stats endpoint.
        self._reads = 0
        self._clean_reads = 0
        self._builds = 0

    # ------------------------------------------------------------------
    # Invalidation
    # ------------------------------------------------------------------

    def mark_dirty(self, device_id: str) -> None:
        """Note that *device_id*'s summary no longer reflects its inputs.

        Idempotent and O(1): a poll sweep may call this once per node and a
        burst of writes may call it repeatedly for one node, and the next read
        rebuilds that node exactly once either way.
        """
        self._dirty.add(device_id)

    def mark_all_dirty(self) -> None:
        """Invalidate every device.

        For fleet-wide boundaries — a site-context change, a site-wide command —
        where the change is to the context every summary is read against rather
        than to any one device.
        """
        self._dirty.update(self._summaries)

    def evict(self, device_id: str) -> None:
        """Drop a device outright, on delete."""
        self._summaries.pop(device_id, None)
        self._dirty.discard(device_id)
        self._built_at.pop(device_id, None)

    def refresh(self, device_id: str) -> None:
        """Rebuild *device_id*'s row now, on the write path.

        For the trigger that fires for every device between any two reads, a
        poll ingest: rebuilding here leaves the next read nothing to do. A
        device the model does not hold yet is left to the next read, whose
        membership check adds it.
        """
        if device_id not in self._summaries:
            return
        self._dirty.discard(device_id)
        if self._rebuild(device_id):
            self._fleet_version += 1

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def all_summaries(self) -> list[S]:
        """Every device's summary, rebuilding only what changed.

        The returned list is ordered by ``list_device_ids``, so a caller's sort
        sees the same starting order a from-scratch build would have produced.
        """
        self._reads += 1
        ids = self._list_device_ids()
        if not self._drain(ids):
            self._clean_reads += 1
        return [self._summaries[i] for i in ids if i in self._summaries]

    def settle(self) -> None:
        """Bring the model current without producing the list.

        For version readers: the fleet aggregates memoize on
        ``fleet_version`` alone and never call ``all_summaries()``, so the
        version they key on must advance as soon as the dirty set is
        drained -- not only when some list endpoint happens to read. Costs
        nothing when nothing is dirty; rebuilds exactly the dirty rows
        otherwise.
        """
        self._drain(self._list_device_ids())

    def _drain(self, ids: list[str]) -> bool:
        """Reconcile membership, drain the dirty set, advance the version.

        Returns True when the read had any work to do.
        """
        membership_changed = self._reconcile_membership(ids)
        self._mark_stale_rows()

        pending = self._dirty & set(ids)
        self._dirty.clear()

        rows_changed = False
        for device_id in pending:
            rows_changed = self._rebuild(device_id) or rows_changed

        if membership_changed or rows_changed:
            self._fleet_version += 1

        return bool(pending or membership_changed)

    def _rebuild(self, device_id: str) -> bool:
        """Rebuild one row. Returns whether it differs from the row it replaces."""
        summary = self._build_one(device_id)
        self._builds += 1
        if summary is None:
            # Gone between the id listing and its rebuild. Drop the row
            # rather than serve the previous one: a device that cannot be
            # built is not a device whose last known state is still true.
            self._built_at.pop(device_id, None)
            return self._summaries.pop(device_id, None) is not None
        previous = self._summaries.get(device_id)
        self._summaries[device_id] = summary
        self._built_at[device_id] = self._monotonic()
        return previous is None or summary != previous

    @property
    def fleet_version(self) -> int:
        """Bumped whenever a rebuild changed a summary, or a device joined or left.

        A rebuild that reproduces the row it replaces does not move it.
        Monotonic within a process, so two responses carrying the same value
        describe the same fleet state. Not durable across a restart — it is a
        change token, not an identity.
        """
        return self._fleet_version

    def stats(self) -> dict[str, int]:
        """Counters for the observability surface.

        ``clean_reads`` is the one that matters: it is the number of list
        requests that cost nothing but a dict read, which is the whole point of
        the model.
        """
        return {
            "devices": len(self._summaries),
            "dirty": len(self._dirty),
            "reads": self._reads,
            "clean_reads": self._clean_reads,
            "builds": self._builds,
            "fleet_version": self._fleet_version,
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _reconcile_membership(self, ids: list[str]) -> bool:
        """Sync the held set against the fleet. Returns whether it changed.

        A device that has just appeared has nothing that could have marked it,
        so membership is checked on every read rather than driven by an event.
        The check is over ids only — no summary is built here.
        """
        current = set(ids)
        held = set(self._summaries)

        added = current - held - self._dirty
        removed = held - current
        if added:
            self._dirty.update(added)
        for device_id in removed:
            self._summaries.pop(device_id, None)
            self._built_at.pop(device_id, None)
        # A mark for a device that is not a member is dropped with the rest of
        # the dirty set: there is no row to rebuild and nothing has changed.
        return bool(added or removed)

    def _mark_stale_rows(self) -> None:
        """Mark every row older than ``max_stale_seconds`` for a rebuild."""
        if self._max_stale_seconds is None:
            return
        cutoff = self._monotonic() - self._max_stale_seconds
        self._dirty.update(device_id for device_id, built_at in self._built_at.items() if built_at <= cutoff)
