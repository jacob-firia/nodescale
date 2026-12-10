# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

import pytest

from src.simulation.mock.behaviors.tag_scanner import (
    ALARM_STATE_ALARM,
    ALARM_STATE_NO_ALARM,
    ALARM_STATE_RETURNED_TO_NORMAL,
    ALM_OVERFLOW,
    ALM_SCAN_FAULT,
    TAG_MAX_TAGS,
    ObservedTag,
    TagScanner,
)


@pytest.mark.unit
class TestTagScannerBasicTable:
    def test_default_table_is_empty(self) -> None:
        scanner = TagScanner()
        assert scanner.tag_count == 0

    def test_add_tag_into_empty_table(self) -> None:
        scanner = TagScanner(scan_en=True)
        result = scanner.add_tag(0xABC, -65.0)
        assert result is True
        assert scanner.tag_count == 1
        assert scanner.tags[0].mac == 0xABC
        assert scanner.tags[0].rssi == -65.0

    def test_re_observation_updates_rssi_and_last_seen(self) -> None:
        scanner = TagScanner(scan_en=True)
        scanner.add_tag(0xABC, -65.0)
        scanner._now_seconds = 10.0  # advance simulated clock
        scanner.add_tag(0xABC, -55.0)
        assert scanner.tag_count == 1  # not appended; same slot updated
        assert scanner.tags[0].rssi == -55.0
        assert scanner.tags[0].last_seen_seconds == 10.0

    def test_remove_tag_returns_true_when_present(self) -> None:
        scanner = TagScanner(scan_en=True)
        scanner.add_tag(0xABC, -65.0)
        assert scanner.remove_tag(0xABC) is True
        assert scanner.tag_count == 0

    def test_remove_tag_returns_false_when_absent(self) -> None:
        scanner = TagScanner()
        assert scanner.remove_tag(0xABC) is False

    def test_clear_tags_empties_table(self) -> None:
        scanner = TagScanner(scan_en=True)
        scanner.add_tag(0xABC, -65.0)
        scanner.add_tag(0xDEF, -70.0)
        scanner.clear_tags()
        assert scanner.tag_count == 0

    def test_set_tag_rssi_updates_existing_tag(self) -> None:
        scanner = TagScanner(scan_en=True)
        scanner.add_tag(0xABC, -65.0)
        scanner._now_seconds = 5.0
        result = scanner.set_tag_rssi(0xABC, -55.0)
        assert result is True
        assert scanner.tags[0].rssi == -55.0
        assert scanner.tags[0].last_seen_seconds == 5.0  # refreshed

    def test_set_tag_rssi_returns_false_when_absent(self) -> None:
        scanner = TagScanner()
        assert scanner.set_tag_rssi(0xABC, -55.0) is False

    def test_tag_max_tags_constant_is_16(self) -> None:
        assert TAG_MAX_TAGS == 16

    def test_observed_tag_has_required_fields(self) -> None:
        tag = ObservedTag(mac=0xABC, rssi=-65.0, last_seen_seconds=0.0)
        assert tag.mac == 0xABC
        assert tag.rssi == -65.0
        assert tag.last_seen_seconds == 0.0


