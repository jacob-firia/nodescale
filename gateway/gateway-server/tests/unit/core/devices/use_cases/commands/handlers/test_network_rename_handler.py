# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for NetworkRenameHandler — a network rename as a command.

A rename runs as a NETWORK_RENAME command so it shows with the gateway's
other fleet jobs, and the command follows the rename to its end. The rename
service itself is tested on its own; here a fake stands in for it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Optional
from uuid import uuid4

import pytest

from src.core.devices.use_cases.commands.command import Command
from src.core.devices.use_cases.commands.handlers.network_rename_handler import NetworkRenameHandler
from src.core.observability.use_cases.event_kind import CancellationContract, CommandKind, CommandStatus
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.testing.command_status_port import RecordingCommandStatusPort

pytestmark = pytest.mark.unit


class _Rename:
    def __init__(self) -> None:
        self.launched: list[tuple[str, str, Optional[str]]] = []
        self.cancels: list[str] = []
        self.cancel_result = True
        self.listeners: list[Any] = []

    def launch_job(self, job_id: str, new_name: str, actor: Optional[str]) -> None:
        self.launched.append((job_id, new_name, actor))

    def request_cancel(self, job_id: str) -> bool:
        self.cancels.append(job_id)
        return self.cancel_result

    def add_end_listener(self, listener: Any) -> None:
        self.listeners.append(listener)

    def end(self, job_id: str, state: str) -> None:
        for listener in self.listeners:
            listener(job_id, state)


def _command() -> Command:
    return Command(
        command_id=uuid4(),
        created_at=datetime.now(tz=UTC),
        finished_at=None,
        kind=CommandKind.NETWORK_RENAME,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.WISUN_CARD,
        source_actor="admin",
        target_set=("aa", "bb"),
        parameters={"new_name": "Lab-Net-4", "old_name": "Lab-Net-3"},
        status=CommandStatus.PENDING,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )


def _handler() -> tuple[NetworkRenameHandler, _Rename, RecordingCommandStatusPort]:
    rename = _Rename()
    status = RecordingCommandStatusPort()
    return NetworkRenameHandler(service=rename, status_port=status), rename, status


def test_execute_launches_the_rename_as_the_command() -> None:
    handler, rename, status = _handler()
    cmd = _command()
    handle = handler.execute(cmd)
    assert rename.launched == [(str(cmd.command_id), "Lab-Net-4", "admin")]
    assert handle.command_id == cmd.command_id
    assert handle.initial_status == CommandStatus.IN_PROGRESS
    assert [t["new_status"] for t in status.transitions] == [CommandStatus.IN_PROGRESS]


@pytest.mark.parametrize("result", [True, False])
def test_cancel_asks_the_rename_to_cancel(result: bool) -> None:
    handler, rename, _ = _handler()
    cmd = _command()
    rename.cancel_result = result
    assert handler.cancel(cmd.command_id, actor="admin") is result
    assert rename.cancels == [str(cmd.command_id)]


@pytest.mark.parametrize(
    ("state", "status"),
    [
        ("done", CommandStatus.COMPLETED),
        ("rolled_back", CommandStatus.FAILED),
        ("rollback_failed", CommandStatus.FAILED),
        ("cancelled", CommandStatus.CANCELLED),
    ],
)
def test_the_command_ends_with_the_rename(state: str, status: CommandStatus) -> None:
    handler, rename, port = _handler()
    cmd = _command()
    handler.execute(cmd)
    rename.end(str(cmd.command_id), state)
    last = port.transitions[-1]
    assert (last["command_id"], last["new_status"]) == (cmd.command_id, status)
    assert last["finished_at"] is not None


def test_a_rename_resumed_after_a_restart_has_no_command_to_end() -> None:
    _, rename, port = _handler()
    rename.end("not-a-uuid", "cancelled")
    assert port.transitions == []
