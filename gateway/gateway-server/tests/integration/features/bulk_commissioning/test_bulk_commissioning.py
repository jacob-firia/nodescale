# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Test bulk commissioning service marks nodes as commissioned.

Commissioning goes through ``set_commissioned`` — the one audited path — so
these tests assert on what that guarantees: the record moves, the device is
told, and an audit row names whoever asked for the job, so a fleet
commissioning always leaves a trace of who ran it.
"""

from typing import Any
from unittest.mock import MagicMock, Mock, patch

import pytest

from src.core.commissioning.use_cases.schemas import TaskStatus
from src.core.commissioning.use_cases.services.bulk_commissioning_service import BulkCommissioningService
from src.core.devices.records import NodeConfig
from src.core.devices.schemas.commands_responses import SetDevicePropertiesResponse
from src.mesh import ConnectionStatus
from src.mesh.features_desc import NODE_SET

# The feature set a pack names for install parameters (PackRegistration.install_feature_set).
_INSTALL_SET = "inst"

# Patched where set_commissioned resolves it, not where it is defined.
_DEVICE_WRITE = "src.core.devices.use_cases.commands.set_commissioned.set_device_properties"


def _queued() -> SetDevicePropertiesResponse:
    return SetDevicePropertiesResponse(
        status="queued",
        applied_properties={NODE_SET: {"commissioned": True}},
        failed_properties={},
    )


def _make_config(node_id: str = "node-001", device_id: str = "AA:BB:CC:DD:EE:01") -> NodeConfig:
    """Create a NodeConfig for testing."""
    return NodeConfig(
        node_id=node_id,
        device_id=device_id,
        name=node_id,
    )


@pytest.fixture
def mock_store() -> Any:
    """Create mock Store."""
    store = Mock()
    store.get = MagicMock()
    store.put = MagicMock()
    return store


@pytest.fixture
def mock_mesh_service() -> Any:
    """Create mock MeshService."""
    service = Mock()
    service.get_node = MagicMock()
    service.request_expedited_poll = MagicMock()
    return service


@pytest.fixture
def mock_audit_log() -> Any:
    """Create mock audit log repository."""
    return MagicMock()


@pytest.fixture
def commissioned_hook() -> Any:
    """A pack's commissioned hook (``PackServices.on_device_commissioned``)."""
    return MagicMock()


@pytest.fixture
def bulk_commissioning_service(
    mock_store: Any, mock_mesh_service: Any, mock_audit_log: Any, commissioned_hook: Any
) -> Any:
    """Create bulk commissioning service instance."""
    return BulkCommissioningService(
        mock_store,
        mock_mesh_service,
        MagicMock(),
        audit_log_repo=mock_audit_log,
        on_commissioned=[commissioned_hook],
        install_feature_set=_INSTALL_SET,
    )


class TestStart:
    def test_start_runs_the_loop_through_the_spawner_it_was_given(
        self, mock_store: Any, mock_mesh_service: Any
    ) -> None:
        spawner = MagicMock()
        service = BulkCommissioningService(mock_store, mock_mesh_service, spawner)
        service.start()
        service.start()  # a second start while running spawns nothing more
        spawner.spawn.assert_called_once()
        coro = spawner.spawn.call_args.args[0]
        assert spawner.spawn.call_args.kwargs == {"name": "bulk-commissioning"}
        coro.close()


class TestMarkNodeCommissioned:
    """Test _mark_node_commissioned functionality."""

    def test_marks_node_in_store(self, bulk_commissioning_service: Any, mock_store: Any) -> None:
        """The record moves, stamped with who and when."""
        mock_store.get.return_value = _make_config("node-001")

        with patch(_DEVICE_WRITE, return_value=_queued()):
            bulk_commissioning_service._mark_node_commissioned("node-001", actor="operator@example.com")

        mock_store.put.assert_called_once()
        _, _, updated_config = mock_store.put.call_args[0]
        assert updated_config.commissioned_by == "operator@example.com"
        assert updated_config.commissioned_at is not None

    def test_writes_an_audit_row_naming_the_actor(
        self, bulk_commissioning_service: Any, mock_store: Any, mock_audit_log: Any
    ) -> None:
        """A bulk commissioning leaves an audit row naming the person who ran it.

        Without it the only record of a fleet-wide commissioning would be the
        job state in memory — gone on the next restart, and never naming a person.
        """
        mock_store.get.return_value = _make_config("node-001")

        with patch(_DEVICE_WRITE, return_value=_queued()):
            bulk_commissioning_service._mark_node_commissioned("node-001", actor="operator@example.com")

        mock_audit_log.write.assert_called_once()
        kwargs = mock_audit_log.write.call_args.kwargs
        assert kwargs["action"] == "commission_node"
        assert kwargs["target"] == "node-001"
        assert kwargs["user"] == "operator@example.com"

    def test_tells_the_device_it_is_commissioned(self, bulk_commissioning_service: Any, mock_store: Any) -> None:
        """The flag is device state now, not gateway-only bookkeeping."""
        mock_store.get.return_value = _make_config("node-001")

        with patch(_DEVICE_WRITE, return_value=_queued()) as write:
            bulk_commissioning_service._mark_node_commissioned(
                "node-001", actor="operator@example.com", request_id="cmd:BULK-1"
            )

        assert write.call_args.args[3] == {NODE_SET: {"commissioned": True}}
        assert write.call_args.kwargs["request_id"] == "cmd:BULK-1"

    def test_tells_the_packs_the_device_is_commissioned(
        self, bulk_commissioning_service: Any, mock_store: Any, commissioned_hook: Any
    ) -> None:
        """Each pack's commissioned hook hears the node and when it went into service."""
        mock_store.get.return_value = _make_config("node-001")

        with patch(_DEVICE_WRITE, return_value=_queued()):
            bulk_commissioning_service._mark_node_commissioned("node-001", actor="operator@example.com")

        commissioned_hook.assert_called_once()
        node_id, commissioned_at = commissioned_hook.call_args.args
        assert node_id == "node-001"
        assert commissioned_at is not None

    def test_a_failing_hook_leaves_the_device_commissioned(
        self, bulk_commissioning_service: Any, mock_store: Any, commissioned_hook: Any, caplog: Any
    ) -> None:
        """A pack's follow-up failing is logged; the device is in service either way."""
        mock_store.get.return_value = _make_config("node-001")
        commissioned_hook.side_effect = RuntimeError("pack down")

        with patch(_DEVICE_WRITE, return_value=_queued()):
            bulk_commissioning_service._mark_node_commissioned("node-001", actor="operator@example.com")

        _, _, updated_config = mock_store.put.call_args[0]
        assert updated_config.commissioned_at is not None
        assert "commissioned hook" in caplog.text

    def test_handles_node_not_found(
        self, bulk_commissioning_service: Any, mock_store: Any, commissioned_hook: Any, caplog: Any
    ) -> None:
        """An unknown node is logged, not raised.

        The task's install properties are already queued by this point, so
        failing the whole task over the bookkeeping half would leave a
        configured device that no longer reads as commissioned.
        """
        mock_store.get.return_value = None

        with patch(_DEVICE_WRITE, return_value=_queued()):
            bulk_commissioning_service._mark_node_commissioned("WP-MISSING", actor="operator@example.com")

        mock_store.put.assert_not_called()
        commissioned_hook.assert_not_called()
        assert "Failed to mark" in caplog.text

    def test_a_failed_write_tells_no_pack(
        self, bulk_commissioning_service: Any, mock_store: Any, commissioned_hook: Any, caplog: Any
    ) -> None:
        """A device the write never put in service is not reported as commissioned."""
        mock_store.get.side_effect = Exception("Database error")

        bulk_commissioning_service._mark_node_commissioned("node-001", actor="operator@example.com")

        commissioned_hook.assert_not_called()
        assert "Failed to mark" in caplog.text


