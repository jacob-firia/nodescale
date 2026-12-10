# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the fleet-aggregate memoization layer.

The fleet-wide aggregates are the most expensive reads the gateway serves —
100ms to 400ms each at 600 devices — and several sit on tiles with their own
poll clock. Memoizing them is only safe if the version they are keyed on moves
whenever any of their inputs does, and only useful if it moves on nothing else,
so most of this file is about that: a change to the fleet or the configuration
must reach the answer, and the clock must reach the part of an answer computed
per request without costing the rest of the answer its memo.

The core owns the dashboard's slot; a pack adds aggregates by name. Here a
stand-in ``count`` aggregate plays a pack's part.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from src.core.devices.aggregate.fleet_aggregate_service import (
    DASHBOARD,
    MAX_KEYED_SLOTS,
    AggregateParts,
    FleetAggregateService,
)
from src.core.shared import clock

pytestmark = pytest.mark.unit

COUNT = "count"


class Site:
    """Stand-in for the fleet, the site context, the view-model cache and the clock.

    ``fleet`` and ``context`` stand for the device summaries' version and the
    site context: inputs that move on every poll or context change, and that no
    aggregate may key on, so a test that moves them shows nothing recounts.
    """

    def __init__(self) -> None:
        self.fleet = 1
        self.context = "initial"
        self.cache_on = True
        self.calls: dict[str, int] = {"count": 0, "count_scratch": 0, "dashboard": 0}
        self.view_models = _ViewModels()
        self.configs = 0

    def count_scratch(self) -> str:
        self.calls["count_scratch"] += 1
        return f"count_scratch:{self.fleet}:{self.context}"

    def fold_count(self) -> str:
        self.calls["count"] += 1
        return f"count:{self.view_models.version}"

    def dashboard_part(self) -> str:
        self.calls["dashboard"] += 1
        return f"dashboard:{self.view_models.version}:{self.configs}"

    def count_parts(self) -> AggregateParts[str]:
        return AggregateParts(
            from_scratch=self.count_scratch,
            fleet_part=self.fold_count,
            version_of=lambda: self.view_models.version,
            finish=lambda fleet: f"{fleet}@{clock.now().isoformat()}",
        )

    def service(self) -> Bound:
        return Bound(
            FleetAggregateService(
                cache_enabled=lambda: self.cache_on,
                aggregates={COUNT: self.count_parts()},
                dashboard_version_of=lambda: (self.view_models.version, self.configs),
            ),
            self.dashboard_part,
        )


class _ViewModels:
    """Stand-in for the view-model cache: a version and nothing to fold."""

    def __init__(self) -> None:
        self.version = 1

    def all_node_vms(self) -> list[Any]:
        return []


@pytest.fixture
def frozen_clock():  # type: ignore[no-untyped-def]
    test_clock = clock.TestClock(start=datetime(2026, 6, 21, 18, 0, tzinfo=UTC).timestamp())
    clock.set_clock(test_clock)
    try:
        yield test_clock
    finally:
        clock.reset_clock()


class Bound:
    """The service with ``dashboard()`` pinned to one filter combination.

    The real dashboard is keyed by its filters and is handed its compute per
    call, because its use case is built from request-scoped dependencies. Most
    tests here are about *when an answer is reused*, not about filters, so they
    read against a fixed key. The keying itself has its own tests below, which
    reach past this wrapper.
    """

    DEFAULT_KEY = (None, None, None)

    def __init__(self, inner: FleetAggregateService, compute) -> None:  # type: ignore[no-untyped-def]
        self.inner = inner
        self._compute = compute

    def count(self) -> Any:
        return self.inner.get(COUNT)

    def dashboard(self, key: Any = DEFAULT_KEY) -> Any:
        return self.inner.dashboard(key, self._compute)

    def invalidate_all(self) -> None:
        self.inner.invalidate_all()

    def stats(self) -> Any:
        return self.inner.stats()


# ---------------------------------------------------------------------------
# The win
# ---------------------------------------------------------------------------


def test_an_unchanged_fleet_is_counted_once(frozen_clock: clock.TestClock) -> None:
    """No token carries a clock, so time passing between reads -- as it always
    does between two polls of a screen -- costs no recount."""
    site = Site()
    service = site.service()

    for _ in range(20):
        service.count()
        service.dashboard()
        frozen_clock.advance(5.0)

    assert site.calls["count"] == 1
    assert site.calls["dashboard"] == 1


