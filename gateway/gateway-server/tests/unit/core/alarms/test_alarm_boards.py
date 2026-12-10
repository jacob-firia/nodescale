# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The alarm board codec (``AlarmCatalogEntry.board``), with boards of the test's own.

A pack whose board's alarms a slot scan cannot read gives the board's catalog
entry an ``AlarmBoard``. These tests register two such boards and check each
thing the engine asks of one: its events and where in the poll they are read,
the readings its threshold alarms follow, which of its alarms reconciliation
archives, the message of an alarm first seen already recovered, and whether
every sensor it watches has failed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from src.core.alarms import boards
from src.core.alarms.boards import AlarmBoard
from src.core.alarms.catalog import DEFAULT_ALARM_CATALOG, AlarmCatalogEntry, register_alarm_catalogs
from src.core.alarms.entities.alarm_events import AlarmEvent
from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache, AlarmManager
from src.core.devices.node_domain import NodeRegistry
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_handler

if TYPE_CHECKING:
    from collections.abc import Mapping

pytestmark = pytest.mark.unit

DEVICE = "AA:BB:CC:DD:EE:20"
NODE = "WP-BOARD"


def _bit_events(feature_set: str, data: Mapping[str, Any], node_id: str, device_id: str) -> list[AlarmEvent]:
    active = int(data.get("alarms_active", 0))
    return [
        AlarmEvent(
            node_id=node_id,
            device_id=device_id,
            alarm_id=bit,
            is_active=True,
            causality="threshold",
            event_type="alarm_active",
            feature_set=feature_set,
        )
        for bit in range(8)
        if active & (1 << bit)
    ]


class _ProbeBoard(AlarmBoard):
    """A threshold board: its alarm ids are the threshold rules, its readings in ``levels``."""

    reconciles = True
    threshold_rules = True

    def parse(self, data: Mapping[str, Any], *, node_id: str, device_id: str) -> list[AlarmEvent]:
        return _bit_events("probe", data, node_id, device_id)

    def readings(self, data: Mapping[str, Any]) -> list[Any] | None:
        return data.get("levels")

    def recovered_message(self, alarm_id: int) -> str | None:
        return f"Probe level {alarm_id} recovered"


class _LateBoard(AlarmBoard):
    """A binary board read after the learned sets, whose sensors can all fail."""

    after_learned = True

    def parse(self, data: Mapping[str, Any], *, node_id: str, device_id: str) -> list[AlarmEvent]:
        return _bit_events("late", data, node_id, device_id)

    def sensors_offline(self, data: Mapping[str, Any]) -> bool:
        return data.get("sensors_ok") == 0


@pytest.fixture(autouse=True)
def _boards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DEFAULT_ALARM_CATALOG, "_entries", dict(DEFAULT_ALARM_CATALOG._entries))
    register_alarm_catalogs(
        [
            AlarmCatalogEntry(feature_set="late", board=_LateBoard(), label="Late"),
            AlarmCatalogEntry(feature_set="probe", board=_ProbeBoard(), label="Probe"),
            AlarmCatalogEntry(feature_set="scan", count=1, messages={0: "Scan alarm"}),
        ]
    )


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.active_alarms: dict[Any, Any] = {}

    def update_active_alarm_peaks(self, node_id: str, values: list[float | None], _now: Any) -> None:
        self.calls.append(("peaks", node_id, values))

    def process_alarm_events(self, events: list[AlarmEvent]) -> None:
        self.calls.extend((e.feature_set, e.alarm_id, e.device_id) for e in events)

    def reconcile_with_firmware(self, node_id: str, reported: Mapping[str, int]) -> int:
        self.calls.append(("reconcile", node_id, dict(reported)))
        return 0

    def reconcile_node_alarms_with_firmware(self, *_args: Any) -> int:
        self.calls.append(("reconcile_node",))
        return 0


def _poll(nodes: NodeRegistry) -> _Recorder:
    recorder = _Recorder()
    registry = MagicMock()
    registry.get_or_create.return_value = recorder
    store = MagicMock()
    store.query.return_value = [NodeConfig(node_id=NODE, device_id=DEVICE, name="Unit 1")]
    poll = PollResult(
        device_id=DEVICE,
        success=True,
        raw_data={},
        reason=None,
        connectivity=ConnectivityInfo(
            status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1.0, uri=None
        ),
    )
    make_alarm_handler(registry, nodes)(store, poll)
    return recorder


def test_a_poll_reads_the_codec_boards_in_their_places() -> None:
    nodes = NodeRegistry()
    node = nodes.get_or_create(DEVICE)
    node.merge_feature_data("late", {"alarms_active": 0b1})
    node.merge_feature_data("probe", {"alarms_active": 0b10, "alarms_rtn": 0b100, "levels": [3.0, 9.5]})
    node.merge_feature_data("scan", {"alarms_active": 0b1, "alarms_rtn": 0})

    assert _poll(nodes).calls == [
        ("peaks", NODE, [3.0, 9.5]),
        ("probe", 1, DEVICE),
        ("scan", 0, ""),
        ("late", 0, DEVICE),
        # Only the reconciling board is reported, active | RTN.
        ("reconcile", NODE, {"probe": 0b110}),
    ]


