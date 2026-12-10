# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Which alarms count toward the site: the one helper every fleet reader shares.

The site alarm list, the site alarm count and the cloud telemetry all have to
agree on which alarms count. A device the operator has taken out of service
(by the act its kind defines, ``DeviceKind.out_of_service``) and a device with
no commissioned ``NodeConfig`` do not; everything else does. If each reader wrote that rule
out for itself, the cloud's list could drift from the gateway's own number, so
the rule lives in one module and these tests pin every reader to it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmRegistry
from src.core.alarms.use_cases.queries.alarm_scope import (
    counted_alarm_uuids,
    is_config_in_alarm_scope,
    is_node_in_alarm_scope,
)
from src.core.alarms.use_cases.queries.get_alarm_counts import get_alarm_counts
from src.core.alarms.use_cases.queries.get_alarms import get_alarms
from src.core.devices.node_domain import Node
from src.core.devices.records import NodeConfig
from src.core.devices.rules import device_classification as dc
from src.core.devices.rules.device_classification import CORE_DEVICE_KINDS, DeviceKind
from src.core.shared.pagination import PageParams
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _parked(feature_data: Any) -> bool:
    return (feature_data("rowctl") or {}).get("parked") is True


#: A kind a pack might register: the operator parks a row with ``rowctl.parked``;
#: ``rowctl.forcedOff`` is the row's firmware stopping itself, which parks nothing.
ROW = DeviceKind("pump_row", "pumprow", 10, out_of_service=_parked)


@pytest.fixture(autouse=True)
def row_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in (*CORE_DEVICE_KINDS, ROW)})


@dataclass
class _Store:
    """The two StorePort reads the helper makes, over NodeConfig only."""

    configs: dict[str, NodeConfig] = field(default_factory=dict)

    def get(self, record_type: type, key: str) -> Any | None:
        assert record_type is NodeConfig
        return self.configs.get(key)

    def get_all(self, record_type: type) -> list[Any]:
        assert record_type is NodeConfig
        return list(self.configs.values())


def _node(device_id: str, *, parked: bool = False, forced_off: bool = False) -> Node:
    node = Node(device_id)
    node._connectivity.status = "online"
    node.merge_feature_data(NODE_SET, {"uptime": 900})
    node.merge_feature_data("rowctl", {"parked": parked, "forcedOff": forced_off})
    return node


def _node_registry(nodes: dict[str, Node]) -> MagicMock:
    registry = MagicMock()
    registry.get.side_effect = nodes.get
    return registry


def _trip(registry: AlarmRegistry, node_id: str, alarm_id: int = 2) -> str:
    mgr = registry.get_or_create(node_id)
    mgr.process_alarm_events(
        [
            AlarmEvent(
                node_id=node_id,
                alarm_id=alarm_id,
                is_active=True,
                causality="binary",
                event_type="alarm_active",
                feature_set="rowctl",
                message=f"rowctl alarm {alarm_id}",
            )
        ]
    )
    return mgr.active_alarms[(node_id, "rowctl", alarm_id)].id


def _return(registry: AlarmRegistry, node_id: str, alarm_id: int = 2) -> None:
    registry.get_or_create(node_id).process_alarm_events(
        [
            AlarmEvent(
                node_id=node_id,
                alarm_id=alarm_id,
                is_active=False,
                causality="binary",
                event_type="alarm_rtn",
                feature_set="rowctl",
            )
        ]
    )


@pytest.fixture
def site() -> tuple[_Store, AlarmRegistry, dict[str, Node]]:
    """One commissioned running pump row, node-1 on AA:01, with nothing tripped yet."""
    store = _Store({"node-1": NodeConfig(node_id="node-1", device_id="AA:01", name="Row 1")})
    return store, AlarmRegistry(history_duration_hours=24), {"AA:01": _node("AA:01")}


