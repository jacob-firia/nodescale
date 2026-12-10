# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the dashboard stats query.

The query exists so every reader of the fleet headline counts goes through one
memo key. What is pinned here is exactly that key and the fallback when the
read models are down; the counting itself belongs to ``MonitoringService`` and
is tested there.
"""

from __future__ import annotations

from typing import Any

from src.core.devices.aggregate.fleet_aggregate_service import (
    AggregateParts,
    FleetAggregateService,
)
from src.core.devices.use_cases.queries.get_dashboard_stats import (
    UNFILTERED_KEY,
    DashboardRead,
    get_dashboard_stats_query,
)


class _CountingService:
    """Stands in for ``MonitoringService``; records every filter set whose fleet
    part it computed, and every finish."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, Any]] = []
        self.finished = 0

    def dashboard_fleet_part(self, kind_filters: Any = None, role: str | None = None) -> Any:
        self.calls.append((kind_filters, role))
        return {"filters": (kind_filters, role), "n": len(self.calls)}

    def dashboard_at(self, fleet: Any) -> Any:
        self.finished += 1
        return {**fleet, "finished": self.finished}


class _RecordingAggregates:
    """Records the key each call asked for, and computes through."""

    def __init__(self) -> None:
        self.keys: list[Any] = []

    def dashboard(self, key: Any, compute: Any) -> Any:
        self.keys.append(key)
        return compute()


def _unused_parts() -> AggregateParts[None]:
    return AggregateParts(
        from_scratch=lambda: None, fleet_part=lambda: None, version_of=lambda: 1, finish=lambda _: None
    )


def _real_aggregates() -> FleetAggregateService:
    """A real service over a fleet that never changes, so nothing invalidates."""
    return FleetAggregateService(
        cache_enabled=lambda: True,
        aggregates={"probe": _unused_parts()},
        dashboard_version_of=lambda: 1,
    )


def test_unfiltered_call_uses_the_unfiltered_key() -> None:
    """The overview tile's key. A second reader of the unfiltered counts must
    land on this exact key or it computes its own answer beside the tile's."""
    aggregates = _RecordingAggregates()
    service = _CountingService()

    get_dashboard_stats_query(monitoring_service=service, aggregates=aggregates)

    assert aggregates.keys == [UNFILTERED_KEY] == [((), None)]
    assert service.calls == [({}, None)]


def test_kind_filters_form_the_key_in_a_fixed_order() -> None:
    """The same filters given in another order are the same answer, so one slot."""
    aggregates = _RecordingAggregates()
    service = _CountingService()

    get_dashboard_stats_query(
        monitoring_service=service, aggregates=aggregates, kind_filters={"river_buoy": True, "rain_gauge": False}
    )
    get_dashboard_stats_query(
        monitoring_service=service, aggregates=aggregates, kind_filters={"rain_gauge": False, "river_buoy": True}
    )

    key = ((("rain_gauge", False), ("river_buoy", True)), None)
    assert aggregates.keys == [key, key]
    assert service.calls == [({"rain_gauge": False, "river_buoy": True}, None)] * 2


def test_role_is_part_of_the_key() -> None:
    """Two role filters over the same kind filters are different answers,
    so they must not share a memo slot."""
    aggregates = _RecordingAggregates()
    service = _CountingService()

    get_dashboard_stats_query(monitoring_service=service, aggregates=aggregates, role="buoy")
    get_dashboard_stats_query(monitoring_service=service, aggregates=aggregates, role="!buoy")

    assert aggregates.keys == [((), "buoy"), ((), "!buoy")]
    assert service.calls == [({}, "buoy"), ({}, "!buoy")]


def test_without_read_models_it_computes_directly() -> None:
    """``None`` aggregates is a supported boot state, not an error."""
    service = _CountingService()

    result = get_dashboard_stats_query(monitoring_service=service, aggregates=None, kind_filters={"river_buoy": True})

    assert result["filters"] == ({"river_buoy": True}, None)
    assert service.calls == [({"river_buoy": True}, None)]
    assert result["finished"] == 1


def test_two_unfiltered_readers_share_one_computation() -> None:
    """The property the query exists for: separate callers, one cached answer."""
    aggregates = _real_aggregates()
    service = _CountingService()

    first = get_dashboard_stats_query(monitoring_service=service, aggregates=aggregates)
    second = get_dashboard_stats_query(monitoring_service=service, aggregates=aggregates)

    assert first["n"] == second["n"] == 1, "one fleet part, shared"
    assert service.calls == [({}, None)]
    assert aggregates.stats()["dashboard"] == {"keys": 1}


def test_the_rest_of_the_dashboard_is_finished_on_every_read() -> None:
    """Host metrics and alarm counts move with no fleet change; a memo of the
    whole answer froze them until the next device change."""
    aggregates = _RecordingAggregates()
    service = _CountingService()

    first = get_dashboard_stats_query(monitoring_service=service, aggregates=aggregates)
    second = get_dashboard_stats_query(monitoring_service=service, aggregates=aggregates)

    assert (first["finished"], second["finished"]) == (1, 2)


def test_with_no_contribution_the_answer_is_the_cores_own() -> None:
    service = _CountingService()

    result = get_dashboard_stats_query(monitoring_service=service, aggregates=None)

    assert set(result) == {"filters", "n", "finished"}


def test_each_contribution_reads_the_fleet_part_and_the_aggregates() -> None:
    """A pack's field is filled from the same fleet part the core counted, and
    from the read models, on every read: no contribution walks the fleet again."""
    aggregates = _RecordingAggregates()
    service = _CountingService()
    seen: list[DashboardRead] = []

    def contribute(read: DashboardRead) -> dict[str, Any]:
        seen.append(read)
        return {"probe": "added"}

    get_dashboard_stats_query(monitoring_service=service, aggregates=aggregates, contributions=[contribute])
    get_dashboard_stats_query(monitoring_service=service, aggregates=aggregates, contributions=[contribute])

    assert [read.fleet["n"] for read in seen] == [1, 2]
    assert all(read.aggregates is aggregates for read in seen)


def test_contributed_fields_land_in_the_given_model_in_pack_order() -> None:
    class Dashboard(dict[str, Any]):
        pass

    service = _CountingService()

    result = get_dashboard_stats_query(
        monitoring_service=service,
        aggregates=None,
        contributions=[lambda _read: {"a": 1, "b": 1}, lambda _read: {"b": 2}],
        response_model=Dashboard,  # type: ignore[arg-type]
    )

    assert type(result) is Dashboard
    assert (result["a"], result["b"], result["finished"]) == (1, 2, 1)
