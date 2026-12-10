# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for MeshService write methods."""

from unittest.mock import MagicMock

import pytest

from src.mesh.service import MeshService


@pytest.mark.unit
class TestGetNode:
    def test_returns_none_when_no_gateway(self) -> None:
        service = MeshService()
        assert service.get_node("AA:BB:CC:DD:EE:01") is None

    def test_returns_none_for_unknown_device(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        service._gateway.registered_nodes = {}
        assert service.get_node("AA:BB:CC:DD:EE:99") is None

    def test_returns_node(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        mock_node = MagicMock()
        service._gateway.registered_nodes = {"AA:BB:CC:DD:EE:01": mock_node}
        assert service.get_node("AA:BB:CC:DD:EE:01") is mock_node


@pytest.mark.unit
class TestSetDesiredProperty:
    def test_raises_when_device_not_found(self) -> None:
        from src.core.devices.exceptions.mesh_exceptions import MeshNodeNotFoundError

        service = MeshService()
        service._gateway = MagicMock()
        service._gateway.registered_nodes = {}

        with pytest.raises(MeshNodeNotFoundError):
            service.set_desired_property("AA:BB:CC:DD:EE:99", "envsns", "sample_interval", 0)

    def test_delegates_to_node(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        mock_node = MagicMock()
        mock_sync_state = MagicMock()
        mock_sync_state.to_dict.return_value = {"status": "PENDING", "desiredValue": 0}
        mock_node.set_desired_property.return_value = mock_sync_state
        service._gateway.registered_nodes = {"AA:BB:CC:DD:EE:01": mock_node}

        # tagctl is a set the framework compiles, whatever product loads it.
        result = service.set_desired_property("AA:BB:CC:DD:EE:01", "tagctl", "scan_en", 0)

        # MeshService.set_desired_property always forwards the
        # four source-attribution kwargs to TransportNodeProxy.set_desired_property
        # (defaults to None when the caller didn't specify them), plus the Undo
        # seed — None here because this caller has no store to read the
        # device's pre-write value from.
        mock_node.set_desired_property.assert_called_once_with(
            "tagctl",
            "scan_en",
            0,
            access=None,  # a compiled set: the sync manager reads its access from the registry
            source_kind=None,
            source_subsystem=None,
            source_actor=None,
            client_ip=None,
            auth_source=None,
            request_id=None,
            undo_value=None,
        )
        mock_sync_state.to_dict.assert_called_once()
        assert result == {"status": "PENDING", "desiredValue": 0}


@pytest.mark.unit
class TestRequestExpeditedPoll:
    def test_noop_when_no_gateway(self) -> None:
        service = MeshService()
        # Should not raise
        service.request_expedited_poll("AA:BB:CC:DD:EE:01")

    def test_delegates_to_gateway(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        service._gateway.registered_nodes = {"AA:BB:CC:DD:EE:01": MagicMock()}

        service.request_expedited_poll("AA:BB:CC:DD:EE:01")

        service._gateway.request_expedited_poll.assert_called_once_with("AA:BB:CC:DD:EE:01")


@pytest.mark.unit
class TestResetNodeStats:
    def test_returns_false_for_unknown(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        service._gateway.registered_nodes = {}
        assert service.reset_node_stats("AA:BB:CC:DD:EE:99") is False

    def test_resets_counters(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        mock_node = MagicMock()
        mock_node.poll_count = 42
        mock_node.response_count = 38
        mock_node.failed_polls = 4
        service._gateway.registered_nodes = {"AA:BB:CC:DD:EE:01": mock_node}

        result = service.reset_node_stats("AA:BB:CC:DD:EE:01")

        assert result is True
        assert mock_node.poll_count == 0
        assert mock_node.response_count == 0
        assert mock_node.failed_polls == 0


@pytest.mark.unit
class TestClearSyncStates:
    def test_noop_for_unknown(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        service._gateway.registered_nodes = {}
        # Should not raise
        service.clear_sync_states("AA:BB:CC:DD:EE:99")


@pytest.mark.unit
class TestClearAllSyncStates:
    def test_clears_every_registered_node(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        first, second = MagicMock(), MagicMock()
        service._gateway.registered_nodes = {
            "AA:BB:CC:DD:EE:01": first,
            "AA:BB:CC:DD:EE:02": second,
        }

        assert service.clear_all_sync_states() == 2
        first._sync_manager.clear_all_sync_states.assert_called_once_with()
        second._sync_manager.clear_all_sync_states.assert_called_once_with()

    def test_returns_zero_when_no_gateway(self) -> None:
        # Must not raise — the dev reset route can fire before MeshService.start().
        assert MeshService().clear_all_sync_states() == 0


@pytest.mark.unit
class TestSetNodeDetached:
    def test_noop_for_unknown(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        service._gateway.registered_nodes = {}
        # Must not raise — proxy may not be registered yet (e.g., toggle
        # fires before the node has rejoined the mesh after a restart).
        service.set_node_detached("AA:BB:CC:DD:EE:99", is_detached=True)

    def test_noop_when_no_gateway(self) -> None:
        service = MeshService()
        # Must not raise — toggle can fire before MeshService.start().
        service.set_node_detached("AA:BB:CC:DD:EE:01", is_detached=True)

    def test_sets_flag_on_registered_node(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        mock_node = MagicMock()
        mock_node.is_detached = False
        service._gateway.registered_nodes = {"AA:BB:CC:DD:EE:01": mock_node}

        service.set_node_detached("AA:BB:CC:DD:EE:01", is_detached=True)

        assert mock_node.is_detached is True

    def test_clears_flag_on_registered_node(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        mock_node = MagicMock()
        mock_node.is_detached = True
        service._gateway.registered_nodes = {"AA:BB:CC:DD:EE:01": mock_node}

        service.set_node_detached("AA:BB:CC:DD:EE:01", is_detached=False)

        assert mock_node.is_detached is False