class TestCountedAlarmUuids:
    def test_running_rows_open_alarm_counts(self, site) -> None:
        store, alarms, nodes = site
        uuid = _trip(alarms, "node-1")

        assert counted_alarm_uuids(store, alarms, _node_registry(nodes)) == [uuid]
        assert is_node_in_alarm_scope(store, _node_registry(nodes), "node-1") is True

    def test_parked_row_does_not_count(self, site) -> None:
        """The operator parking the row takes it out of the site's count."""
        store, alarms, _ = site
        _trip(alarms, "node-1")
        nodes = _node_registry({"AA:01": _node("AA:01", parked=True)})

        assert counted_alarm_uuids(store, alarms, nodes) == []
        assert is_node_in_alarm_scope(store, nodes, "node-1") is False

    def test_firmware_forced_disabled_still_counts(self, site) -> None:
        """Only the operator's act excludes; firmware driving the current mode does not."""
        store, alarms, _ = site
        uuid = _trip(alarms, "node-1")
        nodes = _node_registry({"AA:01": _node("AA:01", forced_off=True)})

        assert counted_alarm_uuids(store, alarms, nodes) == [uuid]
        assert is_node_in_alarm_scope(store, nodes, "node-1") is True

    def test_node_without_a_config_does_not_count(self, site) -> None:
        """An alarm manager whose node has no NodeConfig is outside the fleet."""
        store, alarms, nodes = site
        _trip(alarms, "wp-orphan")

        assert counted_alarm_uuids(store, alarms, _node_registry(nodes)) == []
        assert is_node_in_alarm_scope(store, _node_registry(nodes), "wp-orphan") is False

    def test_node_the_registry_has_never_seen_counts(self, site) -> None:
        """Missing data is not a declaration that a device is out of service."""
        store, alarms, _ = site
        uuid = _trip(alarms, "node-1")

        assert counted_alarm_uuids(store, alarms, _node_registry({})) == [uuid]
        assert is_node_in_alarm_scope(store, _node_registry({}), "node-1") is True

    def test_no_node_registry_counts(self, site) -> None:
        store, alarms, _ = site
        uuid = _trip(alarms, "node-1")

        assert counted_alarm_uuids(store, alarms, None) == [uuid]
        assert is_node_in_alarm_scope(store, None, "node-1") is True

    def test_no_store_counts_nothing(self, site) -> None:
        _, alarms, nodes = site
        _trip(alarms, "node-1")

        assert counted_alarm_uuids(None, alarms, _node_registry(nodes)) == []
        assert is_node_in_alarm_scope(None, _node_registry(nodes), "node-1") is False

    def test_alarm_returned_to_normal_awaiting_ack_does_not_count(self, site) -> None:
        store, alarms, nodes = site
        _trip(alarms, "node-1")
        _return(alarms, "node-1")

        assert counted_alarm_uuids(store, alarms, _node_registry(nodes)) == []

    def test_archived_history_does_not_count(self, site) -> None:
        store, alarms, nodes = site
        uuid = _trip(alarms, "node-1")
        _return(alarms, "node-1")
        assert alarms.get_or_create("node-1").acknowledge_alarm_by_id("node-1", uuid, "admin")

        assert alarms.get_or_create("node-1").alarm_history.get_all(), "the ack archives the alarm"
        assert counted_alarm_uuids(store, alarms, _node_registry(nodes)) == []

    def test_result_is_sorted(self, site) -> None:
        store, alarms, nodes = site
        store.configs["node-2"] = NodeConfig(node_id="node-2", device_id="AA:02", name="Row 2")
        nodes["AA:02"] = _node("AA:02")
        uuids = [_trip(alarms, wp, bit) for wp in ("node-2", "node-1") for bit in (2, 5, 9)]

        assert counted_alarm_uuids(store, alarms, _node_registry(nodes)) == sorted(uuids)

    def test_node_is_looked_up_by_the_configs_device_id(self, site) -> None:
        """After a board swap the config names the device that counts."""
        store, alarms, _ = site
        uuid = _trip(alarms, "node-1")
        store.configs["node-1"] = NodeConfig(node_id="node-1", device_id="BB:01", name="Row 1")
        nodes = {"AA:01": _node("AA:01"), "BB:01": _node("BB:01", parked=True)}

        assert counted_alarm_uuids(store, alarms, _node_registry(nodes)) == []
        nodes["BB:01"] = _node("BB:01")
        assert counted_alarm_uuids(store, alarms, _node_registry(nodes)) == [uuid]


