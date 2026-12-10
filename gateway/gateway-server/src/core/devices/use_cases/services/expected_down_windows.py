# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""When a node is expected to go silent, and for how long.

Two causes are known, each anchored on evidence the transport hands over
(``ExpectedDownPort``), never on the twin's accumulated state:

- **An operator reboot.** A poll that delivers ``node.rebootTmo > 0`` arms
  a window on the node: polls go on until the reboot is due (delivery +
  timeout + the firmware's latch slack), then are skipped until the node
  rejoins or the rejoin window runs out.
- **A firmware install on the mesh processor.** A poll that delivers
  ``node.fwMainSet > 0`` (not a replay of a stored value) sets a marker; a
  report of ``node.fwMainPct`` between 1 and 99 activates it. The first poll
  failure while the download was seen recently is the post-install reboot:
  it arms an install window starting then.

A poll failure inside an armed window is expected, so the transport counts
nothing for it. One while the window is still counting down means the node
reset early, and the window's skip moves to now.

The timing comes from the mesh's settings (``settings``), read on each use,
so a changed setting counts from the next poll.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.shared.clock import epoch
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.devices.ports import NodeRegistryPort

log = logging.getLogger(__name__)

# The settings each window reads, with the mesh gateway's defaults (seconds):
# reboot_rejoin_window   after the reboot is due: time for the node to rejoin
# reboot_latch_slack     the firmware latches rebootTmo on its 1 s monitor tick
# ota_download_and_reboot  the image fetch, the reboot and the rejoin, in all
# ota_pct_recency        a marker converts a failure only if fwMainPct was this recent
# ota_marker_ttl         a delivered marker with no download evidence expires
SETTING_KEYS = (
    "reboot_rejoin_window",
    "reboot_latch_slack",
    "ota_download_and_reboot",
    "ota_pct_recency",
    "ota_marker_ttl",
)


class ExpectedDownWindows:
    """Arm and read the expected-down windows of the nodes in ``node_registry``.

    Args:
        node_registry: The domain nodes, which carry each window.
        settings: The mesh's settings; read for the ``SETTING_KEYS``.
    """

    def __init__(self, node_registry: NodeRegistryPort, settings: Callable[[], Mapping[str, Any]]) -> None:
        self._nodes = node_registry
        self._settings = settings
        # Per node: when an install was delivered, and when its download was
        # last seen (0.0 until it is). Edge-triggered only.
        self._ota_markers: dict[str, dict[str, float]] = {}

    def on_writes_delivered(self, twin: Any, sent: Mapping[str, Mapping[str, Any]]) -> None:
        """A poll delivered ``sent`` (feature set → property → value) to ``twin``'s node."""
        node_props = sent.get(NODE_SET)
        if not node_props:
            return
        reboot_tmo = node_props.get("rebootTmo")
        if isinstance(reboot_tmo, int | float) and reboot_tmo > 0:
            self.arm_reboot_window(twin.mac, int(reboot_tmo))
        fw_main_set = node_props.get("fwMainSet")
        if isinstance(fw_main_set, int | float) and fw_main_set > 0:
            # A stored value replayed on reconnect (source "sync") is no new
            # install, so it sets no marker.
            state = twin.get_property_sync_state(NODE_SET, "fwMainSet")
            if state is None or state.source_kind != "sync":
                self._ota_markers[twin.mac] = {"delivered_at": epoch(), "last_pct_at": 0.0}
                log.info("Node %s: main OTA delivery marker set", twin.mac)

    def on_report(self, device_id: str, report: Mapping[str, Any]) -> None:
        """A poll of the node brought ``report``: a download in progress activates its marker."""
        pct = report.get(NODE_SET, {}).get("fwMainPct")
        marker = self._ota_markers.get(device_id)
        if marker is not None and isinstance(pct, int | float) and 1 <= pct <= 99:
            marker["last_pct_at"] = epoch()

    def failure_is_expected(self, device_id: str, reason: str) -> bool:
        """Whether a poll failure of the node is part of a reboot it is expected to make.

        True inside an armed window (promoting a window still counting down
        to now: the node reset early), and for the first failure after a
        recently seen download, which arms the install window and consumes
        the marker. Any internal error reads as not expected.
        """
        try:
            node = self._nodes.get(device_id)
            if node is not None:
                status = node.expected_down_status()
                if status is not None and not status.is_expired(epoch()):
                    if not node.is_poll_suppressed():
                        node.mark_expected_down(
                            status.deadline_epoch,
                            status.cause,
                            skip_from_epoch=epoch(),
                            set_at_epoch=status.set_at_epoch,
                        )
                    log.info(
                        "Node %s poll failure (%s) inside expected reboot window (cause=%s) — suppressed",
                        device_id,
                        reason,
                        status.cause,
                    )
                    return True
            if self._marker_converts(device_id):
                self._ota_markers.pop(device_id, None)
                self.arm_install_window(device_id)
                log.info(
                    "Node %s poll failure (%s) follows observed main download — treating as post-install reboot",
                    device_id,
                    reason,
                )
                return True
        except Exception:  # noqa: BLE001 -- a classification fault counts the failure normally
            log.warning(
                "expected-reboot failure guard errored for %s; counting failure normally", device_id, exc_info=True
            )
        return False

    def forget(self, device_id: str) -> None:
        """Drop what is held for the node: it registered (so it rebooted), or it is gone."""
        self._ota_markers.pop(device_id, None)

    def arm_reboot_window(self, device_id: str, reboot_tmo_sec: int) -> None:
        """Arm the window of a reboot due ``reboot_tmo_sec`` from now.

        The skip starts once the reboot is due (now + the timeout + the
        latch slack); the node rejoining, or the rejoin window running out,
        ends it. A node not in the registry arms nothing.
        """
        node = self._nodes.get(device_id)
        if node is None:
            return
        settings = self._settings()
        slack = settings["reboot_latch_slack"]
        window = settings["reboot_rejoin_window"]
        skip_from = epoch() + reboot_tmo_sec + slack
        try:
            node.mark_expected_down(skip_from + window, "operator_reboot", skip_from_epoch=skip_from)
        except Exception:  # noqa: BLE001 -- arming is best-effort and never fails the poll
            log.warning("Failed to arm reboot window for %s; polling will not be suppressed", device_id, exc_info=True)
            return
        log.info(
            "Node %s reboot window armed at delivery (tmo=%ds, skip_from=+%ds, deadline=+%ds)",
            device_id,
            reboot_tmo_sec,
            reboot_tmo_sec + slack,
            reboot_tmo_sec + slack + window,
        )

    def arm_install_window(self, device_id: str) -> None:
        """Arm a firmware install's window, skipping polls from now. A node not in the registry arms nothing."""
        node = self._nodes.get(device_id)
        if node is None:
            return
        window = self._settings()["ota_download_and_reboot"]
        now = epoch()
        try:
            node.mark_expected_down(now + window, "ota_install", skip_from_epoch=now)
        except Exception:  # noqa: BLE001 -- arming is best-effort and never fails the poll
            log.warning("Failed to arm OTA window for %s; polling will not be suppressed", device_id, exc_info=True)
            return
        log.info("Node %s OTA reboot window armed (window=%ds)", device_id, window)

    def _marker_converts(self, device_id: str) -> bool:
        """Whether the node's marker makes a failure its post-install reboot.

        It does when the install was delivered and its download was seen
        within ``ota_pct_recency``. A marker past ``ota_marker_ttl`` since
        it last moved is dropped here.
        """
        marker = self._ota_markers.get(device_id)
        if marker is None:
            return False
        settings = self._settings()
        now = epoch()
        if now - max(marker["delivered_at"], marker["last_pct_at"]) > settings["ota_marker_ttl"]:
            del self._ota_markers[device_id]
            return False
        if marker["last_pct_at"] <= 0.0:
            return False
        return (now - marker["last_pct_at"]) <= float(settings["ota_pct_recency"])
