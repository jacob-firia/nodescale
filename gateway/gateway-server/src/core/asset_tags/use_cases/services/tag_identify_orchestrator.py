# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tag-driven node identify-LED orchestrator (eager triggering).

Owns ``node.do_id`` lifecycle in response to BLE asset-tag sightings:

- For each tag, picks the closest reporting node by max RSSI (least
  negative dBm) among observations newer than ``stale_obs_sec``, ignoring
  observations weaker than ``rssi_floor_dbm``.
- Refcount semantics: a node's identify LED is on iff it is currently the
  closest reporter for at least one admitted tag. The LED stays on as long as
  any tag still drives it; it turns off only when the tag set empties.
- Hysteresis: the incumbent assignment for a tag is only displaced when a
  candidate beats it by ``hysteresis_dbm`` or more, preventing flapping when
  two nodes see the tag at near-equal RSSI.
- Debounce: per-node cool-down between LED writes (``debounce_sec``). A
  state change observed inside the cooldown is held until ``reconcile`` runs
  again after the window elapses; eager triggering means subsequent TAGCTL
  ingests retry within seconds at typical poll cadence.
- One write per state change: a write that does not land is not re-issued. The
  LED is a statement about where a tag is *now*, and ``node.do_id`` is a
  one-shot the write path resolves within a poll rather than queueing.
  Re-issuing until it stuck is how a lamp lit long after the tag had moved on.

Triggering is eager-only — the orchestrator is invoked from
``make_asset_tag_handler`` on every poll that carries TAGCTL data. No periodic
sweep loop. With ~5 s polls across N nodes, ``reconcile`` runs roughly N/5
times per second, well below any user-visible latency budget.

The write itself is delegated to ``identify_device`` (the canonical
``ORCHESTRATION_OWNED`` path for ``node.do_id``); Twin Wins drift enforcement
is bypassed for this property by design so the orchestrator owns
the lifecycle uncontested.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from src.core.devices.node_queries import get_config_by_device_id
from src.core.devices.use_cases.commands.device_actions import identify_device
from src.core.shared.clock import now

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from src.core.asset_tags.use_cases.asset_tag import AssetTag, AssetTagRegistry
    from src.core.devices.ports import MeshServicePort, StorePort

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TagIdentifyConfig:
    """Tunables for the tag-driven identify LED orchestrator.

    Defaults target a 5 s mesh poll cadence and ~5 dB BLE RSSI noise. The
    settings-level default for ``TAG_LED_ENABLE`` is ``True`` — this dataclass
    default keeps ``enabled=False`` as a defensive construction-time fallback
    for callers that build a ``TagIdentifyConfig`` without an explicit flag
    (production wires ``enabled=settings.TAG_LED_ENABLE`` from lifespan, and
    tests pass it explicitly). Set ``TAG_LED_ENABLE=false`` in ``.env`` to
    disable on a given gateway.
    """

    enabled: bool = False
    rssi_floor_dbm: int = -85
    hysteresis_dbm: int = 5
    stale_obs_sec: int = 30
    debounce_sec: int = 5