class TestIsConfigInAlarmScope:
    def test_reads_the_node_the_config_names(self) -> None:
        cfg = NodeConfig(node_id="node-1", device_id="AA:01", name="Row 1")

        assert is_config_in_alarm_scope(cfg, _node_registry({"AA:01": _node("AA:01")})) is True
        assert is_config_in_alarm_scope(cfg, _node_registry({"AA:01": _node("AA:01", parked=True)})) is False
        assert is_config_in_alarm_scope(cfg, None) is True


# ── Parity: the set, the count and the list are one rule ────────────────────


def _page() -> PageParams:
    p = MagicMock(spec=PageParams)
    p.limit = 1000
    p.offset = 0
    p.sort = "timestamp"
    p.order = "desc"
    return p


def _fleet(case: str) -> tuple[_Store, AlarmRegistry, dict[str, Node]]:
    """A fleet of every kind of device, each carrying open, returned and acked alarms.

    wp-run: running row. wp-park: parked. wp-unk: node never seen. wp-fw:
    firmware-forced DISABLED. wp-orphan: alarms but no config (never counted).
    ``case`` picks which alarms are left in which state.
    """
    store = _Store(
        {
            wp: NodeConfig(node_id=wp, device_id=mac, name=wp)
            for wp, mac in (("wp-run", "AA:01"), ("wp-park", "AA:02"), ("wp-unk", "AA:03"), ("wp-fw", "AA:04"))
        }
    )
    nodes = {
        "AA:01": _node("AA:01"),
        "AA:02": _node("AA:02", parked=True),
        "AA:04": _node("AA:04", forced_off=True),
    }
    alarms = AlarmRegistry(history_duration_hours=24)
    for wp in ("wp-run", "wp-park", "wp-unk", "wp-fw", "wp-orphan"):
        _trip(alarms, wp, 2)
        _trip(alarms, wp, 5)
        _return(alarms, wp, 5)
        acked = _trip(alarms, wp, 9)
        _return(alarms, wp, 9)
        alarms.get_or_create(wp).acknowledge_alarm_by_id(wp, acked, "admin")
        if case == "all-returned":
            _return(alarms, wp, 2)
        elif case == "retripped":
            _trip(alarms, wp, 5)
    return store, alarms, nodes


@pytest.mark.parametrize("case", ["mixed", "all-returned", "retripped"])
def test_set_count_and_list_agree(case: str) -> None:
    """``len(set) == annunciated`` is the check the cloud runs against the heartbeat.

    The ids must also equal the fleet list's ``active`` view. Today ``active``
    and ``is_annunciated`` both mean "has not returned to normal"; the list's
    ``status_filter_matches`` says they may part once firmware reports
    severity. If they do, this test fails here, which is the place to decide
    what the cloud list should follow.
    """
    store, alarms, nodes = _fleet(case)
    node_registry = _node_registry(nodes)

    uuids = counted_alarm_uuids(store, alarms, node_registry)
    counts = get_alarm_counts(store, alarms, node_registry=node_registry)
    listed = get_alarms(store, alarms, None, params=_page(), status="active", node_registry=node_registry)

    assert len(uuids) == counts.annunciated
    assert uuids == sorted(a.id for a in listed.items)
    if case == "all-returned":
        assert uuids == []
    else:
        assert uuids, "the fleet has open alarms on in-scope devices"


