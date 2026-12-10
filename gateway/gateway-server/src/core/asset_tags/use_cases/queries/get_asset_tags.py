# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/asset-tags query module.

Walks the in-memory ``AssetTagRegistry``, applies the gateway RSSI
threshold, computes a position estimate per tag, orders the result (by
recency unless the caller asks otherwise), and returns a
``PaginatedList[AssetTagSummary]``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.asset_tags.constants import AssetTagType, compute_freshness
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import (
    AssetTagPosition,
    AssetTagSummary,
)
from src.core.asset_tags.use_cases.services.position_estimator import estimate_position
from src.core.devices.geo_position import GeoPosition
from src.core.devices.node_queries import get_position_nv_view
from src.core.devices.records import NodeConfig
from src.core.devices.rules.geo import resolve_node_latlng
from src.core.shared.mac48 import format_mac48 as _format_mac48
from src.core.shared.schemas.pagination import PaginatedList

if TYPE_CHECKING:
    from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
    from src.core.devices.ports import StorePort


def _declared_type(value: str) -> AssetTagType | None:
    """The commissioned type, or None when no composed pack declares it.

    A tag keeps the type it was commissioned with when the product's packs no
    longer declare it; it then reads as uncommissioned until it is commissioned
    again, rather than failing the whole list.
    """
    try:
        return AssetTagType(value)
    except ValueError:
        return None


def _node_positions(store: StorePort) -> dict[str, GeoPosition]:
    """Map device_id -> GeoPosition for every node with a known position.

    Position is resolved from nv_config["node"] (decimicrodegrees) via
    resolve_node_latlng; a node that resolves to (None, None) is
    excluded as an anchor.

    Mirrors the site-map's render rule: any node with a resolvable
    position is a valid anchor for tag-position estimation. Commissioned state
    is intentionally not gated here — auto-commissioned nodes have a
    position written into nv_config["node"] by
    ``core/commissioning/use_cases/commands/auto_commission.py`` and are
    visible on the site map, so the operator's mental model is "rendered
    node = available anchor." That is the surface we honor.
    """
    out: dict[str, GeoPosition] = {}
    for cfg in store.get_all(NodeConfig):
        lat, lng = resolve_node_latlng(get_position_nv_view(store, cfg.node_id))
        if lat is not None and lng is not None:
            out[cfg.device_id] = GeoPosition(lat=lat, lng=lng)
    return out


def _sort_summaries(
    summaries: list[AssetTagSummary], sort: str | None, order: str
) -> None:
    """Order the summary list in place, before pagination cuts a page.

    The accepted keys are the response field names, because that is what a
    table column header sends when the operator clicks it. Every sortable
    column in the tag table is covered; a key that is not is a header that
    appears to sort and does not.

    A MAC is fixed-width lowercase hex, so a plain string compare already
    reads in the order an operator scans one -- there is no natural-sort
    problem to solve as there is for device names. An unknown sort key
    falls through to the recency order rather than raising: the list is a
    monitoring surface, and returning it in a defensible order beats
    failing the request over a typo in a query string.
    """
    reverse = order == "desc"
    keys: dict[str, Any] = {
        "mac": lambda s: s.mac,
        "lastSeenAt": lambda s: s.last_seen_at,
        "strongestRssiDbm": lambda s: s.strongest_rssi_dbm,
        "observingNodeCount": lambda s: s.observing_node_count,
    }
    key_fn = keys.get(sort or "")
    if key_fn is None:
        summaries.sort(key=lambda s: s.last_seen_at, reverse=True)
    else:
        summaries.sort(key=key_fn, reverse=reverse)


def get_asset_tags_query(
    *,
    registry: AssetTagRegistry,
    store: StorePort,
    threshold_dbm: float,
    offset: int,
    limit: int,
    repo: Any,  # AssetTagRepoPort
    now: datetime | None = None,
    sort: str | None = None,
    order: str = "asc",
) -> PaginatedList[AssetTagSummary]:
    """Build the all-tags response, post-filter, post-estimation, post-join.

    Tags whose every per-node observation is below the threshold are
    excluded entirely (filter-everywhere semantics). Tags with at least
    one qualifying observation are included; ``position`` is populated
    only when at least two qualifying nodes have known geographic
    positions. Each summary is enriched with commissioning data from the
    repository when available.

    Args:
        repo: AssetTagRepoPort — used to join commissioned-tag rows.
        now: Reference time for freshness classification. Pass explicitly
            in tests for determinism; defaults to UTC wall clock.
        sort: Response field to order by -- "mac", "lastSeenAt",
            "strongestRssiDbm" or "observingNodeCount".
            None keeps the most-recently-seen-first order this query has
            always returned, so a caller that asks for nothing sees no
            change. Sorting happens before the page is cut, so page 2 of a
            mac-sorted list continues where page 1 stopped.
        order: "asc" or "desc". Ignored when sort is None.
    """
    _now = now if now is not None else datetime.now(UTC)
    node_positions = _node_positions(store)

    # Build commissioned-tag lookup keyed by MAC string
    commissioned: dict[str, Any] = {row.mac: row for row in repo.list_all()}

    summaries: list[AssetTagSummary] = []

    for tag in registry.all_tags():
        qualifying = {wp_id: obs for wp_id, obs in tag.observations.items() if obs.last_rssi_dbm >= threshold_dbm}
        if not qualifying:
            continue

        estimated = estimate_position(
            observations=qualifying,
            node_positions=node_positions,
            threshold_dbm=threshold_dbm,
        )
        position = (
            None
            if estimated is None
            else AssetTagPosition(
                lat=estimated.lat,
                lng=estimated.lng,
                uncertainty_m=estimated.uncertainty_m,
                n_anchors=estimated.n_anchors,
                method=estimated.method,
            )
        )

        # Pick the strongest qualifying observer by RSSI. ``max`` on
        # ``dict.items()`` returns the (device_id, observation) tuple
        # whose ``last_rssi_dbm`` is greatest — that observer is the
        # one closest to the tag right now and is what the UI's
        # "Strongest WP" column expects. Distinct from ``last_seen_by``
        # which only tracks the most recent reporter.
        strongest_device_id, strongest_obs = max(qualifying.items(), key=lambda kv: kv[1].last_rssi_dbm)
        age_seconds = (_now - tag.last_seen_at).total_seconds()
        mac_str = _format_mac48(tag.mac)
        commissioned_row = commissioned.get(mac_str)

        summaries.append(
            AssetTagSummary(
                mac=mac_str,
                first_seen_at=tag.first_seen_at,
                last_seen_at=tag.last_seen_at,
                last_seen_by=tag.last_seen_by,
                strongest_device_id=strongest_device_id,
                observing_node_count=len(qualifying),
                strongest_rssi_dbm=strongest_obs.last_rssi_dbm,
                position=position,
                freshness=compute_freshness(age_seconds),
                commissioned_type=_declared_type(commissioned_row.type) if commissioned_row else None,
                label=commissioned_row.label if commissioned_row else None,
            )
        )

    _sort_summaries(summaries, sort, order)
    total = len(summaries)
    page_items = summaries[offset : offset + limit]

    return PaginatedList.from_offset(
        items=page_items,
        total_count=total,
        offset=offset,
        limit=limit,
    )