class TestBulkCommissioningTaskCompletion:
    """Test that bulk commissioning tasks mark nodes as commissioned on success."""

    @pytest.mark.asyncio
    async def test_successful_task_marks_node_commissioned(
        self,
        bulk_commissioning_service: Any,
        mock_store: Any,
        mock_mesh_service: Any,
        mock_audit_log: Any,
    ) -> None:
        """Should mark node as commissioned when task completes successfully."""
        # Setup
        job = bulk_commissioning_service.create_install_params_job(
            node_ids=["node-001"],
            install_params={"mountOffset": 5.0},
            actor="operator@example.com",
        )
        task = job.tasks[0]

        # Mock Store has a config for this node
        config = _make_config("node-001")
        mock_store.get.return_value = config

        # Mock node is online
        mock_node = Mock()
        mock_node.status = ConnectionStatus.ONLINE
        mock_mesh_service.get_node.return_value = mock_node

        # Mock set_device_properties to return success — both the install
        # params write the service makes directly, and the commissioned-flag
        # write it makes through set_commissioned.
        with (
            patch(
                "src.core.commissioning.use_cases.services.bulk_commissioning_service.set_device_properties",
                return_value=_queued(),
            ) as install_write,
            patch(_DEVICE_WRITE, return_value=_queued()),
        ):
            # Execute
            await bulk_commissioning_service._execute_task(job, task)

        # Verify
        assert task.status == TaskStatus.COMPLETED
        # The install parameters are written to the set the pack named.
        assert install_write.call_args.args[3] == {_INSTALL_SET: {"mountOffset": 5.0}}
        _, _, updated_config = mock_store.put.call_args[0]
        assert updated_config.commissioned_at is not None
        # The job's actor reaches the audit row, so the fleet commissioning is
        # attributable to whoever asked for it.
        assert mock_audit_log.write.call_args.kwargs["user"] == "operator@example.com"

    @pytest.mark.asyncio
    async def test_failed_task_does_not_mark_node_commissioned(
        self,
        bulk_commissioning_service: Any,
        mock_store: Any,
        mock_mesh_service: Any,
        mock_audit_log: Any,
    ) -> None:
        """Should NOT mark node as commissioned when task fails."""
        # Setup
        job = bulk_commissioning_service.create_install_params_job(
            node_ids=["node-001"],
            install_params={"mountOffset": 5.0},
        )
        task = job.tasks[0]

        # Mock Store has a config but node is offline
        config = _make_config("node-001")
        mock_store.get.return_value = config

        mock_node = Mock()
        mock_node.status = ConnectionStatus.OFFLINE
        mock_mesh_service.get_node.return_value = mock_node

        # Execute
        await bulk_commissioning_service._execute_task(job, task)

        # Verify
        assert task.status == TaskStatus.FAILED
        mock_store.put.assert_not_called()  # Should not move the record
        mock_audit_log.write.assert_not_called()  # ...nor claim it was commissioned

    @pytest.mark.asyncio
    async def test_without_an_install_set_the_task_fails_and_says_why(
        self, mock_store: Any, mock_mesh_service: Any, mock_audit_log: Any
    ) -> None:
        """A product whose packs name no install set refuses the job's tasks rather than guess a set."""
        service = BulkCommissioningService(mock_store, mock_mesh_service, MagicMock(), audit_log_repo=mock_audit_log)
        job = service.create_install_params_job(node_ids=["node-001"], install_params={"mountOffset": 5.0})
        task = job.tasks[0]

        await service._execute_task(job, task)

        assert task.status == TaskStatus.FAILED
        assert "feature set" in (task.error_message or "")
        mock_store.put.assert_not_called()
