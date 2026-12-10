# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The device list and the device's own page agree on how many alarms are live.

A device whose alarms had all returned to normal showed "5 active alarms" in
the site map's device panel, and none on its own page. The panel and the site
list read ``activeAlarmCount`` from the device list, which added recovered
alarms to the count; the device page reads the alarm registry's
``annunciated`` count, which does not.

Both callbacks that feed the list are exercised: the one the route builds for
the from-scratch path, and the one the maintained read model uses. They must
read the registry identically, or the list's answer depends on which path
served it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.api.routers.node_routes_list import _make_alarm_counts_fn
from src.composition.read_models import read_alarm_counts as _read_alarm_counts
from src.core.alarms.entities.alarm_state import AlarmState
from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
from src.core.devices.aggregate.device_summary_service import DeviceSummaryService
from src.core.devices.node_domain import NodeRegistry
from src.core.devices.records import PropertySyncSnapshot
from src.core.devices.use_cases.queries.list_devices import ListDevicesQuery, list_devices
from src.infrastructure.store import NodeConfig, Store

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.use_cases.queries.list_devices import AlarmCounts

pytestmark = pytest.mark.unit

NODE_ID = "node-001"
MAC = "AA:BB:CC:DD:EE:01"


def _registry(*, recovered: int, live: int) -> AlarmRegistry:
    registry = AlarmRegistry()
    manager = registry.get_or_create(NODE_ID)
    for alarm_id in range(recovered + live):
        alarm = AlarmState(node_id=NODE_ID, alarm_id=alarm_id, causality="threshold", feature_set="envsns")
        alarm.returned_to_normal = alarm_id < recovered
        manager._add_active_alarm(alarm)
    return registry


def _store() -> Store:
    store = Store()
    store.register(NodeConfig)
    store.register(PropertySyncSnapshot)
    store.put(
        NodeConfig,
        NODE_ID,
        NodeConfig(node_id=NODE_ID, device_id=MAC, name="SA-59", is_detached=False),
    )
    return store


def _nodes() -> NodeRegistry:
    nodes = NodeRegistry()
    nodes.get_or_create(MAC).update_connectivity(
        status="online",
        poll_count=10,
        response_count=10,
        failed_polls=0,
        last_seen=1710000000.0,
        uri=None,
    )
    return nodes


def _route_callback(registry: AlarmRegistry) -> Callable[[str], AlarmCounts]:
    return _make_alarm_counts_fn(registry)


def _read_model_callback(registry: AlarmRegistry) -> Callable[[str], AlarmCounts]:
    return lambda node_id: _read_alarm_counts(registry, node_id)


CALLBACKS = pytest.mark.parametrize(
    "make_callback", [_route_callback, _read_model_callback], ids=["route", "read-model"]
)


@CALLBACKS
@pytest.mark.parametrize(("recovered", "live"), [(5, 0), (5, 1), (0, 2)])
def test_list_count_matches_the_device_page(
    make_callback: Callable[[AlarmRegistry], Callable[[str], AlarmCounts]], recovered: int, live: int
) -> None:
    registry = _registry(recovered=recovered, live=live)

    result = list_devices(
        _store(),
        ListDevicesQuery(),
        get_alarm_counts_fn=make_callback(registry),
        node_registry=_nodes(),
    )

    (row,) = result.items
    assert row.active_alarm_count == registry.get_alarm_counts(NODE_ID)["annunciated"] == live


@CALLBACKS
def test_maintained_summary_matches_the_device_page(
    make_callback: Callable[[AlarmRegistry], Callable[[str], AlarmCounts]],
) -> None:
    """The read model serves the list when it is up; it must give the same answer."""
    registry = _registry(recovered=5, live=1)
    service = DeviceSummaryService(
        store=_store(),
        node_registry=_nodes(),
        get_alarm_counts_fn=make_callback(registry),
        max_stale_seconds=None,
    )

    (row,) = service.all_summaries()
    assert row.active_alarm_count == registry.get_alarm_counts(NODE_ID)["annunciated"] == 1
    assert row.node_status == "alarm"
