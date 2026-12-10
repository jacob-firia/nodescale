# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fleet-wide aggregate endpoints, served from memoized derivations.

An aggregate endpoint reduces the whole fleet to a handful of numbers, and a
count from scratch per request is expensive: at 600 devices each costs between
100ms and 400ms, and several sit on tiles with their own poll clock. An idle
overview page therefore had the gateway counting the same unchanged fleet many
times a second.

This service memoizes the part of each answer that depends on the fleet, so the
count happens once per change instead of once per request, and finishes it per
request with whatever depends on the moment of the read. The core owns one
aggregate, the monitoring dashboard; packs add theirs by name
(``PackServices.fleet_aggregates``), each as ``AggregateParts``.

## What the version has to cover

A memoized value is only correct if its version moves whenever *any* of its
inputs does — and it is only useful if the version moves on *nothing else*. A
screen reads once per poll interval, with a mesh poll sweep in between, so a
token that moves on every poll recomputes on every read and the memo is pure
overhead.

* **A fold of the cached view models** is keyed on the view-model cache's
  ``version``, which moves exactly when a cached view model changes. A
  site-context change reaches it the same way: the composition root
  rebuilds every cached view model on such a change, before the next request
  can read.
* **An answer that also depends on which devices are configured as what** adds
  a count of configuration writes (``ChangeCount``).
* **An answer assembled from maintained rows** is keyed on the rows' version,
  which moves only when a rebuilt row differs from the one it replaces.