@pytest.mark.unit
class TestTagScannerThresholdAndScanEnGating:
    def test_below_rssi_thresh_is_dropped_for_new_tag(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-70)
        result = scanner.add_tag(0xABC, -90.0)
        assert result is False
        assert scanner.tag_count == 0

    def test_existing_tag_below_threshold_after_threshold_change_stays(self) -> None:
        # Threshold change alone does NOT evict existing tags; eviction only
        # happens via tag_timeout once below-threshold reports stop refreshing
        # last_seen.
        scanner = TagScanner(scan_en=True, rssi_thresh=-70)
        scanner.add_tag(0xABC, -65.0)
        scanner.rssi_thresh = -50  # raise threshold
        assert scanner.tag_count == 1  # still there

    def test_re_observation_below_threshold_drops_silently(self) -> None:
        # Firmware: below-threshold reports are ignored for existing entries
        # too — RSSI and last_seen are NOT updated, so the tag ages out.
        scanner = TagScanner(scan_en=True, rssi_thresh=-70, tag_timeout=10)
        scanner.add_tag(0xABC, -65.0)  # admitted at t=0
        scanner.tick(5.0)  # t=5
        result = scanner.add_tag(0xABC, -85.0)  # re-obs at lower RSSI
        assert result is False
        assert scanner.tags[0].rssi == -65.0  # unchanged
        assert scanner.tags[0].last_seen_seconds == 0  # not refreshed

    def test_existing_tag_ages_out_when_only_below_threshold_reports_arrive(self) -> None:
        # Companion to the test above: with no above-threshold refreshes,
        # the tag should drop off after tag_timeout elapses.
        scanner = TagScanner(scan_en=True, rssi_thresh=-70, tag_timeout=10)
        scanner.add_tag(0xABC, -65.0)
        for _ in range(15):
            scanner.tick(1.0)
            scanner.add_tag(0xABC, -85.0)  # below threshold; ignored
        assert scanner.tag_count == 0

    def test_add_when_scan_disabled_drops_new_tag(self) -> None:
        scanner = TagScanner(scan_en=False)
        result = scanner.add_tag(0xABC, -50.0)
        assert result is False
        assert scanner.tag_count == 0

    def test_add_when_scan_disabled_drops_re_observation_too(self) -> None:
        # Firmware: scan_stop sent to the coprocessor, no "tag" RPCs reach the main SoC,
        # so neither new admissions nor re-observations happen.
        scanner = TagScanner(scan_en=True)
        scanner.add_tag(0xABC, -65.0)
        scanner.scan_en = False
        result = scanner.add_tag(0xABC, -55.0)
        assert result is False
        assert scanner.tags[0].rssi == -65.0  # unchanged

    def test_rssi_at_exact_threshold_is_admitted(self) -> None:
        # Firmware uses `>=` (tag_mon.c); we use `<` to drop, so equality is admitted.
        # Pinning this to catch any future drift to `<=`.
        scanner = TagScanner(scan_en=True, rssi_thresh=-70)
        result = scanner.add_tag(0xABC, -70.0)
        assert result is True
        assert scanner.tag_count == 1


@pytest.mark.unit
class TestTagScannerAlarmStateMachine:
    def test_alarm_constants_match_firmware_bits(self) -> None:
        assert ALM_SCAN_FAULT == 1 << 0
        assert ALM_OVERFLOW == 1 << 1

    def test_default_alarm_state_is_zero(self) -> None:
        scanner = TagScanner()
        assert scanner.alarms_active == 0
        assert scanner.alarms_rtn == 0
        assert scanner.alarms_ack == 0

    def test_raise_sets_active_bit(self) -> None:
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        assert scanner.alarms_active & ALM_OVERFLOW

    def test_raise_already_active_is_idempotent(self) -> None:
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        scanner._raise(ALM_OVERFLOW)
        assert scanner.alarms_active == ALM_OVERFLOW

    def test_clear_unsets_active_and_latches_rtn(self) -> None:
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        scanner._clear(ALM_OVERFLOW)
        assert scanner.alarms_active & ALM_OVERFLOW == 0
        assert scanner.alarms_rtn & ALM_OVERFLOW

    def test_clear_inactive_alarm_does_not_latch_rtn(self) -> None:
        # Firmware: rtn only latches on active→inactive transition.
        scanner = TagScanner()
        scanner._clear(ALM_OVERFLOW)
        assert scanner.alarms_rtn == 0

    def test_ack_clears_rtn_bits(self) -> None:
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        scanner._clear(ALM_OVERFLOW)
        scanner.process_alarm_ack(ALM_OVERFLOW)
        assert scanner.alarms_rtn == 0
        assert scanner.alarms_ack == 0

    def test_ack_only_clears_specified_bits(self) -> None:
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        scanner._raise(ALM_SCAN_FAULT)
        scanner._clear(ALM_OVERFLOW)
        scanner._clear(ALM_SCAN_FAULT)
        # rtn now has both
        scanner.process_alarm_ack(ALM_OVERFLOW)
        assert scanner.alarms_rtn == ALM_SCAN_FAULT

    def test_ack_with_zero_mask_is_noop(self) -> None:
        # Defensive: a zero mask should not blow up and should not change state.
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        scanner._clear(ALM_OVERFLOW)  # rtn now has ALM_OVERFLOW
        scanner.process_alarm_ack(0)
        assert scanner.alarms_rtn == ALM_OVERFLOW  # unchanged
        assert scanner.alarms_ack == 0

    def test_ack_with_bit_not_in_rtn_is_noop(self) -> None:
        # Operator acks a bit that never RTN'd — should not raise or
        # corrupt other rtn state.
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        scanner._clear(ALM_OVERFLOW)
        scanner.process_alarm_ack(ALM_SCAN_FAULT)  # not in rtn
        assert scanner.alarms_rtn == ALM_OVERFLOW  # unchanged
        assert scanner.alarms_ack == 0

    def test_ack_does_not_touch_active_bits(self) -> None:
        # Firmware: ack only affects rtn; active alarms continue alarming.
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        scanner._raise(ALM_SCAN_FAULT)
        scanner._clear(ALM_OVERFLOW)  # rtn = ALM_OVERFLOW; active = ALM_SCAN_FAULT
        scanner.process_alarm_ack(ALM_OVERFLOW | ALM_SCAN_FAULT)
        assert scanner.alarms_rtn == 0
        assert scanner.alarms_active == ALM_SCAN_FAULT  # still active


