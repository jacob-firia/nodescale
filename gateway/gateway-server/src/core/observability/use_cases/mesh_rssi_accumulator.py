# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory RSSI sampling between mesh-rollup flushes.

The rollup window is ten minutes, but a node's RSSI is read once per sample, so
sampling only at flush time would make ``rssi_avg_pct`` and ``rssi_worst_pct``
identical and ``rssi_samples`` always 1 — three columns that look like a
distribution and describe a single reading. That is the same dishonesty as a
metric that reads healthy through an outage, just quieter.

So RSSI is sampled on the fast tick (60 s) and aggregated at the slow one. The
samples never touch disk: the flash-wear discipline is one batched write per
flush interval, and holding ten small integers per node for ten minutes costs
nothing next to that.
"""

from __future__ import annotations

from typing import Any

from src.mesh.features_desc import NODE_SET


class MeshRssiAccumulator:
    """Collects per-node RSSI percentages between flushes.

    Not thread-safe and does not need to be: sampling and flushing both run on
    the single asyncio loop, and neither awaits mid-update.
    """

    def __init__(self) -> None:
        # node_id -> percentages seen since the last drain.
        self._samples: dict[str, list[int]] = {}

    def sample(self, gateway: Any, node_registry: Any = None) -> int:
        """Read every registered node's RSSI once. Returns samples taken.

        Nodes with no reading contribute nothing rather than a floor value: the
        firmware's -255 sentinel means "never reported", and averaging it in
        would drag a healthy node's window down to a number nobody measured.
        """
        from src.core.devices.entities.node_entity import normalize_rssi, rssi_to_percent

        if gateway is None or node_registry is None:
            return 0
        taken = 0
        for proxy in getattr(gateway, "registered_nodes", {}).values():
            mac = proxy.mac
            node = node_registry.get(mac)
            if node is None:
                continue
            node_props = node.get_feature_data(NODE_SET) or {}
            percent = rssi_to_percent(normalize_rssi(node_props.get("meshRssi")))
            if percent is None:
                continue
            key = node_registry.node_for_mac(mac) or mac
            self._samples.setdefault(key, []).append(percent)
            taken += 1
        return taken

    def drain(self) -> dict[str, tuple[int, int, int]]:
        """Take and clear the window's samples as ``{id: (avg, worst, count)}``.

        Draining rather than reading is what keeps a window closed: a sample
        must belong to exactly one bucket, or a quiet ten minutes would inherit
        the previous ten minutes' readings and look like it had data.
        """
        drained = {
            key: (round(sum(values) / len(values)), min(values), len(values))
            for key, values in self._samples.items()
            if values
        }
        self._samples = {}
        return drained
