# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Assembles a CoreSiteViewModel from already-computed inputs.

The use case (get_site_view_model.py) fetches the inputs and calls this pure
function. This is the **core (product-neutral)** builder — a generic asset rollup
(counts, connectivity, firmware, system health). A pack adds its own rollup
sections through ``PackRegistration.site_rollup``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.core.devices.rules.node_view_model_base import NodeViewModelBase
    from src.core.site.schemas.site_view_model import CoreSystemHealth

from src.core.devices.rules.operational_rules import administratively_enabled_devices
from src.core.site.rules.build_fleet_rollup import count_expected_down
from src.core.site.schemas.site_view_model import (
    AlarmsBySeverity,
    CoreFleetRollup,
    CoreSiteViewModel,
)


def build_site_view_model(
    *,
    site_name: str,
    gateway_id: str,
    lat: float | None,
    lng: float | None,
    time_zone: str,
    gateway_version: str | None,
    uptime: int,
    node_vms: Iterable[NodeViewModelBase],
    system_health: CoreSystemHealth,
) -> CoreSiteViewModel:
    """Aggregate inputs into a CoreSiteViewModel. Pure function — no I/O."""
    node_list = list(node_vms)

    # These numbers answer "how is the site doing?", so they describe the
    # equipment the site is relying on: devices the operator has taken out of
    # service are left out, exactly as a pack's rollup does. At a site with
    # half its devices parked for repair, totals that include the parked ones
    # describe a crisis that is really a maintenance backlog.
    in_service_nodes = administratively_enabled_devices(node_list)

    fleet = CoreFleetRollup(
        total_devices=len(in_service_nodes),
        online_devices=sum(1 for w in in_service_nodes if w.is_online),
        offline_devices=sum(1 for w in in_service_nodes if not w.is_online),
        alarms_by_severity=AlarmsBySeverity(critical=0, warning=0, info=0),
    )
    expected_down_count = count_expected_down(node_list)

    return CoreSiteViewModel(
        site_name=site_name,
        gateway_id=gateway_id,
        lat=lat,
        lng=lng,
        time_zone=time_zone,
        gateway_version=gateway_version,
        uptime=uptime,
        fleet=fleet,
        system=system_health,
        expected_down_count=expected_down_count,
    )