class TestSiteAlarms:
    """The gateway's site alarms belong to no device and always count.

    They are in the counted set and count on their ``alarm_event`` lines, so the
    cloud lists and notifies them, and the gateway's own alarm list and counts
    show them at fleet scope, never under a device kind or role.
    """

    def test_a_site_alarm_counts_and_is_in_scope(self, site) -> None:
        from src.core.alarms.use_cases.alarm_domain import SITE_NODE_ID
        from src.core.alarms.use_cases.site_alarms import SiteAlarms

        store, alarms, nodes = site
        device_alarm = _trip(alarms, "node-1")
        SiteAlarms(alarms).hold("acme_site", {0: "Site held: no inputs"})
        (site_alarm,) = alarms.get_or_create(SITE_NODE_ID).active_alarms.values()
        node_registry = _node_registry(nodes)

        assert is_node_in_alarm_scope(store, node_registry, SITE_NODE_ID) is True
        assert counted_alarm_uuids(store, alarms, node_registry) == sorted([device_alarm, site_alarm.id])
        assert get_alarm_counts(store, alarms, node_registry=node_registry).annunciated == 2

    def test_a_site_alarm_is_in_the_gateway_alarm_list_and_counts(self, site) -> None:
        from src.core.alarms.use_cases.alarm_domain import SITE_NODE_ID
        from src.core.alarms.use_cases.site_alarms import SiteAlarms

        store, alarms, nodes = site
        _trip(alarms, "node-1")
        SiteAlarms(alarms).hold("acme_site", {0: "Site held: no inputs"})
        node_registry = _node_registry(nodes)

        listed = get_alarms(store, alarms, None, params=_page(), status="active", node_registry=node_registry)
        (site_row,) = [row for row in listed.items if row.node_id == SITE_NODE_ID]
        assert site_row.message == "Site held: no inputs"
        assert listed.total_count == 2
        assert get_alarm_counts(store, alarms, node_registry=node_registry).active_unacknowledged == 2

        own = get_alarms(store, alarms, None, params=_page(), node_id=SITE_NODE_ID, node_registry=node_registry)
        assert [row.node_id for row in own.items] == [SITE_NODE_ID]
        assert get_alarm_counts(store, alarms, node_id=SITE_NODE_ID).total == 1

    def test_a_site_alarm_is_under_no_device_kind_or_role(self, site) -> None:
        from src.core.alarms.use_cases.alarm_domain import SITE_NODE_ID
        from src.core.alarms.use_cases.site_alarms import SiteAlarms

        store, alarms, nodes = site
        SiteAlarms(alarms).hold("acme_site", {1: "Site held: acme"})
        node_registry = _node_registry(nodes)

        for filters in (
            {"kind_filters": {"env_sensor": True}},
            {"kind_filters": {"env_sensor": False}},
            {"role": "envsensor"},
            {"node_id": "node-1"},
        ):
            listed = get_alarms(store, alarms, None, params=_page(), node_registry=node_registry, **filters)
            assert all(row.node_id != SITE_NODE_ID for row in listed.items), filters
            assert get_alarm_counts(store, alarms, node_registry=node_registry, **filters).total == 0, filters

    def test_a_released_site_alarm_no_longer_counts(self, site) -> None:
        from src.core.alarms.use_cases.alarm_domain import SITE_NODE_ID
        from src.core.alarms.use_cases.site_alarms import SiteAlarms

        store, alarms, nodes = site
        site_alarms = SiteAlarms(alarms)
        site_alarms.hold("acme_site", {1: "Site held: acme"})
        site_alarms.hold("acme_site", {})

        assert counted_alarm_uuids(store, alarms, _node_registry(nodes)) == []
        manager = alarms.get_or_create(SITE_NODE_ID)
        assert manager.active_alarms == {}
        (archived,) = manager.alarm_history.get_all()
        assert archived["returned_to_normal"] is True
