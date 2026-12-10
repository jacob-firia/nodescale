# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The demo pack's envsns (temp/humidity board) alarm catalog and how the engine classifies it.

`ENVSNS_ALARM_TYPE_MAP` classifies the demo product's environmental-sensor alarm
bits (0-4) into the gateway's `AlarmType` vocabulary, as each compiled board's
map does, and the set's spec gives each bit its tier. The invariants under test:

- Every `ENVSNS_ALARM_ENUM` bit carries a valid type (no drift, no `AlarmType()`
  cast failure on the alarm-detail / SSE path), and the board-absent bit (4)
  classifies distinctly as `sensor_offline`.
- Each bit's severity is its spec's: board-absent (4) critical, low humidity (3)
  info, the rest warning.
- On one envsensor node (role `envsns` + `tagctl`), envsns and tagctl alarm bits
  collide numerically (both start at 0) but resolve to distinct alarms — the
  `(node_id, feature_set, alarm_id)` keying, not the bit number, keeps them apart.
- Without the demo pack the gateway has no envsns catalog.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from src.composition.demo import packs as demo_packs
from src.composition.pack_registries import reset_to
from src.core.alarms.catalog import DEFAULT_ALARM_CATALOG
from src.core.alarms.use_cases.alarm_domain import classify_alarm_severity_from_state, classify_alarm_type
from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmManager
from src.core.devices.enums import AlarmType
from src.mesh.features_desc import ENVSNS_ALARM_ENUM
from src.packs.demo.alarms import ENVSNS_ALARM_TYPE_MAP, envsns_alarm_catalog

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def demo_composed() -> Iterator[None]:
    """The registries as the reference application composes them, returned to the core's after."""
    reset_to(demo_packs())
    yield
    reset_to([])


class TestEnvsnsAlarmCatalog:
    """The full 5-bit envsns enum is typed and labelled against the data model."""

    def test_count_matches_enum(self) -> None:
        assert envsns_alarm_catalog().count == len(ENVSNS_ALARM_ENUM.values) == 5

    def test_every_enum_bit_has_a_type(self) -> None:
        for ev in ENVSNS_ALARM_ENUM.values:
            assert ev.value in ENVSNS_ALARM_TYPE_MAP, f"envsns bit {ev.value} ({ev.name}) has no type"

    def test_a_bit_with_no_type_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delitem(ENVSNS_ALARM_TYPE_MAP, 4)
        with pytest.raises(RuntimeError, match=r"missing envsns alarm ids \[4\]"):
            envsns_alarm_catalog()

    def test_bit_numbers_match_the_enum_names(self) -> None:
        # Pin the exact enum-name -> bit mapping this classification depends on, so a
        # reordering of ENVSNS_ALARM_ENUM in features_desc.py surfaces here.
        by_name = {ev.name: ev.value for ev in ENVSNS_ALARM_ENUM.values}
        assert by_name["ENVSNS_ALM_TEMP_HIGH"] == 0
        assert by_name["ENVSNS_ALM_TEMP_LOW"] == 1
        assert by_name["ENVSNS_ALM_HUM_HIGH"] == 2
        assert by_name["ENVSNS_ALM_HUM_LOW"] == 3
        assert by_name["ENVSNS_ALM_BRD_ABSENT"] == 4

    def test_labels_sourced_from_enum_descriptions(self) -> None:
        for ev in ENVSNS_ALARM_ENUM.values:
            assert DEFAULT_ALARM_CATALOG.message_for("envsns", ev.value) == ev.description

    def test_types_are_valid_alarm_type_enum_members(self) -> None:
        # build_alarm_detail casts alarm_type to AlarmType; every envsns type must be
        # valid so the SSE/detail path never raises and the OpenAPI surface is unchanged.
        for alarm_type in ENVSNS_ALARM_TYPE_MAP.values():
            AlarmType(alarm_type)  # raises ValueError if not a member

    def test_the_registered_entry_is_the_packs(self) -> None:
        assert DEFAULT_ALARM_CATALOG.entry_for("envsns") == envsns_alarm_catalog()

    def test_without_the_pack_there_is_no_envsns_catalog(self) -> None:
        reset_to([])
        assert DEFAULT_ALARM_CATALOG.entry_for("envsns") is None


