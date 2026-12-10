# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for PropertyJobHandler — the CommandHandler behind a fleet property write."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

from src.core.devices.use_cases.commands.command import Command
from src.core.devices.use_cases.commands.handlers.property_job_handler import PropertyJobHandler
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.mesh.features_desc import NODE_SET
from src.testing.command_status_port import RecordingCommandStatusPort


def _make_command(
    *,
    target_set: tuple[str, ...] = ("d1", "d2"),
    properties: dict | None = None,
) -> Command:
    return Command(
        command_id=uuid4(),
        created_at=datetime.now(tz=UTC),
        finished_at=None,
        kind=CommandKind.FLEET_SET_PROPERTIES,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.FLEET_WIZARD,
        source_actor="operator",
        target_set=target_set,
        parameters={"properties": properties or {NODE_SET: {"coprocAnt": 1}}},
        status=CommandStatus.PENDING,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )


def _make_handler(*, cancel_return: bool = True) -> tuple[PropertyJobHandler, MagicMock, RecordingCommandStatusPort]:
    mock_orchestrator = MagicMock()
    mock_orchestrator.cancel_bulk_job.return_value = cancel_return
    status_port = RecordingCommandStatusPort()
    handler = PropertyJobHandler(orchestrator=mock_orchestrator, status_port=status_port)
    return handler, mock_orchestrator, status_port


class TestPropertyJobHandlerExecute:
    def test_creates_a_property_job_from_the_command(self) -> None:
        handler, mock_orchestrator, _ = _make_handler()
        cmd = _make_command(target_set=("d1", "d2"), properties={"tagctl": {"scan_en": True}})

        handler.execute(cmd)

        mock_orchestrator.create_property_job.assert_called_once()
        kwargs = mock_orchestrator.create_property_job.call_args.kwargs
        assert kwargs["target_ids"] == ["d1", "d2"]
        assert kwargs["properties"] == {"tagctl": {"scan_en": True}}
        assert kwargs["command_id"] == cmd.command_id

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


class TestPropertyJobHandlerCancel:
    def test_delegates_cancel_to_orchestrator_with_str_job_id(self) -> None:
        handler, mock_orchestrator, _ = _make_handler()
        cmd_id = uuid4()

        handler.cancel(cmd_id)

        mock_orchestrator.cancel_bulk_job.assert_called_once_with(str(cmd_id))

    def test_returns_true_when_orchestrator_cancels(self) -> None:
        handler, _, _ = _make_handler(cancel_return=True)
        assert handler.cancel(uuid4()) is True

    def test_returns_false_when_orchestrator_returns_false(self) -> None:
        handler, _, _ = _make_handler(cancel_return=False)
        assert handler.cancel(uuid4()) is False
