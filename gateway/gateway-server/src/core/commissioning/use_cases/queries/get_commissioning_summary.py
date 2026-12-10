# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commissioning summary query — builds the full commissioning status response."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from src.core.commissioning.rules.commissioning_rules import build_discovered_node_dict
from src.core.commissioning.use_cases.queries.commissioning_summary_read import CommissioningSummaryRead
from src.core.commissioning.use_cases.schemas import (
    CommissioningSummaryResponse,
    RecentlyCommissioned,
)
from src.core.devices.node_queries import (
    get_all_configs,
    get_commissioned,
)
from src.core.shared.clock import now

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from src.core.commissioning.use_cases.services.commissioning_service import CommissioningService
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import StorePort


def _count_configs(
    store: StorePort,
    node_registry: NodeRegistry | None,
    device_type: str | None,
    *,
    commissioned: bool,
) -> int:
    """Count nodes by commissioning state, optionally scoped to a role.

    Commissioned state is the device's own reported flag, not the gateway
    record — the same answer ``GET /nodes`` gives, which is what keeps
    these KPI tiles in agreement with the lists they summarize. A device whose
    firmware carries no flag answers None and is counted as neither
    commissioned nor pending; it is not in service and it is not waiting on an
    operator either.

    Role is classified via the domain ``Node.device_type`` (single source of
    truth). A config whose device is absent from the registry (never polled)
    is role-unknown and excluded from a typed scope.
    """
    count = 0
    for cfg in get_all_configs(store):
        if get_commissioned(store, cfg.node_id) is not commissioned:
            continue
        if device_type is None:
            count += 1
            continue
        node = node_registry.get(cfg.device_id) if node_registry is not None else None
        if node is not None and node.device_type == device_type:
            count += 1
    return count


def get_commissioning_summary_query(
    *,
    device_type: Optional[str],
    gateway_service: Any,
    store: StorePort,
    commissioning_service: CommissioningService,
    node_registry: NodeRegistry | None = None,
    response_model: type[CommissioningSummaryResponse] = CommissioningSummaryResponse,
    contributions: Iterable[Callable[[CommissioningSummaryRead], Mapping[str, Any]]] = (),
) -> CommissioningSummaryResponse:
    """Aggregate commissioning KPIs and recent activity, plus what the packs add.

    ``response_model`` is the model the packs give the ``commissioning_summary``
    slot, or the core's; each of ``contributions`` (the packs'
    ``commissioning_summary_contributions``) returns the fields it adds to it.

    When device_type is provided, all three counts (pending, commissioned,
    discovered) are scoped to that type.  Role classification flows through
    the in-memory ``Node.device_type``, the single source of truth; commissioned devices
    that have not yet polled appear as role-unknown and are excluded from a
    typed scope.
    """
    all_nodes = gateway_service.get_discovered_nodes() if gateway_service else []
    node_dicts = [build_discovered_node_dict(n, node_registry) for n in all_nodes]
    if device_type is not None:
        node_dicts = [n for n in node_dicts if n.get("device_type") == device_type]

    # "Discovered" = currently on the mesh, scoped to the requested role.
    discovered_count = len(node_dicts)

    # "Commissioned" / "Pending" both come from the node store — the same
    # population the commissioning wizard's device picker lists — so the tiles
    # and the lists agree. A separate SQL count for one of them would let the
    # two tiles disagree with each other and with the roster.
    commissioned_count = _count_configs(store, node_registry, device_type, commissioned=True)

    pending_count = _count_configs(store, node_registry, device_type, commissioned=False)

    # The stamp and the actor are history and come off the record; it is
    # the "and still in service" half of this list that has to ask the device,
    # or a row withdrawn since would keep appearing as a recent success.
    recent_nodes = commissioning_service.get_recently_commissioned()
    recently_commissioned = [
        RecentlyCommissioned(
            id=wp.node_id,
            name=wp.name or wp.node_id,
            commissioned_at=wp.commissioned_at or now(),
            commissioned_by=wp.commissioned_by or "system",
        )
        for wp in recent_nodes
        if get_commissioned(store, wp.node_id)
    ]

    read = CommissioningSummaryRead(device_type=device_type, store=store)
    contributed: dict[str, Any] = {}
    for contribute in contributions:
        contributed.update(contribute(read))

    return response_model(
        pending_count=pending_count,
        commissioned_count=commissioned_count,
        discovered_count=discovered_count,
        recently_commissioned=recently_commissioned,
        **contributed,
    )
