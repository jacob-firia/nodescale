# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One fleet-wide answer, recomputed only when the fleet changes.

The aggregate endpoints — a pack's fleet KPIs, the monitoring dashboard,
triage — each reduce the whole fleet to a handful of numbers. Every one of them
recounts from scratch per request, so an idle overview page with several tiles
on a poll clock had the gateway counting the same unchanged fleet many times a
second. Measured at 600 devices: 105-400ms per endpoint, repeatedly, for
answers that were identical each time.

This wrapper ties the recompute to the fleet's version instead of to the
request. Reads between two changes are dict lookups; the first read after a
change pays the count once.

## Why it takes a version rather than its own invalidation rules

The version comes from the summary read model, which already tracks what
changed. Deriving from it makes a stale aggregate structurally impossible: an
aggregate can only be as old as the summaries it was computed from, and those
have exactly one place where their currency is decided. The alternative — each
aggregate observing the events it thinks it depends on — is the design where
one missed subscription serves a wrong number indefinitely, and where the
correctness argument has to be made once per aggregate.

Pure-Python core module: no I/O, all inputs as constructor parameters.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Generic, TypeVar

from src.core.shared import read_path_meter

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable

T = TypeVar("T")

#: Sentinel for "nothing computed yet". A plain None will not do: None is a
#: legitimate answer for several of these aggregates (a fleet with none of the
#: devices a KPI counts has no KPI), and using it as the empty marker would recompute forever.
_UNSET = object()


class DerivedReadModel(Generic[T]):
    """A memoized fleet-wide derivation, keyed on the fleet's version.

    Args:
        compute: Produces the value from the current fleet. Called at most once
            per version.
        version_of: A token for everything this value depends on. Any hashable:
            an aggregate that reads only the device fleet passes
            ``SummaryReadModel.fleet_version``, while one that also reads the
            state of a pack's service or the wall clock composes a tuple. Must be cheap —
            it is read on every access — and must move whenever *any* input
            does, or the model serves an answer built under other conditions.

            Only the last computed version is held, not a history: equality
            means "the answer I have is for this version", so a token that
            returns to an earlier value correctly recomputes.
        name: What the read-path meter calls this aggregate. Each read counts
            as ``aggregate_hit:<name>`` or ``aggregate_miss:<name>``, which is
            how the diagnostics read tells a memo that hits from one that
            recomputes on every poll -- the two return identical bodies. None
            counts nothing.
    """

    def __init__(
        self,
        *,
        compute: Callable[[], T],
        version_of: Callable[[], Hashable],
        name: str | None = None,
    ) -> None:
        self._compute = compute
        self._version_of = version_of
        self._hit_counter = read_path_meter.aggregate_hit(name) if name else None
        self._miss_counter = read_path_meter.aggregate_miss(name) if name else None
        self._value: object = _UNSET
        self._computed_at_version: object = _UNSET

        self._reads = 0
        self._computes = 0

    def get(self) -> T:
        """The current value, computing it only if the fleet has moved."""
        self._reads += 1
        version = self._version_of()
        if self._value is not _UNSET and self._computed_at_version == version:
            if self._hit_counter is not None:
                read_path_meter.count(self._hit_counter)
            return self._value  # type: ignore[return-value]

        if self._miss_counter is not None:
            read_path_meter.count(self._miss_counter)

        # Assigned only after compute() returns. A compute that raises — a
        # registry not yet populated during startup, say — must leave the model
        # believing it holds nothing, or one unlucky request would pin the
        # failure for every later read at this version.
        value = self._compute()
        self._computes += 1
        self._value = value
        self._computed_at_version = version
        return value

    def invalidate(self) -> None:
        """Force one recompute on the next read.

        For an input the fleet version does not cover — a setting changing the
        shape of the answer rather than the fleet it is computed over.
        """
        self._value = _UNSET
        self._computed_at_version = _UNSET

    def stats(self) -> dict[str, object]:
        return {
            "reads": self._reads,
            "computes": self._computes,
            "hits": self._reads - self._computes,
            "version": self._version_of(),
        }