def test_a_reconciling_board_the_node_lacks_reports_no_alarm() -> None:
    register_alarm_catalogs([AlarmCatalogEntry(feature_set="probe2", board=_ProbeBoard())])
    nodes = NodeRegistry()
    nodes.get_or_create(DEVICE).merge_feature_data("probe", {"alarms_active": 0})

    assert ("reconcile", NODE, {"probe": 0, "probe2": 0}) in _poll(nodes).calls


def test_a_node_without_a_reconciling_board_is_not_reconciled() -> None:
    nodes = NodeRegistry()
    nodes.get_or_create(DEVICE).merge_feature_data("late", {"alarms_active": 0})

    assert not [c for c in _poll(nodes).calls if c[0] == "reconcile"]


def test_threshold_rules_reach_only_the_threshold_boards_alarms() -> None:
    cache = AlarmConfigCache()
    cache.set_threshold(NODE, 1, {"alarm_id": 1, "channel": 1, "threshold_trip": 9.0})
    mgr = AlarmManager(history_duration_hours=24, config_cache=cache)
    shared_id = {"node_id": NODE, "alarm_id": 1, "is_active": True, "causality": "threshold"}

    mgr.process_alarm_events(
        [AlarmEvent(feature_set="probe", **shared_id), AlarmEvent(feature_set="late", message="Late 1", **shared_id)]
    )

    assert mgr.active_alarms[(NODE, "probe", 1)].threshold_trip == 9.0
    assert mgr.active_alarms[(NODE, "late", 1)].threshold_trip is None
    assert boards.uses_threshold_rules("probe")
    assert not boards.uses_threshold_rules("late")
    assert not boards.uses_threshold_rules("scan")
    assert not boards.uses_threshold_rules(None)


@pytest.mark.parametrize(("threshold", "served"), [({"unit": "%RH"}, "%RH"), ({"unit": "V"}, "V"), ({}, None)])
def test_an_alarm_serves_its_thresholds_unit(threshold: dict[str, Any], served: str | None) -> None:
    """The core has no unit: an alarm carries the one its threshold names, or none."""
    from src.core.alarms.use_cases.queries.build_alarm_detail import build_alarm_detail

    cache = AlarmConfigCache()
    cache.set_threshold(NODE, 1, {"alarm_id": 1, "channel": 1, "threshold_trip": 80.0, **threshold})
    mgr = AlarmManager(history_duration_hours=24, config_cache=cache)
    mgr.process_alarm_events(
        [AlarmEvent(node_id=NODE, alarm_id=1, is_active=True, causality="threshold", feature_set="probe")]
    )
    alarm = mgr.active_alarms[(NODE, "probe", 1)]

    detail = build_alarm_detail(NODE, "Unit 1", alarm.to_dict(), threshold_cache=cache, mac_address=DEVICE)

    assert alarm.threshold_unit == served
    wire = detail.model_dump(mode="json", by_alias=True)
    assert (wire["threshold"], wire["thresholdUnit"]) == (80.0, served)


def test_peaks_follow_the_readings_of_the_threshold_boards_alarms_only() -> None:
    cache = AlarmConfigCache()
    cache.set_threshold(NODE, 1, {"alarm_id": 1, "channel": 1, "threshold_trip": 9.0})
    mgr = AlarmManager(history_duration_hours=24, config_cache=cache)
    shared_id = {"node_id": NODE, "alarm_id": 1, "is_active": True, "causality": "threshold"}
    mgr.process_alarm_events(
        [AlarmEvent(feature_set="probe", **shared_id), AlarmEvent(feature_set="late", message="Late 1", **shared_id)]
    )
    late_value = mgr.active_alarms[(NODE, "late", 1)].current_value

    mgr.update_active_alarm_peaks(NODE, [3.0, 12.5])

    assert mgr.active_alarms[(NODE, "probe", 1)].current_value == 12.5
    assert mgr.active_alarms[(NODE, "late", 1)].current_value == late_value


def test_an_alarm_first_seen_recovered_takes_its_boards_message() -> None:
    mgr = AlarmManager(history_duration_hours=24)
    rtn = {"node_id": NODE, "alarm_id": 2, "is_active": False, "event_type": "alarm_rtn"}

    mgr.process_alarm_events(
        [
            AlarmEvent(feature_set="probe", causality="threshold", **rtn),
            AlarmEvent(feature_set="late", causality="binary", **rtn),
        ]
    )

    assert mgr.active_alarms[(NODE, "probe", 2)].message == "Probe level 2 recovered"
    # A board with no message of its own falls back to the engine's label.
    assert mgr.active_alarms[(NODE, "late", 2)].message == "Alarm 2 (late)"


def test_readings_and_sensor_health_come_from_the_node_data() -> None:
    data = {"probe": {"levels": [1.0]}, "late": {"sensors_ok": 0}}

    assert boards.threshold_readings(data.get) == [1.0]
    assert boards.sensors_all_offline(data.get) is True
    assert boards.sensors_all_offline({"late": {"sensors_ok": 2}}.get) is False
    assert boards.sensors_all_offline(None) is False
    assert boards.threshold_readings({}.get) is None


def test_active_trumps_a_stale_rtn_bit() -> None:
    assert boards.rtn_not_active(0b011, {"alarms_rtn": 0b110}) == 0b100
