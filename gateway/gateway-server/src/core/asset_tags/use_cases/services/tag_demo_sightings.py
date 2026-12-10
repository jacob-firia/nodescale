# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory store of simulated tag sightings for TAG_DEMO_MODE.

When TAG_DEMO_MODE is on, the asset-tag handler calls ``merge_into`` before
every ``AssetTagRegistry.ingest`` so injected sightings flow through the
real ingest path unchanged. Sightings persist until explicitly removed.

Thread-safety: reads and writes happen only from the single async event loop
(FastAPI runs in a single thread by default); no locking is needed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)


@dataclass(slots=True, frozen=True)
class DemoSighting:
    """One simulated sighting entry."""

    tag_mac: str  # Formatted 48-bit MAC, e.g. "aa:bb:cc:dd:ee:ff"
    node_id: str  # Device/node ID this sighting is attached to
    rssi_dbm: float  # Simulated RSSI in dBm


class TagDemoSightings:
    """Holds active simulated tag sightings, keyed by (tag_mac, node_id).

    ``add`` is idempotent — injecting a (mac, node) pair that already
    exists simply overwrites its RSSI. ``merge_into`` appends this device's
    simulated tags into a ``tagctl`` dict so ``AssetTagRegistry.ingest``
    treats them identically to real hardware sightings.
    """

    __slots__ = ("_store",)

    def __init__(self) -> None:
        # key: (tag_mac, node_id) → rssi_dbm
        self._store: dict[tuple[str, str], float] = {}

    # ── Mutations ──────────────────────────────────────────────────────────

    def add(self, tag_mac: str, node_id: str, rssi_dbm: float) -> None:
        """Insert or overwrite a simulated sighting."""
        key = (tag_mac.lower(), node_id)
        self._store[key] = rssi_dbm
        log.debug("TagDemoSightings: added %s @ %s (%.1f dBm)", tag_mac, node_id, rssi_dbm)

    def remove(self, tag_mac: str, node_id: str) -> bool:
        """Remove one simulated sighting. Returns True if it existed."""
        key = (tag_mac.lower(), node_id)
        existed = key in self._store
        self._store.pop(key, None)
        return existed

    def clear(self) -> int:
        """Remove all simulated sightings. Returns the count removed."""
        count = len(self._store)
        self._store.clear()
        log.debug("TagDemoSightings: cleared %d sightings", count)
        return count

    # ── Queries ────────────────────────────────────────────────────────────

    def list(self) -> list[DemoSighting]:
        """Return a snapshot of all active sightings."""
        return [DemoSighting(tag_mac=mac, node_id=wp, rssi_dbm=rssi) for (mac, wp), rssi in self._store.items()]

    # ── Per-poll merge ─────────────────────────────────────────────────────

    def merge_into(self, device_id: str, tagctl: dict[str, Any]) -> dict[str, Any]:
        """Return a copy of *tagctl* with this device's simulated sightings appended.

        If there are no simulated sightings for *device_id*, the original
        dict is returned unchanged (no copy).

        The merge is wrapped in a broad try/except so a malformed simulated
        entry can never break real ingestion: any error is logged and the
        original tagctl is returned unchanged.
        """
        device_sightings = [(mac, rssi) for (mac, wp), rssi in self._store.items() if wp == device_id]
        if not device_sightings:
            return tagctl

        try:
            existing_macs: list[Any] = list(tagctl.get("tag_mac") or [])
            existing_rssis: list[Any] = list(tagctl.get("tag_rssi") or [])
            existing_count: int = int(tagctl.get("tag_count") or 0)

            for mac_str, rssi in device_sightings:
                existing_macs.append(mac_str)
                existing_rssis.append(rssi)

            merged = dict(tagctl)
            merged["tag_mac"] = existing_macs
            merged["tag_rssi"] = existing_rssis
            merged["tag_count"] = existing_count + len(device_sightings)
        except Exception:
            log.exception(
                "TagDemoSightings.merge_into: error merging into device %s tagctl — returning original",
                device_id,
            )
            return tagctl
        else:
            return merged
