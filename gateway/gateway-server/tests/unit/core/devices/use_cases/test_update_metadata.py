# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for metadata write use cases."""

from unittest.mock import MagicMock

import pytest

from src.core.devices.exceptions import NodeNotFoundError
from src.core.devices.records import PropertySyncEntry, PropertySyncSnapshot
from src.core.devices.use_cases.commands.update_metadata import (
    toggle_detached,
    update_name,
)
from src.infrastructure.store import NodeConfig, Store
from src.mesh.features_desc import NODE_SET


def _make_store() -> Store:
    store = Store()
    store.register(NodeConfig)
    # Registered unconditionally at app startup; toggle_detached reads it on
    # re-attach to restore the operator's targets into live sync state.
    store.register(PropertySyncSnapshot)
    store.put(
        NodeConfig,
        "node-001",
        NodeConfig(
            node_id="node-001",
            device_id="AA:BB:CC:DD:EE:01",
            name="Device 1",
            is_detached=False,
        ),
    )
    return store


# --- update_name ---


@pytest.mark.unit
def test_update_name_writes_new_name() -> None:
    store = _make_store()
    result = update_name(store, "node-001", "Renamed Device")

    assert result.name == "Renamed Device"
    stored = store.get(NodeConfig, "node-001")
    assert stored is not None
    assert stored.name == "Renamed Device"


@pytest.mark.unit
def test_update_name_raises_404_for_unknown_node() -> None:
    store = _make_store()
    with pytest.raises(NodeNotFoundError):
        update_name(store, "node-999", "Nope")


# --- toggle_detached ---


@pytest.mark.unit
def test_toggle_detached_true_calls_clear_and_propagates_to_proxy() -> None:
    store = _make_store()
    mesh_service = MagicMock()

    result = toggle_detached(store, mesh_service, "node-001", is_detached=True)

    assert result.is_detached is True
    mesh_service.clear_sync_states.assert_called_once_with("AA:BB:CC:DD:EE:01")
    mesh_service.set_node_detached.assert_called_once_with("AA:BB:CC:DD:EE:01", is_detached=True)
    stored = store.get(NodeConfig, "node-001")
    assert stored is not None
    assert stored.is_detached is True


@pytest.mark.unit
def test_toggle_detached_false_skips_clear_but_propagates_to_proxy() -> None:
    """Re-attach must propagate is_detached=False to the proxy too —
    otherwise toggling off leaves the proxy stuck in detached mode."""
    store = _make_store()
    mesh_service = MagicMock()

    result = toggle_detached(store, mesh_service, "node-001", is_detached=False)

    assert result.is_detached is False
    mesh_service.clear_sync_states.assert_not_called()
    mesh_service.set_node_detached.assert_called_once_with("AA:BB:CC:DD:EE:01", is_detached=False)


@pytest.mark.unit
def test_toggle_detached_raises_404_for_unknown_node() -> None:
    store = _make_store()
    mesh_service = MagicMock()
    with pytest.raises(NodeNotFoundError):
        toggle_detached(store, mesh_service, "node-999", is_detached=True)
    mesh_service.clear_sync_states.assert_not_called()
    mesh_service.set_node_detached.assert_not_called()


@pytest.mark.unit
def test_reattaching_restores_the_stored_targets_into_live_state() -> None:
    """Re-attach must put the operator's targets back before the next poll.

    Detaching empties live sync state and leaves the durable targets standing,
    so the map keeps showing what the operator asked for. The first poll after
    re-attach runs NV auto-capture again, and auto-capture only skips a
    property that is already tracked live — nothing there consults the table.
    Without this restore it captures the device's own reported value as the
    target, and the operator's position is replaced by the GPS reading one
    poll after coming back.
    """
    store = _make_store()
    store.put(
        PropertySyncSnapshot,
        "node-001",
        PropertySyncSnapshot(
            node_id="node-001",
            entries={NODE_SET: {"lat": PropertySyncEntry(desired=345_000_000, reported=1, sync_status="synced")}},
        ),
    )
    mesh_service = MagicMock()

    toggle_detached(store, mesh_service, "node-001", is_detached=False)

    mesh_service.seed_sync_states.assert_called_once()
    device_id, states = mesh_service.seed_sync_states.call_args.args
    assert device_id == "AA:BB:CC:DD:EE:01"
    assert states[NODE_SET]["lat"].desired == 345_000_000


@pytest.mark.unit
def test_detaching_leaves_the_stored_targets_alone() -> None:
    """Detach cancels delivery, not intent.

    Enforcement is gated on the ``is_detached`` flag rather than on live state
    being empty, so nothing is pushed to a detached node either way. Keeping
    the targets means the map still shows what the operator asked for while a
    device is detached, and re-attaching resumes that intent instead of
    adopting whatever the device reported in the meantime.
    """
    store = _make_store()
    snapshot = PropertySyncSnapshot(
        node_id="node-001",
        entries={NODE_SET: {"lat": PropertySyncEntry(desired=345_000_000)}},
    )
    store.put(PropertySyncSnapshot, "node-001", snapshot)
    mesh_service = MagicMock()

    toggle_detached(store, mesh_service, "node-001", is_detached=True)

    assert store.get(PropertySyncSnapshot, "node-001") == snapshot
    mesh_service.seed_sync_states.assert_not_called()
