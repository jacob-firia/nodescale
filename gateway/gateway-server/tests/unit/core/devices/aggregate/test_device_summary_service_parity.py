# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The parity guard: the maintained summaries equal a from-scratch build.

The list endpoint reads ``DeviceSummaryService.all_summaries`` when the
service is there and builds with ``_build_all_summaries`` when it is not. That
is only safe if the two produce the same thing, so this file compares them directly — same store, same
registry, same alarm counts — rather than asserting on the service's own idea
of correctness.

The trigger tests are the other half. Parity after a change only holds if the
change reached the model, so each one mutates an input the way production does
and checks the row followed.
"""

from __future__ import annotations

import pytest

from src.core.devices.aggregate.device_summary_service import DeviceSummaryService
from src.core.devices.node_domain import NodeRegistry
from src.core.devices.records import NodeConfig, PropertySyncEntry, PropertySyncSnapshot
from src.core.devices.use_cases.queries.list_devices import AlarmCounts, _build_all_summaries
from src.infrastructure.store import Store
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _no_alarms(node_id: str) -> AlarmCounts:
    return AlarmCounts(0, 0, 0, 0)


def _make_store() -> Store:
    store = Store()
    store.register(NodeConfig)
    store.register(PropertySyncSnapshot)
    return store


def _add_device(
    store: Store,
    registry: NodeRegistry,
    *,
    index: int,
    online: bool = True,
) -> tuple[str, str]:
    """Stage one commissioned, polled device. Returns (node_id, mac)."""
    node_id = f"node-{index:03d}"
    mac = f"AA:BB:CC:DD:EE:{index:02X}"
    store.put(
        NodeConfig,
        node_id,
        NodeConfig(node_id=node_id, device_id=mac, name=f"Sensor {index}"),
    )
    node = registry.get_or_create(mac)
    node.update_connectivity(
        status="online" if online else "offline",
        poll_count=100,
        response_count=100 if online else 40,
        failed_polls=0 if online else 3,
        last_seen=1710000000.0 + index,
        uri=None,
    )
    node.merge_feature_data(NODE_SET, {"rssi": -60 - index})
    node.merge_feature_data("envsns", {})
    return node_id, mac


def _fleet(size: int) -> tuple[Store, NodeRegistry, list[tuple[str, str]]]:
    store = _make_store()
    registry = NodeRegistry()
    devices = [_add_device(store, registry, index=i, online=(i % 7 != 0)) for i in range(size)]
    return store, registry, devices


def _service(store: Store, registry: NodeRegistry, alarm_fn=_no_alarms) -> DeviceSummaryService:
    # The backstop is off here on purpose: these tests are about whether the
    # triggers work, and a timed sweep would mask a trigger that does not.
    return DeviceSummaryService(
        store=store,
        node_registry=registry,
        get_alarm_counts_fn=alarm_fn,
        max_stale_seconds=None,
    )


def _reference(store: Store, registry: NodeRegistry, alarm_fn=_no_alarms):  # type: ignore[no-untyped-def]
    return _build_all_summaries(store, alarm_fn, registry, None)


# ---------------------------------------------------------------------------
# Parity
# ---------------------------------------------------------------------------


def test_matches_a_from_scratch_build_on_first_read() -> None:
    store, registry, _ = _fleet(12)
    service = _service(store, registry)

    assert service.all_summaries() == _reference(store, registry)


def test_matches_at_fleet_scale() -> None:
    """600 devices, the fleet size the maintained summaries are sized for."""
    store, registry, _ = _fleet(600)
    service = _service(store, registry)

    maintained = service.all_summaries()

    assert len(maintained) == 600
    assert maintained == _reference(store, registry)


def test_a_second_read_still_matches() -> None:
    """The cached path, not just the build path."""
    store, registry, _ = _fleet(12)
    service = _service(store, registry)
    service.all_summaries()

    assert service.all_summaries() == _reference(store, registry)


# ---------------------------------------------------------------------------
# Triggers — each mutates one input the way production does
# ---------------------------------------------------------------------------


def test_a_poll_updating_feature_data_reaches_the_row() -> None:
    store, registry, devices = _fleet(5)
    _, mac = devices[2]
    service = _service(store, registry)
    service.all_summaries()

    registry.get_or_create(mac).merge_feature_data(NODE_SET, {"rssi": -95})
    service.mark_dirty(mac)

    assert service.all_summaries() == _reference(store, registry)


def test_a_refreshed_poll_reaches_the_row_and_leaves_the_read_nothing_to_build() -> None:
    """The poll path rebuilds its row on the write path, so a list read after a
    whole sweep of polls builds no summary at all."""
    from src.core.shared import read_path_meter

    store, registry, devices = _fleet(5)
    service = _service(store, registry)
    service.all_summaries()

    for _, mac in devices:
        registry.get_or_create(mac).merge_feature_data(NODE_SET, {"uptime": 7200})
        service.mark_dirty(mac)
        service.refresh(mac)
    with read_path_meter.METER.scope() as read:
        summaries = service.all_summaries()

    assert summaries == _reference(store, registry)
    assert read.get(read_path_meter.SUMMARY_BUILD, 0) == 0


def test_a_connectivity_flip_reaches_the_row_without_a_poll() -> None:
    """Offline is a state nothing polls in, so the flip must reach the row by itself."""
    store, registry, devices = _fleet(5)
    _, mac = devices[1]
    service = _service(store, registry)
    before = [s.online for s in service.all_summaries()]

    registry.get_or_create(mac).update_connectivity(
        status="offline",
        poll_count=110,
        response_count=100,
        failed_polls=5,
        last_seen=1710000001.0,
        uri=None,
    )
    service.mark_dirty(mac)

    after = [s.online for s in service.all_summaries()]
    assert before != after
    assert service.all_summaries() == _reference(store, registry)


def test_an_alarm_transition_reaches_the_row_by_node_id() -> None:
    """Alarms speak node ids; the poll path speaks MACs. Both must work."""
    store, registry, devices = _fleet(5)
    alarming, _ = devices[3]
    counts = {"alarming": False}

    def alarm_fn(node_id: str) -> AlarmCounts:
        if node_id == alarming and counts["alarming"]:
            return AlarmCounts(2, 0, 0, 2)
        return AlarmCounts(0, 0, 0, 0)

    service = _service(store, registry, alarm_fn)
    service.all_summaries()

    counts["alarming"] = True
    service.mark_dirty_by_node(alarming)

    summaries = {s.id: s for s in service.all_summaries()}
    assert summaries[alarming].active_alarm_count == 2
    assert service.all_summaries() == _reference(store, registry, alarm_fn)


def test_a_commissioning_write_reaches_the_row() -> None:
    store, registry, devices = _fleet(5)
    node_id, mac = devices[0]
    service = _service(store, registry)
    service.all_summaries()

    store.put(
        PropertySyncSnapshot,
        node_id,
        PropertySyncSnapshot(
            node_id,
            {NODE_SET: {"commissioned": PropertySyncEntry(reported=True, sync_status="synced")}},
        ),
    )
    service.mark_dirty(mac)

    assert service.all_summaries() == _reference(store, registry)


def test_a_rename_reaches_the_row() -> None:
    store, registry, devices = _fleet(5)
    node_id, mac = devices[4]
    service = _service(store, registry)
    service.all_summaries()

    store.put(
        NodeConfig,
        node_id,
        NodeConfig(node_id=node_id, device_id=mac, name="Renamed"),
    )
    service.mark_dirty(mac)

    names = {s.id: s.name for s in service.all_summaries()}
    assert names[node_id] == "Renamed"
    assert service.all_summaries() == _reference(store, registry)


def test_a_newly_commissioned_device_appears_with_no_trigger() -> None:
    """Nothing exists to mark a device that was not there to be marked."""
    store, registry, _ = _fleet(3)
    service = _service(store, registry)
    service.all_summaries()

    _add_device(store, registry, index=99)

    assert service.all_summaries() == _reference(store, registry)


def test_a_deleted_device_leaves_the_list() -> None:
    store, registry, devices = _fleet(4)
    node_id, mac = devices[1]
    service = _service(store, registry)
    service.all_summaries()

    store.delete(NodeConfig, node_id)
    service.evict(mac)

    assert service.all_summaries() == _reference(store, registry)


# ---------------------------------------------------------------------------
# The backstop, wired for real
# ---------------------------------------------------------------------------


def test_an_untriggered_change_is_corrected_by_the_sweep() -> None:
    """Live write-sync state has no event to subscribe to. This bounds it."""
    store, registry, devices = _fleet(3)
    node_id, _ = devices[0]
    service = DeviceSummaryService(
        store=store,
        node_registry=registry,
        get_alarm_counts_fn=_no_alarms,
        max_stale_seconds=0.0,  # every read sweeps — the bound taken to its limit
    )
    service.all_summaries()

    # Changed with nothing marking it.
    store.put(
        NodeConfig,
        node_id,
        NodeConfig(node_id=node_id, device_id=devices[0][1], name="Swept"),
    )

    names = {s.id: s.name for s in service.all_summaries()}
    assert names[node_id] == "Swept"


# ---------------------------------------------------------------------------
# Fleet version
# ---------------------------------------------------------------------------


def test_fleet_version_moves_only_when_the_fleet_does() -> None:
    store, registry, devices = _fleet(3)
    service = _service(store, registry)
    service.all_summaries()
    settled = service.fleet_version

    service.all_summaries()
    assert service.fleet_version == settled, "an unchanged fleet keeps its version"

    service.mark_dirty(devices[0][1])
    service.all_summaries()
    assert service.fleet_version == settled, "a rebuild that reproduces the row is no change"

    node = registry.get(devices[0][1])
    assert node is not None
    node.merge_feature_data(NODE_SET, {"uptime": 3600})
    service.mark_dirty(devices[0][1])
    service.all_summaries()
    assert service.fleet_version == settled + 1
