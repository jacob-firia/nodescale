# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/nodes/{id}/asset-tags query module."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import (
    NodeAssetTagRow,
    NodeAssetTagsResponse,
)
from src.core.shared.mac48 import format_mac48 as _format_mac48

if TYPE_CHECKING:
    from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry


def get_node_asset_tags_query(
    *,
    node_id: str,
    registry: AssetTagRegistry,
    threshold_dbm: float,
) -> NodeAssetTagsResponse:
    """Return tags for which ``node_id`` has a qualifying observation."""
    rows: list[NodeAssetTagRow] = []
    for tag in registry.all_tags():
        obs = tag.observations.get(node_id)
        if obs is None:
            continue
        if obs.last_rssi_dbm < threshold_dbm:
            continue
        rows.append(
            NodeAssetTagRow(
                mac=_format_mac48(tag.mac),
                last_rssi_dbm=obs.last_rssi_dbm,
                last_seen_at=obs.last_seen_at,
                sighting_count=obs.sighting_count,
            )
        )

    rows.sort(key=lambda r: r.last_seen_at, reverse=True)
    return NodeAssetTagsResponse(
        node_id=node_id,
        threshold_dbm=threshold_dbm,
        tags=rows,
    )
