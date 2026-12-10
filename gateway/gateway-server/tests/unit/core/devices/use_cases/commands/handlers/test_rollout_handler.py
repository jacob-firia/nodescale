# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for RolloutHandler — CommandHandler wrapping RolloutCoordinator."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

from src.core.devices.use_cases.commands.command import Command
from src.core.devices.use_cases.commands.handlers.rollout_handler import RolloutHandler
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.testing.command_status_port import RecordingCommandStatusPort


def _make_command(
    *,
    target_set: tuple[str, ...] = ("node-001", "node-002"),
    parameters: dict | None = None,
) -> Command:
    return Command(
        command_id=uuid4(),
        created_at=datetime.now(tz=UTC),
        finished_at=None,
        kind=CommandKind.FIRMWARE_ROLLOUT,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.OTA_WIZARD,
        source_actor="alice",
        target_set=target_set,
        parameters=parameters
        or {
            "firmware_targets": {"main": "1.2.3"},
            "stage_percentages": [100],
            "auto_advance": True,
            "soak_min": 0,
            "auto_pause_threshold": None,
            "created_by": "alice",
        },
        status=CommandStatus.PENDING,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )


def _make_handler(*, cancel_return: bool = True) -> tuple[RolloutHandler, MagicMock, RecordingCommandStatusPort]:
    mock_coordinator = MagicMock()
    mock_coordinator.cancel_rollout_sync.return_value = cancel_return
    status_port = RecordingCommandStatusPort()
    handler = RolloutHandler(coordinator=mock_coordinator, status_port=status_port)
    return handler, mock_coordinator, status_port


class TestRolloutHandlerExecute:
    def test_calls_coordinator_start_rollout_with_unpacked_parameters(self) -> None:
        handler, mock_coordinator, _ = _make_handler()
        cmd = _make_command(target_set=("node-001", "node-002", "node-003"))

        handler.execute(cmd)

        mock_coordinator.start_rollout.assert_called_once()
        kwargs = mock_coordinator.start_rollout.call_args.kwargs
        assert kwargs["rollout_id"] == str(cmd.command_id)
        assert kwargs["node_ids"] == ["node-001", "node-002", "node-003"]
        assert kwargs["firmware_targets"] == {"main": "1.2.3"}
        assert kwargs["stage_percentages"] == [100]
        assert kwargs["auto_advance_stages"] is True
        assert kwargs["soak_time_minutes"] == 0
        assert kwargs["auto_pause_threshold"] is None

    def test_returns_handle_with_command_id_and_in_progress_status(self) -> None:
        handler, _, _ = _make_handler()
        cmd = _make_command()

        handle = handler.execute(cmd)

        assert handle.command_id == cmd.command_id
        assert handle.initial_status == CommandStatus.IN_PROGRESS

    def test_transitions_status_to_in_progress(self) -> None:
        handler, _, status_port = _make_handler()
        cmd = _make_command()

        handler.execute(cmd)

        assert len(status_port.transitions) == 1
        t = status_port.transitions[0]
        assert t["command_id"] == cmd.command_id
        assert t["new_status"] == CommandStatus.IN_PROGRESS


class TestRolloutHandlerCancel:
    def test_delegates_cancel_to_coordinator_with_str_rollout_id(self) -> None:
        handler, mock_coordinator, _ = _make_handler()
        cmd_id = uuid4()

        handler.cancel(cmd_id)

        mock_coordinator.cancel_rollout_sync.assert_called_once_with(str(cmd_id))

    def test_returns_true_when_coordinator_cancels(self) -> None:
        handler, _, _ = _make_handler(cancel_return=True)
        assert handler.cancel(uuid4()) is True

    def test_returns_false_when_coordinator_returns_false(self) -> None:
        handler, _, _ = _make_handler(cancel_return=False)
        assert handler.cancel(uuid4()) is False