@pytest.mark.unit
class TestTagScannerCapacityEviction:
    def _fill_to_capacity(self, scanner: TagScanner, rssi: float = -85.0) -> None:
        for i in range(TAG_MAX_TAGS):
            scanner.add_tag(0x100000000 + i, rssi)
        assert scanner.tag_count == TAG_MAX_TAGS

    def test_table_full_evicts_weakest_when_stronger_arrives(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        self._fill_to_capacity(scanner, rssi=-85.0)
        # Plant one weakest at -90 via the public control-plane API
        weakest_mac = scanner.tags[0].mac
        scanner.set_tag_rssi(weakest_mac, -90.0)
        result = scanner.add_tag(0xDEADBEEF, -50.0)
        assert result is True
        assert scanner.tag_count == TAG_MAX_TAGS  # still 16
        assert scanner._find_slot(weakest_mac) is None
        assert scanner._find_slot(0xDEADBEEF) is not None

    def test_table_full_drops_weaker_incoming(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        self._fill_to_capacity(scanner, rssi=-50.0)
        result = scanner.add_tag(0xDEADBEEF, -85.0)
        assert result is False
        assert scanner.tag_count == TAG_MAX_TAGS
        assert scanner._find_slot(0xDEADBEEF) is None

    def test_eviction_raises_overflow_alarm(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        self._fill_to_capacity(scanner, rssi=-85.0)
        scanner.add_tag(0xDEADBEEF, -50.0)  # evicts
        assert scanner.alarms_active & ALM_OVERFLOW

    def test_dropped_incoming_does_not_raise_overflow(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        self._fill_to_capacity(scanner, rssi=-50.0)
        scanner.add_tag(0xDEADBEEF, -85.0)  # dropped
        assert scanner.alarms_active & ALM_OVERFLOW == 0

    def test_re_observation_at_capacity_does_not_raise_overflow(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        self._fill_to_capacity(scanner, rssi=-50.0)
        existing_mac = scanner.tags[0].mac
        scanner.add_tag(existing_mac, -55.0)  # update, not add
        assert scanner.alarms_active & ALM_OVERFLOW == 0

    def test_eviction_preserves_slot_index(self) -> None:
        # Firmware writes new tags in place at the evicted slot's index;
        # the simulation must do the same so to_tagctl_dict's parallel
        # tagMac/tagRssi arrays stay stable for downstream consumers.
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        self._fill_to_capacity(scanner, rssi=-85.0)
        # Plant the weakest in the middle of the table.
        weakest_mac = scanner.tags[7].mac
        scanner.set_tag_rssi(weakest_mac, -95.0)
        # Snapshot ordering of tags that should NOT move.
        ordering_before = [t.mac for i, t in enumerate(scanner.tags) if i != 7]
        scanner.add_tag(0xDEADBEEF, -40.0)  # evicts slot 7
        ordering_after = [t.mac for i, t in enumerate(scanner.tags) if i != 7]
        assert ordering_after == ordering_before  # other slots untouched
        assert scanner.tags[7].mac == 0xDEADBEEF  # new tag took the evicted slot

    def test_consecutive_evictions_keep_overflow_active(self) -> None:
        # Each eviction is a separate trigger; alarm stays raised after
        # multiple in a row (it clears only when occupancy drops below capacity).
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        self._fill_to_capacity(scanner, rssi=-85.0)
        scanner.add_tag(0xAAAAAAAA, -50.0)  # evict #1
        scanner.add_tag(0xBBBBBBBB, -45.0)  # evict #2
        scanner.add_tag(0xCCCCCCCC, -40.0)  # evict #3
        assert scanner.alarms_active & ALM_OVERFLOW

    def test_eviction_with_tied_weakest_picks_first_slot(self) -> None:
        # Determinism check: when several slots tie at the weakest RSSI,
        # min() returns the first one encountered. Pin this behavior so
        # downstream consumers can rely on stable eviction order.
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        self._fill_to_capacity(scanner, rssi=-85.0)  # all 16 tied at -85
        first_mac = scanner.tags[0].mac
        scanner.add_tag(0xDEADBEEF, -50.0)
        assert scanner._find_slot(first_mac) is None  # slot 0 was evicted
        assert scanner.tags[0].mac == 0xDEADBEEF  # new tag at slot 0


@pytest.mark.unit
class TestTagScannerAging:
    def test_tick_advances_simulated_clock(self) -> None:
        scanner = TagScanner()
        scanner.tick(1.5)
        assert scanner._now_seconds == 1.5

    def test_tick_evicts_stale_tags(self) -> None:
        scanner = TagScanner(scan_en=True, tag_timeout=10)
        scanner.add_tag(0xABC, -65.0)
        scanner.tick(11.0)
        assert scanner.tag_count == 0

    def test_tick_returns_evicted_tags(self) -> None:
        scanner = TagScanner(scan_en=True, tag_timeout=10)
        scanner.add_tag(0xABC, -65.0)
        scanner.add_tag(0xDEF, -70.0)
        evicted = scanner.tick(11.0)
        assert {t.mac for t in evicted} == {0xABC, 0xDEF}

    def test_tick_keeps_recent_tags(self) -> None:
        scanner = TagScanner(scan_en=True, tag_timeout=10)
        scanner.add_tag(0xABC, -65.0)
        scanner.tick(5.0)
        assert scanner.tag_count == 1

    def test_set_tag_rssi_refreshes_last_seen(self) -> None:
        scanner = TagScanner(scan_en=True, tag_timeout=10)
        scanner.add_tag(0xABC, -65.0)
        scanner.tick(5.0)
        scanner.set_tag_rssi(0xABC, -55.0)  # refreshes last_seen to t=5.0
        scanner.tick(5.0)  # now t=10.0; tag age = 5s, still under timeout
        assert scanner.tag_count == 1

    def test_lower_tag_timeout_evicts_now_stale_tags(self) -> None:
        scanner = TagScanner(scan_en=True, tag_timeout=30)
        scanner.add_tag(0xABC, -65.0)
        scanner.tick(10.0)
        scanner.tag_timeout = 5  # lower below current age
        evicted = scanner.tick(0.0)  # tick with no dt; aging eval still runs
        assert scanner.tag_count == 0
        assert evicted[0].mac == 0xABC

    def test_overflow_auto_clears_when_aging_frees_slot(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-100, tag_timeout=10)
        for i in range(TAG_MAX_TAGS):
            scanner.add_tag(0x100000000 + i, -85.0)
        scanner.add_tag(0xDEADBEEF, -50.0)  # evicts; raises OVERFLOW
        assert scanner.alarms_active & ALM_OVERFLOW
        scanner.tick(11.0)  # everyone ages out
        assert scanner.alarms_active & ALM_OVERFLOW == 0
        assert scanner.alarms_rtn & ALM_OVERFLOW  # rtn latched

    def test_remove_below_capacity_clears_overflow(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        for i in range(TAG_MAX_TAGS):
            scanner.add_tag(0x100000000 + i, -85.0)
        scanner.add_tag(0xDEADBEEF, -50.0)
        assert scanner.alarms_active & ALM_OVERFLOW
        scanner.remove_tag(0xDEADBEEF)
        assert scanner.alarms_active & ALM_OVERFLOW == 0
        assert scanner.alarms_rtn & ALM_OVERFLOW

    def test_clear_tags_clears_overflow(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        for i in range(TAG_MAX_TAGS):
            scanner.add_tag(0x100000000 + i, -85.0)
        scanner.add_tag(0xDEADBEEF, -50.0)
        assert scanner.alarms_active & ALM_OVERFLOW
        scanner.clear_tags()
        assert scanner.alarms_active & ALM_OVERFLOW == 0
        assert scanner.alarms_rtn & ALM_OVERFLOW

    def test_scan_disabled_table_still_ages(self) -> None:
        # Firmware-correct: scan_stop sent to the coprocessor, but the main SoC keeps aging the table.
        scanner = TagScanner(scan_en=True, tag_timeout=10)
        scanner.add_tag(0xABC, -65.0)
        scanner.scan_en = False
        scanner.tick(11.0)
        assert scanner.tag_count == 0

    def test_tick_on_empty_table_returns_empty_list(self) -> None:
        # Defensive: should not raise and should return [] when there is
        # nothing to age out.
        scanner = TagScanner()
        evicted = scanner.tick(11.0)
        assert evicted == []
        assert scanner._now_seconds == 11.0  # clock still advanced

    def test_tag_at_exact_timeout_is_still_alive(self) -> None:
        # Firmware uses strict `>` for the aging compare; pin this so a
        # future regression to `>=` is caught. tag_timeout=10, age=10 → alive.
        scanner = TagScanner(scan_en=True, tag_timeout=10)
        scanner.add_tag(0xABC, -65.0)
        scanner.tick(10.0)
        assert scanner.tag_count == 1
        scanner.tick(0.001)  # nudge over the boundary
        assert scanner.tag_count == 0

    def test_tick_rejects_negative_dt(self) -> None:
        # The simulation has no concept of rewinding time.
        scanner = TagScanner()
        with pytest.raises(ValueError, match="non-negative"):
            scanner.tick(-1.0)


@pytest.mark.unit
class TestTagScannerProcessDesired:
    def test_writes_scan_en(self) -> None:
        scanner = TagScanner()
        scanner.process_desired({"scan_en": True})
        assert scanner.scan_en is True

    def test_writes_rssi_thresh(self) -> None:
        scanner = TagScanner()
        scanner.process_desired({"rssi_thresh": -55})
        assert scanner.rssi_thresh == -55

    def test_writes_tag_timeout(self) -> None:
        scanner = TagScanner()
        scanner.process_desired({"tag_timeout": 60})
        assert scanner.tag_timeout == 60

    def test_writes_scan_interval(self) -> None:
        scanner = TagScanner()
        scanner.process_desired({"scan_interval": 2000})
        assert scanner.scan_interval == 2000

    def test_alarms_ack_clears_rtn(self) -> None:
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        scanner._clear(ALM_OVERFLOW)
        scanner.process_desired({"alarms_ack": ALM_OVERFLOW})
        assert scanner.alarms_rtn == 0
        assert scanner.alarms_ack == 0

    def test_ignores_read_only_keys(self) -> None:
        # tag_count, tag_rssi, tag_mac, alarm, alarms_active, alarms_rtn are READ-only;
        # process_desired must not blow up but must not store them.
        scanner = TagScanner()
        scanner.process_desired(
            {
                "tag_count": 99,
                "tag_rssi": [-50.0],
                "tag_mac": [0xABC],
                "alarm": 99,
                "alarms_active": 0xFFFF,
                "alarms_rtn": 0xFFFF,
            }
        )
        assert scanner.tag_count == 0
        assert scanner.alarms_active == 0
        assert scanner.alarms_rtn == 0

    def test_ignores_unknown_keys(self) -> None:
        scanner = TagScanner()
        scanner.process_desired({"phantomKey": 42})  # no exception

    def test_empty_props_is_noop(self) -> None:
        scanner = TagScanner()
        scanner.process_desired({})  # no exception, no state change
        assert scanner.scan_en is False  # firmware default unchanged
        assert scanner.scan_interval == 1000
        assert scanner.rssi_thresh == -70
        assert scanner.tag_timeout == 30

    def test_writes_multiple_keys_atomically(self) -> None:
        # All keys in one payload must be applied — pinning that the
        # implementation doesn't short-circuit after the first match.
        scanner = TagScanner()
        scanner.process_desired(
            {
                "scan_en": True,
                "scan_interval": 2000,
                "rssi_thresh": -55,
                "tag_timeout": 60,
            }
        )
        assert scanner.scan_en is True
        assert scanner.scan_interval == 2000
        assert scanner.rssi_thresh == -55
        assert scanner.tag_timeout == 60

    def test_set_scan_fault_raises_alarm(self) -> None:
        scanner = TagScanner()
        scanner.set_scan_fault(active=True)
        assert scanner.alarms_active & ALM_SCAN_FAULT

    def test_clear_scan_fault_clears_alarm_and_latches_rtn(self) -> None:
        scanner = TagScanner()
        scanner.set_scan_fault(active=True)
        scanner.set_scan_fault(active=False)
        assert scanner.alarms_active & ALM_SCAN_FAULT == 0
        assert scanner.alarms_rtn & ALM_SCAN_FAULT


@pytest.mark.unit
class TestTagScannerToTagctlDict:
    def test_default_dict_shape(self) -> None:
        scanner = TagScanner()
        d = scanner.to_tagctl_dict()
        assert d == {
            "scan_en": False,
            "scan_interval": 1000,
            "rssi_thresh": -70,
            "tag_timeout": 30,
            "tag_count": 0,
            "tag_rssi": [],
            "tag_mac": [],
            "alarm": ALARM_STATE_NO_ALARM,
            "alarms_active": 0,
            "alarms_rtn": 0,
            "alarms_ack": 0,
        }

    def test_dict_reflects_observations(self) -> None:
        scanner = TagScanner(scan_en=True, rssi_thresh=-100)
        scanner.add_tag(0xABC, -65.0)
        scanner.add_tag(0xDEF, -72.5)
        d = scanner.to_tagctl_dict()
        assert d["tag_count"] == 2
        assert d["tag_mac"] == [0xABC, 0xDEF]
        assert d["tag_rssi"] == [-65.0, -72.5]

    def test_alarm_enum_alarm_when_active(self) -> None:
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        assert scanner.to_tagctl_dict()["alarm"] == ALARM_STATE_ALARM

    def test_alarm_enum_rtn_pending_when_only_rtn(self) -> None:
        scanner = TagScanner()
        scanner._raise(ALM_OVERFLOW)
        scanner._clear(ALM_OVERFLOW)
        assert scanner.to_tagctl_dict()["alarm"] == ALARM_STATE_RETURNED_TO_NORMAL

    def test_alarm_enum_no_alarm_when_clean(self) -> None:
        scanner = TagScanner()
        assert scanner.to_tagctl_dict()["alarm"] == ALARM_STATE_NO_ALARM

    def test_arrays_stay_parallel(self) -> None:
        scanner = TagScanner(scan_en=True)
        scanner.add_tag(0xABC, -65.0)
        scanner.add_tag(0xDEF, -70.0)
        scanner.add_tag(0x123, -55.0)
        d = scanner.to_tagctl_dict()
        assert len(d["tag_mac"]) == d["tag_count"]
        assert len(d["tag_rssi"]) == d["tag_count"]


@pytest.mark.unit
class TestDeriveAlarmEnumRTN:
    """_derive_alarm_enum returns RETURNED_TO_NORMAL (3) for pure-RTN state."""

    def test_rtn_only_returns_three(self) -> None:
        """Raise then clear ALM_SCAN_FAULT; alarm should be 3, not 2."""
        scanner = TagScanner()
        scanner.set_scan_fault(active=True)  # raises bit → ALARM=1
        scanner.set_scan_fault(active=False)  # clears bit → latches rtn
        result = scanner.to_tagctl_dict()
        assert result["alarms_rtn"] != 0, "rtn bit should be latched"
        assert result["alarms_active"] == 0, "no active alarms expected"
        assert result["alarm"] == 3, (
            "Pure-RTN state must return ALARM_STATE_RETURNED_TO_NORMAL=3, " f"got {result['alarm']}"
        )

    def test_active_overrides_rtn(self) -> None:
        """Active alarm takes precedence over any latched rtn bits."""
        scanner = TagScanner()
        scanner.set_scan_fault(active=True)
        scanner.set_scan_fault(active=False)  # latches rtn
        scanner.set_scan_fault(active=True)  # re-raises
        result = scanner.to_tagctl_dict()
        assert result["alarm"] == 1, "active alarm must produce ALARM_STATE_ALARM=1"

    def test_no_alarm_returns_zero(self) -> None:
        """Fresh scanner with no alarms raised returns NO_ALARM=0."""
        scanner = TagScanner()
        assert scanner.to_tagctl_dict()["alarm"] == 0
