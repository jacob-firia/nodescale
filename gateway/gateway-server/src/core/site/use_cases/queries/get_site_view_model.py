# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Use case: assemble the CoreSiteViewModel from live services.

This is the **core (product-neutral)** builder: device counts, connectivity,
firmware, and system health. The shared ``/api/v1/site`` route calls every
product's builder with one set of inputs (the alarm registry, the live store
and node registry, the services the packs handed over); this one reads none of
them, and a pack's builder (``SiteRollupContribution.build_view_model``) reads
what its own sections need.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any, TypeVar

import psutil

from src.core.site.rules.build_site_view_model import build_site_view_model
from src.core.site.schemas.site_view_model import (
    CoreSiteViewModel,
    CoreSystemHealth,
)

if TYPE_CHECKING:
    from src.core.devices.rules.node_view_model_base import NodeViewModelBase
    from src.core.gateway.use_cases.schemas.gateway_schemas import CoreGatewayStatus

H = TypeVar("H", bound=CoreSystemHealth)


def get_site_view_model(
    *,
    gateway_status: CoreGatewayStatus,
    node_view_models: list[NodeViewModelBase],
    **_pack_inputs: Any,
) -> CoreSiteViewModel:
    """Compose a CoreSiteViewModel from injected services.

    ``**_pack_inputs`` takes the rest of what the shared route passes; the
    generic shape has no section that reads them.
    """
    system_health: CoreSystemHealth = _build_system_health(gateway_status)

    return build_site_view_model(
        site_name=gateway_status.site_name,
        gateway_id=gateway_status.gateway_id,
        lat=gateway_status.lat,
        lng=gateway_status.lng,
        time_zone=gateway_status.time_zone,
        gateway_version=None,
        uptime=int(gateway_status.uptime),
        node_vms=node_view_models,
        system_health=system_health,
    )


_SERVICE_STATUS_MAP: dict[str, str] = {
    "online": "online",
    "active": "online",
    "offline": "offline",
    "inactive": "offline",
    "starting": "degraded",
    "unavailable": "unknown",
}


def _build_system_health(gateway_status: CoreGatewayStatus, model: type[H] = CoreSystemHealth) -> H:  # type: ignore[assignment]
    """The site view's health section, ``model``, from the host and the gateway's network status.

    Each link ``model``'s ``network`` section names is read from the network
    status (the mesh, and each status row the packs add) and mapped to the
    site view's status words; one the status lacks reads ``unknown``. A
    product whose site view names its packs' rows passes its own model.
    """
    network_model = model.model_fields["network"].annotation
    assert isinstance(network_model, type)
    links = gateway_status.network_status.model_dump(by_alias=False)

    def _coerce(val: str | None) -> str:
        if val is None:
            return "unknown"
        return _SERVICE_STATUS_MAP.get(val, "unknown")

    cpu_pct: int | None = None
    memory_pct: int | None = None
    disk_pct: int | None = None
    with contextlib.suppress(Exception):
        # interval=None is non-blocking (interval=0.1 slept the event loop
        # 100 ms per view-model build). Reports utilization since the
        # previous call; first-ever call reads 0.
        cpu_pct = round(psutil.cpu_percent(interval=None))
        memory_pct = round(psutil.virtual_memory().percent)
        disk_pct = round(psutil.disk_usage("/").percent)

    return model(
        cpu_pct=cpu_pct,
        memory_pct=memory_pct,
        disk_pct=disk_pct,
        network=network_model(
            **{key: _coerce(getattr(links.get(key), "value", links.get(key))) for key in network_model.model_fields}
        ),
    )
