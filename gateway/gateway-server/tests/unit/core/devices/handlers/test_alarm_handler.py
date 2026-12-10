# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for alarm_handler.

Verifies the factory produces a callable and the handler:
- skips processing when no NodeConfig is found in the store
- reports firmware's NODE_ALM_LOWBATT as the battery alarm, whatever the gauge reads
- evaluates the synthetic offline alarm based on connectivity status
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_handler
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _make_poll_result(device_id: str, status: str = "online") -> PollResult:
    return PollResult(
        device_id=device_id,
        success=True,
        raw_data={NODE_SET: {"uptime": 1}},
        reason=None,
        connectivity=ConnectivityInfo(
            status=status,
            poll_count=1,
            response_count=1,
            failed_polls=0,
            last_seen=1000.0,
            uri=None,
        ),
    )


def _make_store_with_config(device_id: str, node_id: str = "node-001") -> MagicMock:
    """Return a mock StorePort whose query returns a NodeConfig stub."""
    from src.core.devices.records import NodeConfig

    config = NodeConfig(
        node_id=node_id,
        device_id=device_id,
        name="Row 1",
    )
    store = MagicMock()
    store.query.return_value = [config]
    return store


def _make_empty_store() -> MagicMock:
    """Return a mock StorePort whose query returns nothing (unknown device)."""
    store = MagicMock()
    store.query.return_value = []
    return store