# ---------------------------------------------------------------------------
# A pack's aggregate, by name
# ---------------------------------------------------------------------------


def test_an_aggregate_is_served_under_its_name_in_the_order_given() -> None:
    service = FleetAggregateService(
        cache_enabled=lambda: True,
        aggregates={"b": Site().count_parts(), "a": Site().count_parts()},
        dashboard_version_of=lambda: 1,
    )

    assert service.names() == ("b", "a")
    assert list(service.stats()) == ["b", "a", DASHBOARD]


def test_an_unknown_name_is_a_key_error() -> None:
    """A route asking for an aggregate no composed pack gave is a wiring
    mistake; answering None would hide it behind an empty response."""
    service = Site().service().inner

    with pytest.raises(KeyError):
        service.get("nothing")


def test_no_aggregate_may_take_the_dashboards_name() -> None:
    with pytest.raises(ValueError, match="core's own"):
        FleetAggregateService(
            cache_enabled=lambda: True,
            aggregates={DASHBOARD: Site().count_parts()},
            dashboard_version_of=lambda: 1,
        )


def test_with_no_pack_aggregate_only_the_dashboard_is_served() -> None:
    site = Site()
    service = FleetAggregateService(cache_enabled=lambda: True, aggregates={}, dashboard_version_of=lambda: 1)

    assert service.names() == ()
    assert service.dashboard((None,), site.dashboard_part) == "dashboard:1:0"
    assert list(service.stats()) == [DASHBOARD]


def test_a_view_model_change_reaches_a_pack_aggregate(frozen_clock: clock.TestClock) -> None:
    site = Site()
    service = site.service()
    assert service.count().startswith("count:1@")

    site.view_models.version += 1

    assert service.count().startswith("count:2@")
    assert site.calls["count"] == 2


def test_the_fleet_token_does_not_reach_a_pack_aggregate(frozen_clock: clock.TestClock) -> None:
    site = Site()
    service = site.service()
    service.count()

    site.fleet += 1
    site.context = "changed"
    service.count()

    assert site.calls["count"] == 1


def test_the_finish_is_computed_per_request_on_a_reused_fleet_part(frozen_clock: clock.TestClock) -> None:
    site = Site()
    service = site.service()
    first = service.count()

    frozen_clock.advance(600.0)
    later = service.count()

    assert site.calls["count"] == 1, "the fleet part is reused"
    expected = (datetime(2026, 6, 21, 18, 0, tzinfo=UTC) + timedelta(seconds=600)).isoformat()
    assert later == f"count:1@{expected}", "the finish sees the moment of the read"
    assert later != first


def test_with_the_cache_off_a_pack_aggregate_is_computed_from_scratch_every_read() -> None:
    """Nothing feeds the cache while it is off, so its version holds still
    across real changes; a memo keyed on it would serve one answer forever."""
    site = Site()
    site.cache_on = False
    service = site.service()

    for _ in range(3):
        assert service.count() == "count_scratch:1:initial"

    assert site.calls == {**site.calls, "count": 0, "count_scratch": 3}


def test_switching_the_cache_back_on_recounts(frozen_clock: clock.TestClock) -> None:
    """The cache may have missed changes while it was off, at the same version."""
    site = Site()
    service = site.service()
    service.count()
    site.cache_on = False
    service.count()
    site.cache_on = True

    service.count()

    assert site.calls["count"] == 2


# ---------------------------------------------------------------------------
# Dashboard: the cache's version and the configuration
# ---------------------------------------------------------------------------


def test_a_view_model_change_reaches_the_dashboard() -> None:
    site = Site()
    service = site.service()
    service.dashboard()

    site.view_models.version += 1

    assert service.dashboard() == "dashboard:2:0"


def test_a_configuration_write_reaches_the_dashboard() -> None:
    """Which devices are counted at all comes from the configuration."""
    site = Site()
    service = site.service()
    service.dashboard()

    site.configs += 1

    assert service.dashboard() == "dashboard:1:1"


def test_the_fleet_token_does_not_reach_the_dashboard() -> None:
    site = Site()
    service = site.service()
    service.dashboard()

    site.fleet += 1
    site.context = "changed"
    service.dashboard()

    assert site.calls["dashboard"] == 1