* **The dashboard** memoizes, per filter combination, its device counts and
  which devices the filter selects, keyed on the cache's version and the count
  of configuration writes. Its other sections are read per request: alarm
  counts (an alarm's value is updated in place, with nothing to version it),
  temperatures (one feature-set read per selected device) and host metrics.
* **The wall clock** is never in a token. An answer that reads it computes that
  part in ``finish``, per request, on top of the reused fleet part. (One token
  once carried a two-second clock bucket, which made a tab polling every five
  seconds miss on every read.)

None of these keys on the device summaries' version. Every poll changes a
device's summary row (its poll counters and last-seen time), so a token built
on it moved on every poll and every read after a poll sweep recomputed.

## When the cache is switched off

The view-model cache is an operator setting. With it off, nothing feeds the
cache and its version stops moving, so a memo keyed on it would serve one answer
forever. Every aggregate therefore asks ``cache_enabled`` first, and with the
cache off computes from scratch on every request — the same answer the routes
give with no read model at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Generic, Protocol, TypeVar

from src.core.devices.aggregate.derived_read_model import DerivedReadModel
from src.core.shared import read_path_meter

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Mapping

    from src.core.devices.rules.node_view_model_base import NodeViewModelBase

F = TypeVar("F")


class FleetViewModels(Protocol):
    """What the aggregates read of the view-model cache."""

    @property
    def version(self) -> int: ...

    def all_node_vms(self) -> list[NodeViewModelBase]: ...


@dataclass(frozen=True)
class AggregateParts(Generic[F]):
    """How to produce one aggregate: a memoizable fleet part, finished per request.

    Attributes:
        from_scratch: The whole answer, computed from the live twins with no
            memo. Served when the view-model cache is off, and the oracle the
            memoized path is tested against.
        fleet_part: Everything in the answer that depends on the fleet alone.
            Called at most once per ``version_of`` value.
        version_of: A token that moves exactly when an input of
            ``fleet_part`` does.
        finish: Turns the fleet part into the response, adding what is
            computed per request (a clock reading). Must be cheap: it runs on
            every read, hit or miss.
    """

    from_scratch: Callable[[], Any]
    fleet_part: Callable[[], F]
    version_of: Callable[[], Hashable]
    finish: Callable[[F], Any]


class _Overlaid(Generic[F]):
    """One aggregate served as a memoized fleet part plus a per-request finish."""

    def __init__(self, parts: AggregateParts[F], *, cache_enabled: Callable[[], bool], name: str) -> None:
        self._parts = parts
        self._cache_enabled = cache_enabled
        self._miss_counter = read_path_meter.aggregate_miss(name)
        self.model: DerivedReadModel[F] = DerivedReadModel(
            compute=parts.fleet_part, version_of=parts.version_of, name=name
        )

    def get(self) -> Any:
        if not self._cache_enabled():
            # Nothing feeds the cache while it is off, so its version would
            # hold still across real changes. Drop the memo too, so switching
            # the cache back on cannot resurrect an answer from before.
            self.model.invalidate()
            read_path_meter.count(self._miss_counter)
            return self._parts.from_scratch()
        return self._parts.finish(self.model.get())


class ChangeCount:
    """A version for an input with no version of its own: it counts the writes.

    Registered as a store observer for a record type, it moves on every write
    to that type and on nothing else.
    """

    def __init__(self) -> None:
        self._count = 0

    def bump(self, *_: object) -> None:
        self._count += 1

    def __call__(self) -> int:
        return self._count


#: Ceiling on how many distinct argument tuples a keyed aggregate will memoize.
#: The dashboard's key space is three optional booleans — 27 combinations, of
#: which the UI sends one or two — so this is never reached in practice. It
#: exists so that a future caller keying on something unbounded degrades to
#: "computes every time" rather than to a memory leak.
MAX_KEYED_SLOTS = 64


class _KeyedSlot:
    """An aggregate part whose value depends on its arguments as well as the fleet.

    The monitoring dashboard is filtered by device capability, so one memoized
    value would serve a one-kind count to a request that asked for the
    whole fleet. Each distinct argument tuple gets its own entry, all keyed on
    the same version, so a fleet change still invalidates every variant at
    once.

    The compute function is supplied per call rather than at construction:
    the dashboard's use case is built from request-scoped dependencies and
    does not exist when the composition root wires this service.
    """

    def __init__(self, version_of: Callable[[], Hashable], *, cache_enabled: Callable[[], bool], name: str) -> None:
        self._version_of = version_of
        self._cache_enabled = cache_enabled
        self._hit = read_path_meter.aggregate_hit(name)
        self._miss = read_path_meter.aggregate_miss(name)
        self._entries: dict[Hashable, tuple[Hashable, Any]] = {}

    def get(self, key: Hashable, compute: Callable[[], Any]) -> Any:
        if not self._cache_enabled():
            # The version is the cache's, which stops moving while the cache
            # is off; compute every read, and start clean when it comes back.
            self._entries.clear()
            read_path_meter.count(self._miss)
            return compute()
        version = self._version_of()
        entry = self._entries.get(key)
        if entry is not None and entry[0] == version:
            read_path_meter.count(self._hit)
            return entry[1]
        read_path_meter.count(self._miss)
        value = compute()
        if entry is not None or len(self._entries) < MAX_KEYED_SLOTS:
            # Past the ceiling the memo is not doing its job anyway -- the
            # keys are not repeating. Answer correctly and remember nothing
            # rather than grow without bound.
            self._entries[key] = (version, value)
        return value

    def invalidate(self) -> None:
        self._entries.clear()

    def stats(self) -> dict[str, object]:
        return {"keys": len(self._entries)}


#: The name the core's own aggregate, the dashboard, is reported under; no pack
#: aggregate may take it.
DASHBOARD = "dashboard"


class FleetAggregateService:
    """Memoized access to the fleet-wide aggregate responses.

    Each aggregate is a use case already bound to its dependencies by the
    composition root, given by name. This service adds no knowledge of what
    they compute — only of when an answer, or the fleet part of one, can be
    reused.
    """

    def __init__(
        self,
        *,
        cache_enabled: Callable[[], bool],
        aggregates: Mapping[str, AggregateParts[Any]],
        dashboard_version_of: Callable[[], Hashable],
    ) -> None:
        if DASHBOARD in aggregates:
            raise ValueError(f"the aggregate name {DASHBOARD!r} is the core's own")
        self._aggregates = {
            name: _Overlaid(parts, cache_enabled=cache_enabled, name=name) for name, parts in aggregates.items()
        }
        # Keyed, and with its compute supplied per call — see _KeyedSlot.
        self._dashboard = _KeyedSlot(dashboard_version_of, cache_enabled=cache_enabled, name=DASHBOARD)

    def names(self) -> tuple[str, ...]:
        """The names of the aggregates the packs gave, in the order they were given."""
        return tuple(self._aggregates)

    def get(self, name: str) -> Any:
        """The answer of the aggregate named *name*; ``KeyError`` when none has that name."""
        return self._aggregates[name].get()

    def dashboard(self, key: Hashable, compute: Callable[[], Any]) -> Any:
        """The dashboard's fleet part for one filter combination.

        Args:
            key: A hashable identifying the filter combination — the caller's
                own arguments. Two requests with the same key share a part.
            compute: Builds the part for that key. Called on a miss, and on
                every read while the view-model cache is off.
        """
        return self._dashboard.get(key, compute)

    def invalidate_all(self) -> None:
        """Force every aggregate to recompute once.

        For a change that alters the shape of an answer rather than the fleet
        it is computed over — a settings write changing what counts as faulted.
        """
        for aggregate in self._aggregates.values():
            aggregate.model.invalidate()
        self._dashboard.invalidate()

    def stats(self) -> dict[str, dict[str, object]]:
        return {
            **{name: aggregate.model.stats() for name, aggregate in self._aggregates.items()},
            DASHBOARD: self._dashboard.stats(),
        }
