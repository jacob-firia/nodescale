# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-node BLE tag observation table mirroring the main processor's tag_mon.c semantics."""

from __future__ import annotations

from dataclasses import dataclass, field

TAG_MAX_TAGS = 16  # mirrors features_desc.TAG_MAX_TAGS

# Alarm bit positions (mirror features_desc.TAG_ALARM_ENUM)
ALM_SCAN_FAULT = 1 << 0
ALM_OVERFLOW = 1 << 1

# Derived alarm-state enum (mirror features_desc.alarm_state_t lines 147–155)
ALARM_STATE_NO_ALARM = 0
ALARM_STATE_ALARM = 1
ALARM_STATE_RETURNED_TO_NORMAL = 3   # UNKNOWN=2 intentionally skipped; not a valid mock state


@dataclass
class ObservedTag:
    """Single slot in the 16-slot rolling table.
    `last_seen_seconds` is on the simulated clock, not wall clock."""

    mac: int
    rssi: float
    last_seen_seconds: float


@dataclass
class TagScanner:
    """Per-node capability that mirrors the main processor's firmware tag-table semantics."""

    # RW_NV settings (firmware-matched defaults from features_desc.py)
    scan_en: bool = False
    scan_interval: int = 1000  # ms
    rssi_thresh: int = -70  # dBm
    tag_timeout: int = 30  # seconds

    # Internal state
    _now_seconds: float = 0.0
    _tags: list[ObservedTag] = field(default_factory=list)
    _alarms_active: int = 0
    _alarms_rtn: int = 0
    _alarms_ack: int = 0

    @property
    def tags(self) -> list[ObservedTag]:
        """Read-only-ish view of the slot list. Tests inspect this."""
        return self._tags

    @property
    def tag_count(self) -> int:
        return len(self._tags)

    @property
    def alarms_active(self) -> int:
        return self._alarms_active

    @property
    def alarms_rtn(self) -> int:
        return self._alarms_rtn

    @property
    def alarms_ack(self) -> int:
        return self._alarms_ack

    # _raise / _clear are private — only TagScanner internals (capacity eviction,
    # aging, scan_fault toggle) and tests call them; control plane goes through
    # process_desired / set_scan_fault.
    def _raise(self, bit: int) -> None:
        self._alarms_active |= bit

    def _clear(self, bit: int) -> None:
        """active → inactive transition latches rtn (firmware behavior)."""
        if self._alarms_active & bit:
            self._alarms_rtn |= bit
        self._alarms_active &= ~bit

    def process_alarm_ack(self, mask: int) -> None:
        """Operator ack: clear specified rtn bits and zero alarms_ack.

        Mirrors firmware tag_mon.c: when the gateway writes a non-zero value
        into the `alarms_ack` property, the firmware ANDs that mask with
        `alarms_rtn` (clearing the named return bits) and resets `alarms_ack`
        back to 0. The `process_desired` method routes `alarmsAck`
        writes here so the simulation reproduces the same lifecycle.

        Does NOT touch alarms_active (firmware-correct: ack only affects rtn).
        Bits in the mask that are not currently in rtn are silently no-op'd.
        Mask of 0 is a no-op."""
        self._alarms_rtn &= ~mask
        self._alarms_ack = 0

    def process_desired(self, props: dict) -> None:
        """Apply RW_NV writes from a desired-state CoAP payload.
        Read-only keys (tag_count, tag_rssi, tag_mac, alarm, alarms_active,
        alarms_rtn) are silently ignored — firmware behavior; the gateway
        write-path will already filter these, but be defensive.

        Recognized keys: scan_en (bool), scan_interval (int), rssi_thresh (int),
        tag_timeout (int), alarms_ack (int — routed through process_alarm_ack
        to clear the named rtn bits).
        Keys use snake_case to match features_desc property names and the
        codec's decode_message output."""
        if "scan_en" in props:
            self.scan_en = bool(props["scan_en"])
        if "scan_interval" in props:
            self.scan_interval = int(props["scan_interval"])
        if "rssi_thresh" in props:
            self.rssi_thresh = int(props["rssi_thresh"])
        if "tag_timeout" in props:
            self.tag_timeout = int(props["tag_timeout"])
        if "alarms_ack" in props:
            self.process_alarm_ack(int(props["alarms_ack"]))

    def set_scan_fault(self, *, active: bool) -> None:
        """Mock-only knob: firmware never raises ALM_SCAN_FAULT in normal
        operation (the coprocessor's BLE scanner failure path is hard to provoke
        from a test harness). Tests use this to exercise UI/cloud paths
        that handle the alarm.

        Kwarg-only (`active=True` / `active=False`) per the codebase Ruff
        FBT001 lint policy — boolean positional args are banned because
        they read poorly at the callsite. Callers (the mock control plane,
        E2E tests) must pass `active=` explicitly.

        Routes through _raise / _clear so the rtn-latch lifecycle is
        identical to firmware-triggered alarms."""
        if active:
            self._raise(ALM_SCAN_FAULT)
        else:
            self._clear(ALM_SCAN_FAULT)

    def _derive_alarm_enum(self) -> int:
        """Derive the alarm summary enum from current alarm state.

        Priority: any active bit → ALARM; any rtn bit (cleared active, not acked) →
        RETURNED_TO_NORMAL; else NO_ALARM. Mirrors features_desc.alarm_state_t:
        NO_ALARM=0, ALARM=1, UNKNOWN=2 (unused in mock), RETURNED_TO_NORMAL=3.
        """
        if self._alarms_active != 0:
            return ALARM_STATE_ALARM
        if self._alarms_rtn != 0:
            return ALARM_STATE_RETURNED_TO_NORMAL
        return ALARM_STATE_NO_ALARM

    def to_tagctl_dict(self) -> dict:
        """Wire-shape dict for the codec. Keys use snake_case to match
        features_desc property names so encode_message / decode_message
        round-trips correctly. Parallel tag_mac / tag_rssi arrays bounded
        by tag_count; derived `alarm` enum."""
        return {
            "scan_en": self.scan_en,
            "scan_interval": self.scan_interval,
            "rssi_thresh": self.rssi_thresh,
            "tag_timeout": self.tag_timeout,
            "tag_count": len(self._tags),
            "tag_rssi": [t.rssi for t in self._tags],
            "tag_mac": [t.mac for t in self._tags],
            "alarm": self._derive_alarm_enum(),
            "alarms_active": self._alarms_active,
            "alarms_rtn": self._alarms_rtn,
            "alarms_ack": self._alarms_ack,
        }

    def _find_slot(self, mac: int) -> ObservedTag | None:
        for tag in self._tags:
            if tag.mac == mac:
                return tag
        return None

    def add_tag(self, mac: int, rssi: float) -> bool:
        """Add or update a tag observation.
        Mirrors the firmware tag table (tag_table_add()):
          - scan_en=False: silently drop
          - below rssi_thresh (new or existing MAC): silently drop, return False
            (existing entries that fall below threshold age out via tag_timeout)
          - existing MAC at/above threshold: update RSSI + last_seen, return True
          - new MAC, free slot: insert, return True
          - new MAC at capacity, RSSI > weakest: evict weakest, raise OVERFLOW, return True
          - new MAC at capacity, RSSI <= weakest: silently drop, return False"""
        if not self.scan_en:
            return False
        if rssi < self.rssi_thresh:
            return False
        existing = self._find_slot(mac)
        if existing is not None:
            existing.rssi = rssi
            existing.last_seen_seconds = self._now_seconds
            return True
        if len(self._tags) < TAG_MAX_TAGS:
            self._tags.append(ObservedTag(mac=mac, rssi=rssi, last_seen_seconds=self._now_seconds))
            return True
        # At capacity: find weakest existing slot
        weakest = min(self._tags, key=lambda t: t.rssi)
        if rssi <= weakest.rssi:
            return False  # incoming is not stronger; drop
        idx = self._tags.index(weakest)
        self._tags[idx] = ObservedTag(mac=mac, rssi=rssi, last_seen_seconds=self._now_seconds)
        self._raise(ALM_OVERFLOW)
        return True

    def remove_tag(self, mac: int) -> bool:
        existing = self._find_slot(mac)
        if existing is None:
            return False
        self._tags.remove(existing)
        if len(self._tags) < TAG_MAX_TAGS:
            self._clear(ALM_OVERFLOW)
        return True

    def clear_tags(self) -> None:
        # Empty table is the strongest "below capacity" signal there is, so
        # the OVERFLOW clear is unconditional (asymmetric with remove_tag,
        # which guards the clear on a post-removal capacity check).
        self._tags.clear()
        self._clear(ALM_OVERFLOW)

    def set_tag_rssi(self, mac: int, rssi: float) -> bool:
        """Update RSSI on an existing observation. Refreshes last_seen
        (mirrors firmware re-observation behavior). Returns False if absent.

        Unlike add_tag, this is a control-plane API used by tests and the
        FastAPI control routes — it bypasses scan_en gating so harness code
        can mutate state regardless of the simulated scanner being on/off."""
        existing = self._find_slot(mac)
        if existing is None:
            return False
        existing.rssi = rssi
        existing.last_seen_seconds = self._now_seconds
        return True

    def tick(self, dt_seconds: float = 1.0) -> list[ObservedTag]:
        """Advance simulated clock and evict tags older than tag_timeout.
        Auto-clears ALM_OVERFLOW when occupancy drops below TAG_MAX_TAGS.
        Returns the list of evicted tags (for control-plane response bodies).

        Aging runs regardless of scan_en (firmware-correct: scan_stop sent
        to the coprocessor stops new RPCs, but the main processor keeps timing out existing tags).

        dt_seconds must be non-negative; the simulation has no concept of
        rewinding time. Pass 0.0 to evaluate aging without advancing the
        clock (e.g. after lowering tag_timeout)."""
        if dt_seconds < 0:
            raise ValueError(f"dt_seconds must be non-negative, got {dt_seconds}")
        self._now_seconds += dt_seconds
        evicted = [t for t in self._tags if self._now_seconds - t.last_seen_seconds > self.tag_timeout]
        for tag in evicted:
            self._tags.remove(tag)
        if len(self._tags) < TAG_MAX_TAGS:
            self._clear(ALM_OVERFLOW)
        return evicted
