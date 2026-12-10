# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Verify the lifespan registers a NodeConfig observer."""

from __future__ import annotations

from src.core.devices.composition import _make_node_persisted_observer
from src.core.devices.records import NodeConfig
from src.core.shared.bulk_jobs.event_log import EventLog
from src.infrastructure.store.store import Store


def test_node_persisted_observer_records_event() -> None:
    """The observer factory records node_persisted on put with source."""
    store = Store()
    store.register(NodeConfig, persistent=False)
    event_log = EventLog(max_events=10)
    observer = _make_node_persisted_observer(event_log)
    store.register_observer(NodeConfig, observer)

    config = NodeConfig(
        node_id="node-mac1",
        device_id="mac1",
        name="N-1",
    )
    store.put(NodeConfig, "node-mac1", config, source="auto_commission")

    events = event_log.get_all_events()
    assert len(events) == 1
    assert events[0].event_type == "node_persisted"
    assert events[0].details == {
        "node_id": "node-mac1",
        "device_id": "mac1",
        "source": "auto_commission",
    }


def test_node_deleted_observer_records_event() -> None:
    store = Store()
    store.register(NodeConfig, persistent=False)
    event_log = EventLog(max_events=10)
    observer = _make_node_persisted_observer(event_log)
    store.register_observer(NodeConfig, observer)

    config = NodeConfig(
        node_id="node-mac1",
        device_id="mac1",
        name="N-1",
    )
    store.put(NodeConfig, "node-mac1", config)
    store.delete(NodeConfig, "node-mac1", source="manual_decommission")

    events = event_log.get_all_events()
    assert len(events) == 2
    assert events[1].event_type == "node_deleted"
    assert events[1].details == {
        "node_id": "node-mac1",
        "source": "manual_decommission",
    }


def test_hydration_writes_skipped() -> None:
    store = Store()
    store.register(NodeConfig, persistent=False)
    event_log = EventLog(max_events=10)
    observer = _make_node_persisted_observer(event_log)
    store.register_observer(NodeConfig, observer)

    config = NodeConfig(
        node_id="node-mac1",
        device_id="mac1",
        name="N-1",
    )
    store.put(NodeConfig, "node-mac1", config, source="hydration")

    assert event_log.get_all_events() == []
