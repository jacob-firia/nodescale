# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for device action use cases."""

from unittest.mock import MagicMock

import pytest

from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.commands.device_actions import (
    identify_device,
    reset_all_mesh_stats,
    reset_mesh_stats,
)
from src.infrastructure.store.store import Store
from src.mesh import ConnectionStatus
from src.mesh.features_desc import NODE_SET


def _make_store_with_config(node_id: str = "node-1", device_id: str = "AA:BB") -> Store:
    """Create a Store pre-populated with a single NodeConfig."""
    store = Store()
    store.register(NodeConfig)
    config = NodeConfig(
        node_id=node_id,
        device_id=device_id,
        name="Test Device",
    )
    store.put(NodeConfig, node_id, config)
    return store


def _online_node() -> MagicMock:
    """Return a mock node with an explicit ONLINE status.

    Offline gating checks ``node.status == ConnectionStatus.ONLINE``; tests
    that expect the online write path must configure this explicitly because
    a bare MagicMock's ``.status`` attribute is another MagicMock that fails
    the equality comparison.
    """
    node = MagicMock()
    node.status = ConnectionStatus.ONLINE
    return node


# ── identify_device ─────────────────────────────────────────────────


@pytest.mark.unit
def test_identify_device_success() -> None:
    """Returns True when config exists and mesh service accepts the write."""
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )

    store = _make_store_with_config()
    mesh = MagicMock()
    mesh.get_node.return_value = _online_node()
    # set_single_property passes sync_state_dict to Pydantic — must be a dict.
    mesh.set_desired_property.return_value = {"sync_status": "pending"}

    result = identify_device(store, mesh, "node-1", active=True)

    assert result is True
    # set_single_property calls set_desired_property internally with the
    # typed source attribution (OPERATOR/IDENTIFY) threaded through.
    mesh.set_desired_property.assert_called_once_with(
        "AA:BB",
        NODE_SET,
        "do_id",
        True,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.IDENTIFY,
        source_actor=None,
        client_ip=None,
        auth_source=None,
        request_id=None,
        # No Undo seed: do_id is orchestration-owned, so its lifecycle belongs
        # to the identify handler rather than to an operator's undo.
        undo_value=None,
    )


@pytest.mark.unit
def test_identify_device_config_not_found() -> None:
    """Returns False when node config is missing from Store."""
    store = Store()
    store.register(NodeConfig)
    mesh = MagicMock()

    result = identify_device(store, mesh, "nonexistent")

    assert result is False
    mesh.set_desired_property.assert_not_called()


@pytest.mark.unit
def test_identify_device_node_not_connected() -> None:
    """Returns False when mesh node is absent (get_node returns None)."""
    store = _make_store_with_config()
    mesh = MagicMock()
    # set_single_property raises ApiError when get_node returns None.
    mesh.get_node.return_value = None

    result = identify_device(store, mesh, "node-1")

    assert result is False


@pytest.mark.unit
def test_identify_device_deactivate() -> None:
    """Passes active=False through the canonical write path."""
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )

    store = _make_store_with_config()
    mesh = MagicMock()
    mesh.get_node.return_value = _online_node()
    mesh.set_desired_property.return_value = {"sync_status": "pending"}

    result = identify_device(store, mesh, "node-1", active=False)

    assert result is True
    mesh.set_desired_property.assert_called_once_with(
        "AA:BB",
        NODE_SET,
        "do_id",
        False,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.IDENTIFY,
        source_actor=None,
        client_ip=None,
        auth_source=None,
        request_id=None,
        # No Undo seed: do_id is orchestration-owned, so its lifecycle belongs
        # to the identify handler rather than to an operator's undo.
        undo_value=None,
    )


# ── reset_mesh_stats ────────────────────────────────────────────────


@pytest.mark.unit
def test_reset_mesh_stats_delegates() -> None:
    """Delegates to mesh_service.reset_node_stats and returns its result."""
    mesh = MagicMock()
    mesh.reset_node_stats.return_value = True

    assert reset_mesh_stats(mesh, "AA:BB") is True
    mesh.reset_node_stats.assert_called_once_with("AA:BB")


@pytest.mark.unit
def test_reset_mesh_stats_returns_false() -> None:
    """Returns False when mesh_service.reset_node_stats returns False."""
    mesh = MagicMock()
    mesh.reset_node_stats.return_value = False

    assert reset_mesh_stats(mesh, "XX:YY") is False


# ── reset_all_mesh_stats ────────────────────────────────────────────


@pytest.mark.unit
def test_reset_all_mesh_stats_counts() -> None:
    """Counts resets and skips correctly across multiple nodes."""
    node_a = MagicMock()
    node_a.mac = "AA:AA"
    node_b = MagicMock()
    node_b.mac = "BB:BB"
    node_c = MagicMock()
    node_c.mac = "CC:CC"

    mesh = MagicMock()
    mesh.get_discovered_nodes.return_value = [node_a, node_b, node_c]
    # node_b fails to reset
    mesh.reset_node_stats.side_effect = [True, False, True]

    reset_count, skipped_count = reset_all_mesh_stats(mesh)

    assert reset_count == 2
    assert skipped_count == 1


@pytest.mark.unit
def test_reset_all_mesh_stats_empty() -> None:
    """Returns (0, 0) when no nodes are discovered."""
    mesh = MagicMock()
    mesh.get_discovered_nodes.return_value = []

    reset_count, skipped_count = reset_all_mesh_stats(mesh)

    assert reset_count == 0
    assert skipped_count == 0
