# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/asset-tags/{mac}/observations query module.

The inverse direction of ``get_node_asset_tags``: for one tag, every
node currently holding a qualifying observation of it. This is the
read path behind the commissioning wizard's "sort by the tag I'm
holding" feature — the caller ranks devices by ``rssi_dbm``.

Registry observations are keyed by ``device_id`` (the mesh MAC), but the
node list the frontend sorts is keyed by ``NodeConfig.node_id``
(e.g. ``node-<device_id>``) — the two id spaces are NOT the same.
Each row therefore carries both: ``node_id`` resolved through the
store (falling back to the device_id when no config exists yet) and the
raw ``device_id``, so clients can join on either.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import (
    TagObservationRow,
    TagObservationsResponse,
)
from src.core.devices.records import NodeConfig
from src.core.shared.mac48 import format_mac48, parse_mac48

if TYPE_CHECKING:
    from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
    from src.core.devices.ports import StorePort


def get_tag_observations_query(
    *,
    registry: AssetTagRegistry,
    store: StorePort,
    mac: str,
    threshold_dbm: float,
) -> TagObservationsResponse:
    """Return every qualifying per-node observation of one tag.

    Rows are sorted strongest-first (RSSI descending, ties broken by
    most-recent ``last_seen_at``) so every client agrees on the ranking.
    A known tag currently heard by nobody returns an empty list — the
    frontend's degraded state relies on that being distinct from 404.

    Raises:
        ValueError: ``mac`` is not a valid 48-bit MAC string (HTTP 422).
        LookupError: the registry has never seen this MAC (HTTP 404).
    """
    mac_int = parse_mac48(mac)
    if mac_int is None:
        raise ValueError(f"'{mac}' is not a valid 48-bit MAC address")

    tag = registry.get(mac_int)
    if tag is None:
        raise LookupError(f"Asset tag '{format_mac48(mac_int)}' has never been observed")

    node_id_by_device = {cfg.device_id: cfg.node_id for cfg in store.get_all(NodeConfig)}

    rows = [
        TagObservationRow(
            node_id=node_id_by_device.get(device_id, device_id),
            device_id=device_id,
            rssi_dbm=obs.last_rssi_dbm,
            last_seen_at=obs.last_seen_at,
            sighting_count=obs.sighting_count,
        )
        for device_id, obs in tag.observations.items()
        if obs.last_rssi_dbm >= threshold_dbm
    ]
    rows.sort(key=lambda r: (r.rssi_dbm, r.last_seen_at), reverse=True)

    return TagObservationsResponse(
        tag_mac=format_mac48(mac_int),
        threshold_dbm=threshold_dbm,
        observations=rows,
    )