def test_with_the_cache_off_the_dashboard_is_computed_every_read() -> None:
    site = Site()
    site.cache_on = False
    service = site.service()

    for _ in range(3):
        service.dashboard()

    assert site.calls["dashboard"] == 3
    assert service.stats()["dashboard"] == {"keys": 0}


# ---------------------------------------------------------------------------
# Escape hatch and observability
# ---------------------------------------------------------------------------


def test_invalidate_all_forces_one_recompute_each(frozen_clock: clock.TestClock) -> None:
    site = Site()
    service = site.service()
    for get in (service.count, service.dashboard):
        get()

    service.invalidate_all()
    for get in (service.count, service.dashboard):
        get()
        get()

    assert site.calls == {"count": 2, "count_scratch": 0, "dashboard": 2}


def test_stats_report_the_hit_rate_per_aggregate() -> None:
    site = Site()
    service = site.service()
    for _ in range(5):
        service.count()

    stats = service.stats()
    assert stats[COUNT]["reads"] == 5
    assert stats[COUNT]["computes"] == 1
    assert stats[COUNT]["hits"] == 4


def test_the_clock_does_not_churn_the_dashboard(frozen_clock: clock.TestClock) -> None:
    site = Site()
    service = site.service()
    service.dashboard()

    frozen_clock.advance(600.0)
    service.dashboard()

    assert site.calls["dashboard"] == 1


# ---------------------------------------------------------------------------
# The dashboard is keyed by its filters
# ---------------------------------------------------------------------------


def test_two_filter_combinations_do_not_share_an_answer() -> None:
    """The bug this keying exists to prevent: a one-kind count served to a
    request that asked for the whole fleet."""
    site = Site()
    service = site.service()

    all_devices = service.dashboard(key=(None, None, None))
    one_kind = service.dashboard(key=(True, None, None))

    assert site.calls["dashboard"] == 2, "each filter combination computes once"
    # Same fleet and same context — so the memo would have collapsed
    # these into one value had it not been keyed.
    assert all_devices == one_kind, "the stand-in compute ignores the key"


def test_a_repeated_filter_combination_is_reused() -> None:
    site = Site()
    service = site.service()

    for _ in range(10):
        service.dashboard(key=(True, None, None))

    assert site.calls["dashboard"] == 1


def test_a_fleet_change_invalidates_every_filter_combination_at_once() -> None:
    """All variants key on the same version, so none can outlive it."""
    site = Site()
    service = site.service()
    service.dashboard(key=(None, None, None))
    service.dashboard(key=(True, None, None))
    assert site.calls["dashboard"] == 2

    site.view_models.version += 1

    assert service.dashboard(key=(None, None, None)).startswith("dashboard:2")
    assert service.dashboard(key=(True, None, None)).startswith("dashboard:2")
    assert site.calls["dashboard"] == 4


def test_invalidate_all_reaches_every_filter_combination() -> None:
    site = Site()
    service = site.service()
    service.dashboard(key=(None, None, None))
    service.dashboard(key=(True, None, None))

    service.invalidate_all()
    service.dashboard(key=(None, None, None))
    service.dashboard(key=(True, None, None))

    assert site.calls["dashboard"] == 4


def test_an_unbounded_key_space_degrades_to_computing_rather_than_leaking() -> None:
    """Past the ceiling the memo is not working anyway — the keys are not
    repeating — so it answers correctly instead of growing without bound."""
    site = Site()
    service = site.service()

    for i in range(MAX_KEYED_SLOTS + 20):
        service.dashboard(key=("unique", i))

    assert service.stats()["dashboard"] == {"keys": MAX_KEYED_SLOTS}
    assert site.calls["dashboard"] == MAX_KEYED_SLOTS + 20, "every call still answered"


def test_each_aggregate_counts_its_reads_under_its_own_name(frozen_clock: clock.TestClock) -> None:
    """The diagnostics read reports hit rate per aggregate, so each must count apart.

    Two reads of each at one version: the first misses, the second hits.
    """
    from src.core.shared.read_path_meter import METER

    site = Site()
    svc = site.service()
    with METER.scope() as counts:
        for _ in range(2):
            svc.count()
            svc.dashboard()

    assert counts == {f"aggregate_{kind}:{name}": 1 for name in (COUNT, DASHBOARD) for kind in ("hit", "miss")}
