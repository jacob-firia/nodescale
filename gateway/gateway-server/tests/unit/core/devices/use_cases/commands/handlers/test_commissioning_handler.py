# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for CommissioningHandler — CommandHandler wrapping BulkCommissioningService."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from src.core.commissioning.use_cases.schemas import JobStatus
from src.core.devices.use_cases.commands.command import Command
from src.core.devices.use_cases.commands.handlers.commissioning_handler import CommissioningHandler
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.testing.command_status_port import RecordingCommandStatusPort

pytestmark = pytest.mark.unit


def _make_command(
    *,
    target_set: tuple[str, ...] = ("node-1", "node-2"),
    parameters: dict | None = None,
) -> Command:
    return Command(
        command_id=uuid4(),
        created_at=datetime.now(tz=UTC),
        finished_at=None,
        kind=CommandKind.COMMISSION,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.COMMISSIONING_WIZARD,
        source_actor=None,
        target_set=target_set,
        parameters=parameters
        or {
            "install_params": {"ramp_rate": 5.0},
            "timeout_seconds": 900,
        },
        status=CommandStatus.PENDING,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )


def _make_handler(
    *, cancel_job_return: MagicMock | None = None
) -> tuple[CommissioningHandler, MagicMock, RecordingCommandStatusPort]:
    mock_service = MagicMock()
    mock_service.cancel_job.return_value = cancel_job_return
    status_port = RecordingCommandStatusPort()
    handler = CommissioningHandler(bulk_commissioning_service=mock_service, status_port=status_port)
    return handler, mock_service, status_port


class TestCommissioningHandlerExecute:
    def test_calls_service_create_with_unpacked_parameters(self) -> None:
        handler, mock_service, _ = _make_handler()
        cmd = _make_command(
            target_set=("node-1", "node-2"),
            parameters={"install_params": {"ramp_rate": 5.0}, "timeout_seconds": 900},
        )

        handler.execute(cmd)

        mock_service.create_install_params_job.assert_called_once()
        kwargs = mock_service.create_install_params_job.call_args.kwargs
        assert kwargs["node_ids"] == ["node-1", "node-2"]
        assert kwargs["install_params"] == {"ramp_rate": 5.0}
        assert kwargs["timeout_seconds"] == 900
        assert kwargs["job_id"] == cmd.command_id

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


class TestCommissioningHandlerCancel:
    def test_delegates_cancel_to_service_with_str_job_id(self) -> None:
        handler, mock_service, _ = _make_handler(cancel_job_return=MagicMock(status=JobStatus.CANCELLED))
        cmd_id = uuid4()

        handler.cancel(cmd_id)

        mock_service.cancel_job.assert_called_once_with(str(cmd_id))

    def test_returns_true_when_job_status_is_cancelled(self) -> None:
        handler, _, _ = _make_handler(cancel_job_return=MagicMock(status=JobStatus.CANCELLED))
        assert handler.cancel(uuid4()) is True

    def test_returns_false_when_job_not_found(self) -> None:
        handler, _, _ = _make_handler(cancel_job_return=None)
        assert handler.cancel(uuid4()) is False

    def test_returns_false_when_job_not_cancellable(self) -> None:
        handler, _, _ = _make_handler(cancel_job_return=MagicMock(status=JobStatus.COMPLETED))
        assert handler.cancel(uuid4()) is False