class TestMakeAlarmHandler:
    def test_returns_callable(self) -> None:
        alarm_registry = MagicMock()
        handler = make_alarm_handler(alarm_registry)
        assert callable(handler)

    def test_noop_when_no_config(self) -> None:
        """Handler exits early when the device has no NodeConfig."""
        alarm_registry = MagicMock()
        node_registry = NodeRegistry()
        handler = make_alarm_handler(alarm_registry, node_registry)

        store = _make_empty_store()
        result = _make_poll_result("AA:BB:CC:DD:EE:01")

        handler(store, result)

        alarm_registry.get_or_create.assert_not_called()

    @staticmethod
    def _run_node_alarms(node_props: dict, pwr: dict) -> tuple[MagicMock, list]:
        device_id = "AA:BB:CC:DD:EE:03"
        alarm_mgr = MagicMock()
        alarm_mgr.active_alarms = set()
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        node_registry = NodeRegistry()
        node = node_registry.get_or_create(device_id)
        node.merge_feature_data(NODE_SET, node_props)
        node.merge_feature_data("pwr", pwr)

        handler = make_alarm_handler(alarm_registry, node_registry)
        handler(_make_store_with_config(device_id, "node-002"), _make_poll_result(device_id))

        events = [
            ev
            for call in alarm_mgr.process_alarm_events.call_args_list
            for ev in call.args[0]
            if ev.feature_set == NODE_SET
        ]
        return alarm_mgr, events

    def test_firmware_lowbatt_raises_the_battery_alarm_at_full_soc(self) -> None:
        """A fast ramp can leave the gauge at 100 % on a 23.7 V pack.

        Firmware raised NODE_ALM_LOWBATT on the voltage; the gateway reports it
        rather than re-deciding from batSoc, and the message carries the
        voltage that decided it.
        """
        _, events = self._run_node_alarms(
            {"uptime": 5, "alarms_active": 1 << 0, "alarms_rtn": 0},
            {"batSoc": 100, "vBat": 23.71, "lowBattLockout": True},
        )

        assert len(events) == 1
        ev = events[0]
        assert (ev.alarm_id, ev.is_active, ev.event_type) == (0, True, "alarm_active")
        assert ev.message == "Battery low (23.7 V, 100%)"

    def test_low_soc_alone_raises_nothing(self) -> None:
        """The gateway runs no SoC threshold of its own; firmware owns the decision."""
        _, events = self._run_node_alarms({"uptime": 5, "alarms_active": 0, "alarms_rtn": 0}, {"batSoc": 5})

        assert events == []

    def test_lowbatt_rtn_bit_returns_the_alarm_to_normal_and_reconciles_node_alarms(self) -> None:
        alarm_mgr, events = self._run_node_alarms(
            {"uptime": 5, "alarms_active": 0, "alarms_rtn": 1 << 0},
            {"batSoc": 90, "vBat": 26.4},
        )

        assert [(ev.alarm_id, ev.is_active, ev.event_type) for ev in events] == [(0, False, "alarm_rtn")]
        alarm_mgr.reconcile_node_alarms_with_firmware.assert_called_once_with("node-002", 0, 1 << 0)
        # A poll carrying only node judges only node.
        alarm_mgr.reconcile_with_firmware.assert_not_called()

    def test_active_trumps_a_stale_rtn_bit(self) -> None:
        """A stale RTN bit can leave alarms_rtn set after an unacknowledged clear:
        the alarm raises again, and emitting both bits would retrip the alarm
        every poll. Active wins; the stale RTN bit is not an event."""
        alarm_mgr, events = self._run_node_alarms(
            {"uptime": 5, "alarms_active": 1 << 0, "alarms_rtn": 1 << 0},
            {"batSoc": 100, "vBat": 24.3},
        )

        assert [(ev.is_active, ev.event_type) for ev in events] == [(True, "alarm_active")]
        alarm_mgr.reconcile_node_alarms_with_firmware.assert_called_once_with("node-002", 1 << 0, 0)

    def test_unreported_node_mask_leaves_node_alarms_alone(self) -> None:
        """A node delta without alarms_active is not "no alarms"."""
        alarm_mgr, events = self._run_node_alarms({"uptime": 5}, {"batSoc": 90})

        assert events == []
        alarm_mgr.reconcile_node_alarms_with_firmware.assert_not_called()

    def test_offline_alarm_triggered_when_device_goes_offline(self) -> None:
        """Offline alarm is fired by the observer when a device transitions ONLINE->OFFLINE.

        The offline alarm is not evaluated inside make_alarm_handler's
        closure. It is fired by the observer make_alarm_status_observer
        builds, which the composition root registers as a
        NodeStatusChangeObserver.
        """
        from src.core.alarms.use_cases.alarm_domain import OFFLINE_ALARM_ID
        from src.core.devices.device_domain import NodeIndex
        from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_status_observer
        from src.mesh.feature_data import ConnectionStatus

        device_id = "AA:BB:CC:DD:EE:04"
        node_id = "node-003"

        alarm_mgr = MagicMock()
        alarm_mgr.is_alarm_active.return_value = False
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        # Build a NodeRegistry with the MAC->node link
        node_index = NodeIndex()
        node_index.link(device_id, node_id)
        node_registry = NodeRegistry()
        node_registry.set_node_index(node_index)

        observer = make_alarm_status_observer(alarm_registry, node_registry)

        # ONLINE -> OFFLINE transition
        observer(device_id, ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

        calls = alarm_mgr.process_alarm_events.call_args_list
        offline_events = [
            ev for call in calls for ev in call.args[0] if ev.alarm_id == OFFLINE_ALARM_ID and ev.is_active
        ]
        assert offline_events, "Expected an offline alarm event when device goes offline"

    def test_processes_envsns_active_alarm(self) -> None:
        """An envsns alarms_active bit becomes an alarm_active event (threshold causality)."""
        device_id = "AA:BB:CC:DD:EE:05"
        node_id = "WP-ENV-1"

        alarm_mgr = MagicMock()
        alarm_mgr.active_alarms = set()
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        node_registry = NodeRegistry()
        node = node_registry.get_or_create(device_id)
        node.merge_feature_data(NODE_SET, {"uptime": 10})
        # Bit 0 = ENVSNS_ALM_TEMP_HIGH (fixed-threshold crossing)
        node.merge_feature_data("envsns", {"alarms_active": 0b1, "alarms_rtn": 0})

        handler = make_alarm_handler(alarm_registry, node_registry)
        handler(_make_store_with_config(device_id, node_id), _make_poll_result(device_id))

        events = [
            ev
            for call in alarm_mgr.process_alarm_events.call_args_list
            for ev in call.args[0]
            if ev.feature_set == "envsns"
        ]
        assert len(events) == 1
        ev = events[0]
        assert ev.alarm_id == 0
        assert ev.event_type == "alarm_active"
        assert ev.is_active is True
        assert ev.causality == "threshold"
        assert ev.node_id == node_id
        assert "temp_high" in ev.message

    def test_envsns_rtn_and_board_absent_causality(self) -> None:
        """RTN bits emit alarm_rtn events; the board-absent bit (4) is binary causality."""
        device_id = "AA:BB:CC:DD:EE:06"

        alarm_mgr = MagicMock()
        alarm_mgr.active_alarms = set()
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        node_registry = NodeRegistry()
        node = node_registry.get_or_create(device_id)
        node.merge_feature_data(NODE_SET, {"uptime": 10})
        # RTN on bit 1 (TEMP_LOW, threshold) + active on bit 4 (BRD_ABSENT, binary)
        node.merge_feature_data("envsns", {"alarms_active": 0b10000, "alarms_rtn": 0b10})

        handler = make_alarm_handler(alarm_registry, node_registry)
        handler(_make_store_with_config(device_id, "WP-ENV-2"), _make_poll_result(device_id))

        events = {
            (ev.alarm_id, ev.event_type): ev
            for call in alarm_mgr.process_alarm_events.call_args_list
            for ev in call.args[0]
            if ev.feature_set == "envsns"
        }
        assert set(events) == {(1, "alarm_rtn"), (4, "alarm_active")}
        assert events[(1, "alarm_rtn")].is_active is False
        assert events[(1, "alarm_rtn")].causality == "threshold"
        assert events[(4, "alarm_active")].causality == "binary"

    def test_envsns_quiet_bitmasks_emit_no_events(self) -> None:
        """All-zero envsns bitmasks produce no envsns events (dormant bits cost nothing)."""
        device_id = "AA:BB:CC:DD:EE:07"

        alarm_mgr = MagicMock()
        alarm_mgr.active_alarms = set()
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        node_registry = NodeRegistry()
        node = node_registry.get_or_create(device_id)
        node.merge_feature_data(NODE_SET, {"uptime": 10})
        node.merge_feature_data("envsns", {"alarms_active": 0, "alarms_rtn": 0})

        handler = make_alarm_handler(alarm_registry, node_registry)
        handler(_make_store_with_config(device_id, "WP-ENV-3"), _make_poll_result(device_id))

        envsns_events = [
            ev
            for call in alarm_mgr.process_alarm_events.call_args_list
            for ev in call.args[0]
            if ev.feature_set == "envsns"
        ]
        assert envsns_events == []


@pytest.fixture
def pack_board(monkeypatch: pytest.MonkeyPatch):
    """A board the core has no code for, registered as a pack's alarm catalog; removed afterwards."""
    from src.core.alarms.catalog import DEFAULT_ALARM_CATALOG, AlarmCatalogEntry, register_alarm_catalogs

    monkeypatch.setattr(DEFAULT_ALARM_CATALOG, "_entries", dict(DEFAULT_ALARM_CATALOG._entries))
    register_alarm_catalogs(
        [
            AlarmCatalogEntry(
                feature_set="buoysn",
                type_map={0: "high_temperature", 1: "sensor_offline"},
                messages={0: "Water too warm"},
                default_type="high_temperature",
                count=3,
                label="Buoy",
            )
        ]
    )


@pytest.mark.usefixtures("pack_board")
def test_a_pack_board_raises_alarms_from_its_catalog() -> None:
    """A registered board's slots are scanned with no handler code of its own."""
    device_id = "AA:BB:CC:DD:EE:09"
    alarm_mgr = MagicMock()
    alarm_mgr.active_alarms = set()
    alarm_registry = MagicMock()
    alarm_registry.get_or_create.return_value = alarm_mgr
    node_registry = NodeRegistry()
    node = node_registry.get_or_create(device_id)
    node.merge_feature_data(NODE_SET, {"uptime": 10})
    node.merge_feature_data("buoysn", {"alarms_active": 0b011, "alarms_rtn": 0b100})

    handler = make_alarm_handler(alarm_registry, node_registry)
    handler(_make_store_with_config(device_id, "WP-BUOY"), _make_poll_result(device_id))

    events = [
        ev
        for call in alarm_mgr.process_alarm_events.call_args_list
        for ev in call.args[0]
        if ev.feature_set == "buoysn"
    ]
    assert [(ev.alarm_id, ev.event_type, ev.causality, ev.message) for ev in events] == [
        (0, "alarm_active", "threshold", "Water too warm"),
        (1, "alarm_active", "binary", "Buoy alarm 1"),
        (2, "alarm_rtn", "threshold", "Buoy alarm 2"),
    ]


@pytest.mark.usefixtures("pack_board")
def test_a_pack_may_not_redeclare_a_board_differently() -> None:
    from src.core.alarms.catalog import DEFAULT_ALARM_CATALOG, AlarmCatalogEntry, register_alarm_catalogs

    registered = DEFAULT_ALARM_CATALOG.entry_for("buoysn")
    assert registered is not None
    register_alarm_catalogs([registered])  # as it is registered: accepted
    with pytest.raises(ValueError, match="'buoysn' is declared differently"):
        register_alarm_catalogs([AlarmCatalogEntry(feature_set="buoysn", count=1)])
    assert DEFAULT_ALARM_CATALOG.entry_for("buoysn") == registered