class TestClassifyEnvsnsBranch:
    """classify_alarm_type dispatches envsns on feature_set, via ENVSNS_ALARM_TYPE_MAP."""

    @pytest.mark.parametrize("alarm_id", sorted(ENVSNS_ALARM_TYPE_MAP))
    def test_each_bit_classifies_via_map(self, alarm_id: int) -> None:
        assert (
            classify_alarm_type(feature_set="envsns", causality="binary", alarm_id=alarm_id)
            == (ENVSNS_ALARM_TYPE_MAP[alarm_id])
        )

    def test_temp_high_is_high_temperature(self) -> None:
        assert classify_alarm_type(feature_set="envsns", causality="binary", alarm_id=0) == "high_temperature"

    @pytest.mark.parametrize("alarm_id", [2, 3])
    def test_humidity_bits_are_humidity(self, alarm_id: int) -> None:
        # Humidity above hum_high or below hum_low is its own type, so an operator
        # filtering for temperature alarms is not shown a humidity crossing.
        assert classify_alarm_type(feature_set="envsns", causality="binary", alarm_id=alarm_id) == "humidity"
        assert AlarmType("humidity") == "humidity"  # the reference application registers it

    def test_temp_low_is_still_the_temperature_category(self) -> None:
        # A low crossing is the same temperature category as a high one, the
        # message saying which side.
        assert classify_alarm_type(feature_set="envsns", causality="binary", alarm_id=1) == "high_temperature"

    def test_board_absent_is_sensor_offline(self) -> None:
        # Bit 4 is the one bit whose map value diverges from the generic default —
        # proves the map is consulted, not the fall-through.
        assert classify_alarm_type(feature_set="envsns", causality="binary", alarm_id=4) == "sensor_offline"

    def test_unknown_envsns_bit_defaults_to_high_temperature(self) -> None:
        assert classify_alarm_type(feature_set="envsns", causality="binary", alarm_id=7) == "high_temperature"

    def test_sensor_error_causality_still_wins(self) -> None:
        # The sensor_error short-circuit precedes the feature_set dispatch.
        assert classify_alarm_type(feature_set="envsns", causality="sensor_error", alarm_id=0) == "sensor_failure"


class TestEnvsnsSeverity:
    """envsns has no threshold source; each bit takes the tier its spec gives it."""

    @pytest.mark.parametrize(
        ("alarm_id", "tier"),
        [(0, "warning"), (1, "warning"), (2, "warning"), (3, "info"), (4, "critical")],
    )
    def test_each_bit_takes_its_spec_tier(self, alarm_id: int, tier: str) -> None:
        alarm = SimpleNamespace(device_id="dev", feature_set="envsns", alarm_id=alarm_id)
        assert (
            classify_alarm_severity_from_state(
                alarm_type=ENVSNS_ALARM_TYPE_MAP[alarm_id], threshold_trip=None, current_value=None, alarm=alarm
            )
            == tier
        )

    def test_the_catalog_carries_the_spec_tiers(self) -> None:
        assert dict(envsns_alarm_catalog().severities) == {
            0: "warning",
            1: "warning",
            2: "warning",
            3: "info",
            4: "critical",
        }

    def test_without_the_alarm_the_type_decides(self) -> None:
        # A caller that names no alarm gets the type's tier: sensor_offline is no hardware fault.
        assert (
            classify_alarm_severity_from_state(alarm_type="sensor_offline", threshold_trip=None, current_value=None)
            == "warning"
        )


def _active(node_id: str, feature_set: str, alarm_id: int, message: str) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=True,
        causality="binary",
        event_type="alarm_active",
        feature_set=feature_set,
        message=message,
    )


class TestEnvsnsTagctlCoexistence:
    """On one envsensor node, envsns and tagctl low-bit alarms coexist distinctly."""

    def test_low_bit_collision_resolves_to_distinct_alarms(self) -> None:
        # tagctl bits 0/1 and envsns bits 0/1 share integers but are four alarms.
        mgr = AlarmManager(history_duration_hours=24)
        mgr.process_alarm_events(
            [
                _active("wp-env", "tagctl", 0, "Tag scan fault"),
                _active("wp-env", "tagctl", 1, "Tag buffer overflow"),
                _active("wp-env", "envsns", 0, "Temperature above temp_high threshold"),
                _active("wp-env", "envsns", 1, "Temperature below temp_low threshold"),
            ]
        )

        assert len(mgr.active_alarms) == 4
        for feature_set in ("tagctl", "envsns"):
            for alarm_id in (0, 1):
                assert (
                    "wp-env",
                    feature_set,
                    alarm_id,
                ) in mgr.active_alarms, f"{feature_set} bit {alarm_id} missing"
                assert mgr.is_alarm_active("wp-env", feature_set, alarm_id)

        # No cross-contamination of messages between the colliding bits.
        assert mgr.active_alarms[("wp-env", "envsns", 0)].message == "Temperature above temp_high threshold"
        assert mgr.active_alarms[("wp-env", "tagctl", 0)].message == "Tag scan fault"

    def test_envsns_alarms_carry_their_mapped_type(self) -> None:
        # The two envsns bits whose map values differ (0 -> high_temperature,
        # 4 -> sensor_offline) both land through the manager with the mapped type,
        # while a colliding tagctl bit 0 stays its own alarm.
        mgr = AlarmManager(history_duration_hours=24)
        mgr.process_alarm_events(
            [
                _active("wp-env", "tagctl", 0, "Tag scan fault"),
                _active("wp-env", "envsns", 0, "Temperature above temp_high threshold"),
                _active("wp-env", "envsns", 4, "Sensor board not responding"),
            ]
        )

        assert mgr.active_alarms[("wp-env", "envsns", 0)].alarm_type == "high_temperature"
        assert mgr.active_alarms[("wp-env", "envsns", 4)].alarm_type == "sensor_offline"
        assert ("wp-env", "tagctl", 0) in mgr.active_alarms
        assert len(mgr.active_alarms) == 3
