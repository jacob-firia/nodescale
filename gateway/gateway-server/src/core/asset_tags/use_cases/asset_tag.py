# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-MAC AssetTag entity and the registry that ingests node TAGCTL reports.

AssetTag is a virtualized entity — one per BLE MAC observed across the fleet. The
registry receives sighting payloads from any node with the ``tagctl`` feature
set and folds them into the per-MAC record (first seen, last seen, last RSSI, last
reporter). The TAGCTL block on the wire is a single node's view; the registry
is the gateway's union view across nodes. Each tag also carries a
``observations: dict[device_id -> NodeObservation]`` map so per-node
queries can read the most recent RSSI any single node reported for the tag.

Wire shape consumed by ``ingest`` (see ``shared/features_desc.py:1018-1078``):

- ``tag_count``  (UINT8)         — bounds the parallel arrays
- ``tag_mac``    (UINT64_ARRAY)  — 48-bit BLE MAC in lower bytes of each u64
- ``tag_rssi``   (FLOAT_ARRAY)   — dBm, may be NaN (init sentinel)

A gateway-side RSSI filter (stricter than the firmware's ``rssi_thresh``) is not
applied here; ingestion records every sighting verbatim and read-time queries
filter against the gateway threshold. This mirrors the design discussion: tags
use a read-time filter, not a write-time filter.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime

log = logging.getLogger(__name__)


def _coerce_mac_to_int(value: Any) -> int | None:
    """Accept ``tag_mac`` array entries from either the wire codec or in-process tests.

    The mesh codec applies ``format_mac48`` to ``tagctl.tag_mac`` on inbound
    decode, so values arriving via the poll handler land here as
    ``"aa:bb:cc:dd:ee:ff"`` strings. Direct callers (unit tests, dev-only
    fixtures) still pass raw uint64 integers. Either form is accepted; anything
    else returns ``None`` and is skipped by the caller.
    """
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        cleaned = value.replace(":", "").replace("-", "")
        if len(cleaned) == 12 and all(c in "0123456789abcdefABCDEF" for c in cleaned):
            return int(cleaned, 16)
    return None


@dataclass(slots=True)
class NodeObservation:
    """A single node's most-recent view of one tag."""

    last_rssi_dbm: float
    last_seen_at: datetime
    sighting_count: int


@dataclass(slots=True)
class AssetTag:
    """One virtualized BLE asset tag, identified by raw 48-bit MAC."""

    mac: int
    first_seen_at: datetime
    last_seen_at: datetime
    last_rssi_dbm: float
    last_seen_by: str
    observations: dict[str, NodeObservation]


def _iter_admitted_sightings(tagctl: dict[str, Any]) -> list[tuple[int, float]]:
    """Validate and decode the parallel arrays into ``(mac, rssi)`` tuples.

    Empty (``tag_count <= 0``) and malformed payloads return ``[]`` so the
    caller can still run its prune-stale pass: a node reporting "I see
    nothing" must drop every prior observation it had on file.
    """
    tag_count = tagctl.get("tag_count")
    tag_macs = tagctl.get("tag_mac")
    tag_rssis = tagctl.get("tag_rssi")
    if not isinstance(tag_count, int):
        return []
    if not isinstance(tag_macs, list) or not isinstance(tag_rssis, list):
        return []

    out: list[tuple[int, float]] = []
    usable = min(max(tag_count, 0), len(tag_macs), len(tag_rssis))
    for i in range(usable):
        mac = _coerce_mac_to_int(tag_macs[i])
        rssi = tag_rssis[i]
        if mac is None or mac == 0:
            continue
        if not isinstance(rssi, int | float) or math.isnan(float(rssi)):
            continue
        out.append((mac, float(rssi)))
    return out


class AssetTagRegistry:
    """Holds every asset tag the gateway has observed, keyed by raw MAC.

    The registry is in-memory and unbounded — there is one record per distinct
    MAC, and that record is updated in place on each subsequent sighting. There
    is no eviction here; firmware already evicts stale tags from its own
    ``tag_count``-bounded table via ``tag_timeout`` before reporting.
    """

    __slots__ = ("_tags",)

    def __init__(self) -> None:
        self._tags: dict[int, AssetTag] = {}

    def clear(self) -> None:
        """Empty the in-memory registry. Used by dev/test endpoints only."""
        self._tags.clear()

    def ingest(
        self,
        device_id: str,
        tagctl: dict[str, Any],
        current_time: datetime,
    ) -> None:
        """Fold one node's ``tagctl`` payload into the registry.

        Walks the parallel ``tag_mac`` / ``tag_rssi`` arrays up to ``tag_count``
        and either updates the existing record for each MAC or creates a new one.
        Missing arrays, length mismatches, the zero-MAC sentinel, and NaN RSSI
        readings are skipped silently — partial payloads are normal during a
        scan window where firmware has not yet populated every slot.

        Per-node observations are also pruned: any tag the registry
        holds an observation of from ``device_id`` but is *not* in this report is
        dropped from that tag's ``observations`` map. Firmware only reports
        what it currently sees (its own bounded table evicts on
        ``tag_timeout``), so stale observations on the gateway side would
        otherwise outlive the tag's actual presence and pollute the
        per-node view. The tag entity itself is untouched — the registry
        intentionally keeps its view sticky so the global
        ``GET /asset-tags`` endpoint can show every MAC the fleet has ever
        seen, in line with the "no eviction" rule for cross-node state.
        """
        admitted = _iter_admitted_sightings(tagctl)
        admitted_macs = {mac for mac, _ in admitted}

        for tag in self._tags.values():
            if device_id in tag.observations and tag.mac not in admitted_macs:
                tag.observations.pop(device_id, None)

        for mac, rssi in admitted:
            self._update_or_create(device_id, mac, rssi, current_time)

    def _update_or_create(
        self,
        device_id: str,
        mac: int,
        rssi: float,
        current_time: datetime,
    ) -> None:
        existing = self._tags.get(mac)
        if existing is None:
            self._tags[mac] = AssetTag(
                mac=mac,
                first_seen_at=current_time,
                last_seen_at=current_time,
                last_rssi_dbm=rssi,
                last_seen_by=device_id,
                observations={
                    device_id: NodeObservation(
                        last_rssi_dbm=rssi,
                        last_seen_at=current_time,
                        sighting_count=1,
                    ),
                },
            )
            return

        existing.last_seen_at = current_time
        existing.last_rssi_dbm = rssi
        existing.last_seen_by = device_id
        obs = existing.observations.get(device_id)
        if obs is None:
            existing.observations[device_id] = NodeObservation(
                last_rssi_dbm=rssi,
                last_seen_at=current_time,
                sighting_count=1,
            )
        else:
            obs.last_rssi_dbm = rssi
            obs.last_seen_at = current_time
            obs.sighting_count += 1

    def get(self, mac: int) -> AssetTag | None:
        """Return the record for ``mac`` if the registry has ever seen it."""
        return self._tags.get(mac)

    def all_tags(self) -> list[AssetTag]:
        """Snapshot of every tag the registry has ever seen."""
        return list(self._tags.values())

    def __len__(self) -> int:
        return len(self._tags)

    def __contains__(self, mac: object) -> bool:
        return mac in self._tags
