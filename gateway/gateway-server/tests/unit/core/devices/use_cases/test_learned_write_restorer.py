# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Restoring a node's learned-set sync rows once a poll shows the node's learned sets."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

# The data model first: commands_domain and src.mesh import each other, and only this order works.
import src.mesh  # noqa: F401

# isort: split
from src.core.devices.records import NodeConfig, PropertySyncEntry, PropertySyncSnapshot
from src.core.devices.use_cases.commands.commands_domain import SyncStatus
from src.core.devices.use_cases.desired_persistence import record_desired
from src.core.devices.use_cases.handlers.property_sync_handler import make_property_sync_handler
from src.core.devices.use_cases.sync_state_seed import build_states, make_learned_write_restorer
from src.mesh import PropAccess
from src.mesh.features_desc import NODE_SET

DEVICE = "aa01"
NODE_ID = "node-aa01"


class _Store:
    def __init__(self, snapshot: PropertySyncSnapshot | None) -> None:
        self.config = SimpleNamespace(device_id=DEVICE, node_id=NODE_ID)
        self.snapshot = snapshot

    def query(self, cls: Any, pred: Any) -> list[Any]:
        assert cls is NodeConfig
        return [self.config] if pred(self.config) else []

    def get(self, cls: Any, key: str) -> Any:
        assert cls is PropertySyncSnapshot
        assert key == NODE_ID
        return self.snapshot


class _Mesh:
    def __init__(self) -> None:
        self.learned: dict[str, Any] = {}
        self.seeded: list[tuple[str, dict[str, Any]]] = []
        self.asked = 0

    def node_learned_sets(self, device_id: str) -> dict[str, Any]:
        self.asked += 1
        return self.learned

    def node_learned_hints(self, device_id: str) -> dict[str, Any]:
        return {}

    def seed_sync_states(self, device_id: str, states: dict[str, Any]) -> None:
        self.seeded.append((device_id, states))


def _climate_set() -> Any:
    props = {"temp_high": SimpleNamespace(access=PropAccess.RW_NV)}
    return SimpleNamespace(get_prop_by_name=props.get)


def _snapshot() -> PropertySyncSnapshot:
    return PropertySyncSnapshot(
        node_id=NODE_ID,
        entries={
            "climate": {"temp_high": PropertySyncEntry(desired=33.5, sync_status="pending", queued_at=100.0)},
            NODE_SET: {"ledA1": PropertySyncEntry(desired=1, sync_status="pending")},
        },
    )


NODE = SimpleNamespace(mac=DEVICE)


def test_the_boot_seed_leaves_a_learned_row_for_later() -> None:
    assert set(build_states(_snapshot())) == {NODE_SET}


def test_a_learned_row_is_built_from_the_nodes_learned_set() -> None:
    states = build_states(_snapshot(), {"climate": _climate_set()})
    assert set(states) == {"climate"}
    state = states["climate"]["temp_high"]
    assert (state.desired, state.sync_status, state.access, state.queued_at) == (
        33.5,
        SyncStatus.PENDING,
        PropAccess.RW_NV,
        100.0,
    )


def test_rows_wait_until_the_node_shows_its_learned_sets_then_are_seeded_once() -> None:
    mesh = _Mesh()
    restore = make_learned_write_restorer(_Store(_snapshot()), mesh)  # type: ignore[arg-type]
    restore(NODE, {})
    assert mesh.seeded == []

    mesh.learned = {"climate": _climate_set()}
    restore(NODE, {})
    assert [(d, set(s)) for d, s in mesh.seeded] == [(DEVICE, {"climate"})]

    restore(NODE, {})
    assert len(mesh.seeded) == 1


def test_a_node_with_nothing_learned_to_restore_is_settled_at_once() -> None:
    snapshot = PropertySyncSnapshot(
        node_id=NODE_ID, entries={NODE_SET: {"ledA1": PropertySyncEntry(desired=1, sync_status="pending")}}
    )
    mesh = _Mesh()
    restore = make_learned_write_restorer(_Store(snapshot), mesh)  # type: ignore[arg-type]
    restore(NODE, {})
    restore(NODE, {})
    assert mesh.asked == 0
    assert mesh.seeded == []


class _TableStore:
    """The sync table alone, as ``record_desired`` uses it."""

    def __init__(self) -> None:
        self.rows: dict[str, PropertySyncSnapshot] = {}

    def is_registered(self, cls: Any) -> bool:
        return cls is PropertySyncSnapshot

    def get(self, cls: Any, key: str) -> Any:
        return self.rows.get(key)

    def put(self, cls: Any, key: str, value: PropertySyncSnapshot, *, source: str) -> None:
        self.rows[key] = value


_WRITE = {"climate": {"temp_high": {"desired": 33.5, "syncStatus": "offline"}}}


def test_a_learned_write_is_recorded_with_the_nodes_learned_sets() -> None:
    store = _TableStore()
    assert record_desired(store, NODE_ID, _WRITE, learned={"climate": _climate_set()})  # type: ignore[arg-type]
    entry = store.rows[NODE_ID].entries["climate"]["temp_high"]
    assert (entry.desired, entry.sync_status) == (33.5, "offline")


def test_without_the_learned_sets_a_learned_write_is_not_recorded() -> None:
    store = _TableStore()
    assert not record_desired(store, NODE_ID, _WRITE)  # type: ignore[arg-type]
    assert store.rows == {}


class _PolledStore(_TableStore):
    """The sync table plus the one node config the handler looks up."""

    def __init__(self, stored: PropertySyncSnapshot) -> None:
        super().__init__()
        self.rows[NODE_ID] = stored
        self.config = SimpleNamespace(device_id=DEVICE, node_id=NODE_ID)

    def query(self, cls: Any, pred: Any) -> list[Any]:
        return [self.config] if pred(self.config) else []


def _poll_after_restart(learned: dict[str, Any]) -> PropertySyncEntry | None:
    store = _PolledStore(_polled_stored())
    node = SimpleNamespace(get_all_feature_data=lambda: {"climate": {"temp_high": 60.0}})
    handler = make_property_sync_handler(
        SimpleNamespace(get=lambda _d: node),  # type: ignore[arg-type]
        SimpleNamespace(get_existing_sync_manager=lambda _d: None),  # type: ignore[arg-type]
        lambda _d: learned,
    )
    handler(store, SimpleNamespace(device_id=DEVICE))  # type: ignore[arg-type]
    return store.rows[NODE_ID].entries.get("climate", {}).get("temp_high")


def _polled_stored() -> PropertySyncSnapshot:
    return PropertySyncSnapshot(
        node_id=NODE_ID,
        entries={"climate": {"temp_high": PropertySyncEntry(desired=33.5, reported=60.0, sync_status="pending")}},
    )


def test_a_poll_keeps_a_learned_target_and_records_its_reported_value() -> None:
    entry = _poll_after_restart({"climate": _climate_set()})
    assert entry is not None
    assert (entry.desired, entry.reported, entry.sync_status) == (33.5, 60.0, "pending")


def test_without_the_learned_sets_a_poll_drops_the_learned_row() -> None:
    assert _poll_after_restart({}) is None