class TagIdentifyOrchestrator:
    """Eager orchestrator that drives node identify LEDs from tag sightings.

    Holds two reciprocal indexes plus per-node debounce / desired-state
    bookkeeping, all in-memory. The registry it observes is the canonical
    ``AssetTagRegistry``; this class never mutates it.

    Invariants:
        - ``self._assignments[mac] == device_id`` ⇔ ``mac in self._refcount[device_id]``
        - ``device_id in self._desired_state`` ⇔ at least one write has been
          attempted for that device (regardless of success).
    """

    def __init__(
        self,
        config: TagIdentifyConfig,
        registry: AssetTagRegistry,
        store: StorePort,
        mesh_service: MeshServicePort,
        clock: Callable[[], datetime] = now,
        lamp_enabled_provider: Callable[[], bool] | None = None,
    ) -> None:
        self._config = config
        self._registry = registry
        self._store = store
        self._mesh_service = mesh_service
        self._clock = clock
        self._lamp_enabled_provider: Callable[[], bool] = (
            lamp_enabled_provider if lamp_enabled_provider is not None else lambda: True
        )
        # tag_mac (int) -> currently-assigned device_id (node MAC string)
        self._assignments: dict[int, str] = {}
        # device_id -> set of tag_mac currently driving its LED
        self._refcount: dict[str, set[int]] = {}
        # device_id -> last successful LED-state write
        self._last_change: dict[str, datetime] = {}
        # device_id -> last desired LED state we successfully wrote
        self._desired_state: dict[str, bool] = {}

    # ── Snapshot accessors (diagnostics / tests) ────────────────────

    def assignments(self) -> dict[int, str]:
        """Snapshot of tag → node device_id assignments."""
        return dict(self._assignments)

    def refcount(self, device_id: str) -> int:
        """Count of tags currently driving the given node's LED."""
        return len(self._refcount.get(device_id, ()))

    def desired_state(self, device_id: str) -> bool | None:
        """Last desired LED state we wrote for the node, or None if never."""
        return self._desired_state.get(device_id)

    # ── Reconciliation entry point ──────────────────────────────────

    def reconcile(self) -> None:
        """Recompute closest-node per tag and emit any LED state changes.

        Idempotent. Safe to call as often as new TAGCTL data arrives — typical
        cadence is once per poll response that carried tag data.
        """
        if not self._config.enabled:
            return
        if not self._lamp_enabled_provider():
            return
        try:
            now_ts = self._clock()
            new_assignments = self._compute_assignments(now_ts)
            self._apply_diff(new_assignments, now_ts)
        except Exception:
            log.exception("TagIdentifyOrchestrator.reconcile failed; LED state may lag")

    # ── Internals ───────────────────────────────────────────────────

    def _compute_assignments(self, now_ts: datetime) -> dict[int, str]:
        """For each tag, decide the closest node (or skip if none qualify)."""
        out: dict[int, str] = {}
        for tag in self._registry.all_tags():
            best = self._pick_closest(tag, now_ts)
            if best is not None:
                out[tag.mac] = best
        return out

    def _pick_closest(self, tag: AssetTag, now_ts: datetime) -> str | None:
        """Apply staleness, RSSI floor, and hysteresis to pick a node."""
        stale_cutoff = now_ts - timedelta(seconds=self._config.stale_obs_sec)
        candidates: list[tuple[str, float]] = []
        for device_id, obs in tag.observations.items():
            if obs.last_seen_at < stale_cutoff:
                continue
            if obs.last_rssi_dbm < self._config.rssi_floor_dbm:
                continue
            candidates.append((device_id, obs.last_rssi_dbm))
        if not candidates:
            return None

        # Closest = highest (least negative) RSSI.
        candidates.sort(key=lambda item: item[1], reverse=True)
        new_best, new_best_rssi = candidates[0]

        # Hysteresis: stick with the current incumbent unless a candidate
        # beats it by hysteresis_dbm. If the incumbent is no longer
        # observable (or stale, or below floor), the candidate wins outright.
        current = self._assignments.get(tag.mac)
        if current is not None and current != new_best:
            current_rssi = next((rssi for d, rssi in candidates if d == current), None)
            if current_rssi is not None:
                margin = new_best_rssi - current_rssi
                if margin < self._config.hysteresis_dbm:
                    return current

        return new_best

    def _apply_diff(self, new_assignments: dict[int, str], now_ts: datetime) -> None:
        """Diff old vs new assignments, rebuild refcount, drive LED writes."""
        # Rebuild refcount from scratch; cheap and avoids transient inconsistency.
        new_refcount: dict[str, set[int]] = {}
        for mac, device_id in new_assignments.items():
            new_refcount.setdefault(device_id, set()).add(mac)

        # Touch every node that has been assigned at any point so the
        # one losing its last tag also gets its LED turned off this pass.
        affected = set(self._refcount) | set(new_refcount) | set(self._desired_state)

        self._assignments = new_assignments
        self._refcount = new_refcount

        # Emit ON writes before OFF writes so a tag moving between nodes
        # keeps continuous LED indication: the new owner lights up before the
        # old one goes dark. Secondary sort by device_id for stable, testable
        # ordering when multiple nodes transition the same direction.
        ordered = sorted(
            affected,
            key=lambda device_id: (not bool(new_refcount.get(device_id)), device_id),
        )
        for device_id in ordered:
            should_be_on = bool(new_refcount.get(device_id))
            self._maybe_write(device_id, now_ts, should_be_on=should_be_on)

    def _maybe_write(self, device_id: str, now_ts: datetime, *, should_be_on: bool) -> None:
        """Issue identify_device, gated by idempotency and debounce."""
        prev = self._desired_state.get(device_id)
        if prev == should_be_on:
            return  # Already in the desired state — no write.

        last = self._last_change.get(device_id)
        if last is not None:
            elapsed = (now_ts - last).total_seconds()
            if elapsed < self._config.debounce_sec:
                # Defer; a future reconcile() will retry once the window
                # expires (eager triggering means we'll be back within
                # seconds at typical poll cadence).
                return

        # Translate device_id (mesh MAC) → node_id (commissioned name).
        # Uncommissioned devices have no NodeConfig and are skipped.
        config = get_config_by_device_id(self._store, device_id)
        if config is None:
            log.debug(
                "Tag-identify: skipping uncommissioned device_id=%s (no NodeConfig)",
                device_id,
            )
            return

        ok = identify_device(self._store, self._mesh_service, config.node_id, active=should_be_on)

        # One attempt per state change, whether or not it landed. The
        # bookkeeping is updated either way, which is what makes this a
        # stand-down rather than a retry loop: reconcile runs several times a
        # second at typical poll cadence, so leaving the failure unrecorded
        # meant re-issuing the write until it stuck. A lamp that finally lights
        # ten minutes later, beside a tech who has moved two rows on, is worse
        # than one that never lit — they have no way to know it is stale.
        # The next genuine transition writes again.
        self._desired_state[device_id] = should_be_on
        self._last_change[device_id] = now_ts

        if ok:
            log.info(
                "Tag-identify: %s do_id=%s (refcount=%d, node_id=%s)",
                device_id,
                should_be_on,
                len(self._refcount.get(device_id, ())),
                config.node_id,
            )
        else:
            log.info(
                "Tag-identify: %s do_id=%s not delivered (node_id=%s); standing down "
                "until the assignment changes",
                device_id,
                should_be_on,
                config.node_id,
            )
