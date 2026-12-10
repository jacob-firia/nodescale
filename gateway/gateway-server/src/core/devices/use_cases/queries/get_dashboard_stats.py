# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Dashboard stats query — the fleet headline counts, memoized per filter set.

More than one route reports these numbers, and they must agree with each
other by construction: the overview page's "Devices Online" tile reads the
unfiltered dashboard, and anything that forwards the same count elsewhere has
to be the same count, not a recount that happens to match today. Routing every
reader through this one function is what guarantees that — the filters,
as ``dashboard_key`` gives them, are the memo key, so two callers asking for the same filters share one
cached fleet part rather than each computing their own.

Only the fleet part (the counts, and which devices the filters select) is
memoized. Alarm counts, host metrics and what the packs add
(``PackServices.dashboard_contributions``) are read on every request, so the
CPU figure is not frozen between two changes of the fleet and a pack's figure
that moves with the clock is read as it stands.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from src.core.devices.schemas.monitoring_responses import DashboardStatsResponse


@dataclass(frozen=True)
class DashboardFleet:
    """The dashboard's headline counts and the devices its filters select.

    The part of the dashboard that changes only when a device or a
    configuration does, and so the part this query memoizes.

    Attributes:
        out_of_service_nodes: Selected devices the operator has taken out
            of service. They are left out of the three counts above, and the
            screens say how many were left out.
        alarm_node_ids: The nodes whose alarms the dashboard counts:
            the selected devices that are in alarm scope (``alarm_scope``), the
            rule the alarm list, the alarm count and the heartbeat share.
        device_filtered: Whether a role or kind filter is applied. The site's
            own alarms belong to no device, so they count only unfiltered.
    """

    total_nodes: int
    online_nodes: int
    offline_nodes: int
    expected_down_nodes: int
    device_ids: tuple[str, ...]
    out_of_service_nodes: int = 0
    alarm_node_ids: tuple[str, ...] = ()
    device_filtered: bool = False


@dataclass(frozen=True)
class DashboardRead:
    """What each of the packs' dashboard contributions is given on a read.

    Attributes:
        fleet: The counts and the devices this read's filters select.
        aggregates: The ``FleetAggregateService``, from which a contribution
            reads a fleet aggregate of its pack's by name, or ``None`` when the
            read models are not running. A contribution then computes its
            answer directly: slower, and still correct.
    """

    fleet: DashboardFleet
    aggregates: Any


class DashboardStatsSource(Protocol):
    """The methods of ``MonitoringService`` this query calls.

    A protocol rather than the concrete class so importing this module does not
    drag in the monitoring service's own dependency chain.
    """

    def dashboard_fleet_part(
        self,
        kind_filters: Mapping[str, bool] | None = None,
        role: Optional[str] = None,
    ) -> DashboardFleet: ...

    def dashboard_at(self, fleet: DashboardFleet) -> DashboardStatsResponse: ...


#: The memo key of the unfiltered dashboard, the one the overview tile reads.
UNFILTERED_KEY: tuple[tuple[tuple[str, bool], ...], str | None] = ((), None)


def dashboard_key(
    kind_filters: Mapping[str, bool] | None, role: Optional[str]
) -> tuple[tuple[tuple[str, bool], ...], str | None]:
    """The memo key of one filter combination: the kind filters in a fixed order, and the role."""
    return (tuple(sorted((kind_filters or {}).items())), role)


def get_dashboard_stats_query(
    *,
    monitoring_service: DashboardStatsSource,
    aggregates: Any,
    contributions: Sequence[Callable[[DashboardRead], Mapping[str, Any]]] = (),
    response_model: type[DashboardStatsResponse] | None = None,
    kind_filters: Mapping[str, bool] | None = None,
    role: Optional[str] = None,
) -> DashboardStatsResponse:
    """The dashboard stats for one capability filter combination.

    Args:
        monitoring_service: Computes the fleet part on a miss, and the rest of
            the stats on every read.
        aggregates: The ``FleetAggregateService``, or ``None`` when the read
            models are not running — a supported state in which every call
            computes directly and is still correct, only slower.
        contributions: The packs' additions (``PackServices.dashboard_contributions``),
            each called on every read with the fleet part and the aggregates.
            The fields they return are set on the answer, in order, so a later
            one wins a field two give.
        response_model: The product's dashboard model, which declares the
            fields the contributions fill; ``None`` serves the core's.
        kind_filters: Each device kind's filter: the kind, and whether the
            device must carry its role. Empty or ``None`` for no filter.
        role: Canonical capability-role filter (``!`` prefix negates), or
            ``None`` for no filter. Part of the memo key: two role filters over
            the same kind filters are different answers.
    """
    key = dashboard_key(kind_filters, role)
    if aggregates is None:
        fleet = monitoring_service.dashboard_fleet_part(dict(key[0]), role)
    else:
        # The compute is passed in because the monitoring service is built from
        # request-scoped dependencies and does not exist when the composition
        # root wires the aggregates.
        fleet = aggregates.dashboard(key, lambda: monitoring_service.dashboard_fleet_part(dict(key[0]), role))
    stats = monitoring_service.dashboard_at(fleet)
    if not contributions and response_model is None:
        return stats
    # dict() of a model is its fields by name, nested models left as they are.
    fields: dict[str, Any] = dict(stats)
    read = DashboardRead(fleet=fleet, aggregates=aggregates)
    for contribute in contributions:
        fields.update(contribute(read))
    return (response_model or type(stats))(**fields)


def get_device_counts_query(*, monitoring_service: DashboardStatsSource, aggregates: Any) -> dict[str, int]:
    """The overview page's "Devices Online" numbers, for a machine reader.

    Always the unfiltered dashboard's counts, through the same memo slot the
    tile reads, so the two cannot disagree. Only the counts are read: the rest
    of the dashboard (host metrics, alarms, what the packs add) is no part of the
    answer. Keys are snake_case literals rather than a dump of
    ``DashboardStatsResponse``: that is a ``CamelModel``, and its default dump
    would rename them underneath a consumer that reads them by name.
    """
    if aggregates is None:
        fleet = monitoring_service.dashboard_fleet_part({}, None)
    else:
        fleet = aggregates.dashboard(UNFILTERED_KEY, lambda: monitoring_service.dashboard_fleet_part({}, None))
    return {"total": fleet.total_nodes, "online": fleet.online_nodes}
