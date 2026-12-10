# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One pass over the configs answers every device's lookup, as each scan did.

A fleet build that looks each device's config up by MAC scans every config per
device. The index builds the same answers in one pass, and must keep the scan's
tie-break: when two configs claim one MAC (a device moved to a new node id
before the old record was removed), the scan returns the first in store order.
"""

from __future__ import annotations

import pytest

from src.core.devices.aggregate.device_summary_service import DeviceSummaryService
from src.core.devices.node_queries import configs_by_device_id, get_config_by_device_id
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.queries.list_devices import AlarmCounts
from src.infrastructure.store.store import Store

pytestmark = pytest.mark.unit

MAC_A = "AA:AA:AA:AA:AA:AA:AA:01"
MAC_B = "BB:BB:BB:BB:BB:BB:BB:02"
MAC_C = "CC:CC:CC:CC:CC:CC:CC:03"


def _store(*configs: NodeConfig) -> Store:
    store = Store()
    store.register(NodeConfig, persistent=False)
    for config in configs:
        store.put(NodeConfig, config.node_id, config)
    return store


_FLEET = (
    NodeConfig(node_id="N-1", device_id=MAC_A, name="Row 1"),
    NodeConfig(node_id="N-2", device_id=MAC_B, name="Row 2"),
    NodeConfig(node_id="N-9", device_id=MAC_A, name="Row 1, moved"),
    NodeConfig(node_id="node-0", device_id=MAC_C, name="Row 0"),
)


def test_the_index_answers_every_mac_as_the_scan_does() -> None:
    store = _store(*_FLEET)

    index = configs_by_device_id(store)

    for mac in (MAC_A, MAC_B, MAC_C, "unknown"):
        assert index.get(mac) is get_config_by_device_id(store, mac)
    assert index[MAC_A].name == "Row 1"


def test_summaries_resolve_each_device_as_the_scan_does() -> None:
    store = _store(*_FLEET)
    service = DeviceSummaryService(
        store=store,
        node_registry=_NoNodes(),  # type: ignore[arg-type]
        get_alarm_counts_fn=lambda _wid: AlarmCounts(0, 0, 0, 0),
    )

    names = {summary.id: summary.name for summary in service.all_summaries()}

    assert names == {"N-1": "Row 1", "N-2": "Row 2", "node-0": "Row 0"}


def test_a_summary_rebuilt_after_a_rename_reads_the_new_name() -> None:
    store = _store(*_FLEET)
    service = DeviceSummaryService(
        store=store,
        node_registry=_NoNodes(),  # type: ignore[arg-type]
        get_alarm_counts_fn=lambda _wid: AlarmCounts(0, 0, 0, 0),
    )
    service.all_summaries()

    store.put(NodeConfig, "N-2", NodeConfig(node_id="N-2", device_id=MAC_B, name="Row 2b"))
    service.mark_dirty(MAC_B)

    names = {summary.id: summary.name for summary in service.all_summaries()}
    assert names["N-2"] == "Row 2b"


class _NoNodes:
    def get(self, _mac: str) -> None:
        return None
