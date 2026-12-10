# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Counts of the per-device work the read path does.

Every gateway-web screen reads by polling, so a GET route is paid for once per
open tab per interval, on the one event loop that also drives the mesh poller.
The routes that answer for the whole fleet are meant to come from read models
whose memo hits when nothing has changed. Whether they do is invisible from
outside: a hit and a miss return the same body, and timing them is unreliable
(the fastest of several samples is always the hit, which is how a memo that
missed on every poll once looked healthy in a benchmark).

So the read path counts what it does instead. Each builder that does one
device's worth of work increments a counter, and each memoized aggregate counts
its hits and misses. The counts answer two questions by number rather than by
stopwatch:

* **In the field** — is the memo hitting? ``GET /api/v1/diag/read-path`` serves
  :meth:`ReadPathMeter.snapshot`, the totals since the process started.
* **In tests** — how much work did *this* request do? :meth:`ReadPathMeter.scope`
  collects the counts made inside one ``with`` block (and the tasks and threads
  it starts) separately from everything else the process is doing, so a
  background loop running at the same moment cannot pollute the answer.

The counters are plain integers in a dict. An increment costs well under a
microsecond against a view-model build of several hundred, so they stay on in
production. The scope adds one context-variable read per count.

Pure module in ``core.shared`` so every bounded context may count into it.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

# ── Counter names ────────────────────────────────────────────────────────────

VM_BUILD = "vm_build"
"""One device's view model assembled (``build_node_view_model``)."""

VM_STORE = "vm_store"
"""The view-model cache stored a *changed* view model for a device.

The cache stores every rebuild, so its served freshness fields stay current;
this counts only the rebuilds whose change key differed, which are the ones
that move the cache's ``version``. A sweep of a fleet that changed nothing
counts zero."""

VM_ENCODE = "vm_encode"
"""One device's view model encoded to JSON for the device list.

The cache keeps each stored view model's bytes until a rebuild replaces the
object, so a read encodes only the devices rebuilt since the last read, plus any
device a pack serializes with the clock. That is bounded
by the page size rather than the fleet, and an encode costs a fraction of a
build, so it is not part of :data:`PER_DEVICE_WORK`."""

SUMMARY_BUILD = "summary_build"
"""One device's list-row summary built (``build_device_summary``)."""

STATE_RESOLVE = "state_resolve"
"""One device's five-facet state resolved (``resolve_device_state``)."""

ALARM_DETAIL_BUILD = "alarm_detail_build"
"""One alarm's detail row built (``build_alarm_detail``)."""

PER_DEVICE_WORK: tuple[str, ...] = (VM_BUILD, SUMMARY_BUILD, STATE_RESOLVE)
"""The framework's counters whose sum is "work that grows with the number of devices".

A view-model build resolves the device's state inside it, so one rebuilt
device shows as one ``vm_build`` plus one ``state_resolve``. The sum is a
count of work done, not of devices touched. A pack adds its own per-device
counters with :func:`register_per_device_work`."""

# Per-device counters packs registered, in registration order.
_pack_per_device_work: list[str] = []


def register_per_device_work(kind: str) -> str:
    """Count a pack's per-device counter *kind* in :func:`per_device_work`.

    A pack whose aggregates do work per device (extracting one device's
    feature data, say) names the counter once, at import, and counts into it
    with :meth:`ReadPathMeter.count`. Returns *kind*, so the pack can keep it
    as its constant. Registering a name twice registers it once.
    """
    if kind not in PER_DEVICE_WORK and kind not in _pack_per_device_work:
        _pack_per_device_work.append(kind)
    return kind


def per_device_work_kinds() -> tuple[str, ...]:
    """Every counter :func:`per_device_work` sums: the framework's, then the packs'."""
    return (*PER_DEVICE_WORK, *_pack_per_device_work)


def aggregate_hit(name: str) -> str:
    """Counter name for a memoized aggregate answering from its memo."""
    return f"aggregate_hit:{name}"


def aggregate_miss(name: str) -> str:
    """Counter name for a memoized aggregate recomputing its answer."""
    return f"aggregate_miss:{name}"


def per_device_work(counts: dict[str, int]) -> int:
    """The sum of the per-device counters (:func:`per_device_work_kinds`) in *counts*."""
    return sum(counts.get(kind, 0) for kind in per_device_work_kinds())


# ── The meter ────────────────────────────────────────────────────────────────

# The counts of the innermost open scope, if any. A context variable rather
# than a field so a scope sees only the work of the code running inside it:
# asyncio tasks and worker threads started inside the block inherit the
# context, and so the same dict, while a background loop started earlier
# does not.
_scope: ContextVar[dict[str, int] | None] = ContextVar("read_path_meter_scope", default=None)


class ReadPathMeter:
    """Process-wide read-path counters, plus optional per-block scopes."""

    __slots__ = ("_counts",)

    def __init__(self) -> None:
        self._counts: dict[str, int] = {}

    def count(self, kind: str, n: int = 1) -> None:
        """Add *n* to the counter *kind*, and to the enclosing scope's if any."""
        self._counts[kind] = self._counts.get(kind, 0) + n
        scoped = _scope.get()
        if scoped is not None:
            scoped[kind] = scoped.get(kind, 0) + n

    def snapshot(self) -> dict[str, int]:
        """A copy of every counter since the process started (or the last reset)."""
        return dict(sorted(self._counts.items()))

    @contextlib.contextmanager
    def scope(self) -> Iterator[dict[str, int]]:
        """Collect the counts made inside the block into the dict it yields.

        Scopes nest: an inner block's counts reach only the inner dict, so a
        caller measuring one request inside a larger measured sequence gets
        that request alone.
        """
        counts: dict[str, int] = {}
        token = _scope.set(counts)
        try:
            yield counts
        finally:
            _scope.reset(token)

    def reset(self) -> None:
        """Zero every counter. For test isolation; production never calls it."""
        self._counts.clear()


METER = ReadPathMeter()
"""The process's meter. Builders count into it; the diagnostics route reads it."""


def count(kind: str, n: int = 1) -> None:
    """Shorthand for ``METER.count`` at the instrumentation sites."""
    METER.count(kind, n)
