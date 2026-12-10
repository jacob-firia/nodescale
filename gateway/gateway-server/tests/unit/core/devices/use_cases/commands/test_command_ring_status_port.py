# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for CommandRingStatusPort — terminal-status guard."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.core.devices.use_cases.commands.command_ring_status_port import CommandRingStatusPort
from src.core.observability.use_cases.command_ring import CommandRing
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
)

pytestmark = pytest.mark.unit


def _make_command(status: CommandStatus = CommandStatus.PENDING):  # type: ignore[return]
    from src.core.devices.use_cases.commands.command import Command
    from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem

    finished = datetime.now(tz=UTC) if status in CommandStatus.terminal_set() else None
    return Command(
        command_id=uuid4(),
        created_at=datetime.now(tz=UTC),
        finished_at=finished,
        kind=CommandKind.FLEET_SET_PROPERTIES,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.FLEET_WIZARD,
        source_actor="test",
        target_set=("NODE_A",),
        parameters={},
        status=status,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )


class TestCommandRingStatusPort:
    def test_transition_succeeds_for_non_terminal_command(self) -> None:
        ring = CommandRing(capacity=10)
        cmd = _make_command(CommandStatus.PENDING)
        ring.append(cmd)
        port = CommandRingStatusPort(ring)

        ok = port.transition(command_id=cmd.command_id, new_status=CommandStatus.IN_PROGRESS)

        assert ok is True
        stored = ring.get_by_id(cmd.command_id)
        assert stored is not None
        assert stored.status == CommandStatus.IN_PROGRESS

    def test_transition_rejects_change_from_terminal_completed(self) -> None:
        ring = CommandRing(capacity=10)
        cmd = _make_command(CommandStatus.COMPLETED)
        ring.append(cmd)
        port = CommandRingStatusPort(ring)

        ok = port.transition(command_id=cmd.command_id, new_status=CommandStatus.IN_PROGRESS)

        assert ok is False
        stored = ring.get_by_id(cmd.command_id)
        assert stored is not None
        assert stored.status == CommandStatus.COMPLETED  # unchanged

    def test_transition_rejects_change_from_terminal_failed(self) -> None:
        ring = CommandRing(capacity=10)
        cmd = _make_command(CommandStatus.FAILED)
        ring.append(cmd)
        port = CommandRingStatusPort(ring)

        ok = port.transition(command_id=cmd.command_id, new_status=CommandStatus.IN_PROGRESS)

        assert ok is False
        stored = ring.get_by_id(cmd.command_id)
        assert stored is not None
        assert stored.status == CommandStatus.FAILED

    def test_transition_rejects_change_from_terminal_cancelled(self) -> None:
        ring = CommandRing(capacity=10)
        cmd = _make_command(CommandStatus.CANCELLED)
        ring.append(cmd)
        port = CommandRingStatusPort(ring)

        ok = port.transition(command_id=cmd.command_id, new_status=CommandStatus.COMPLETED)

        assert ok is False

    def test_transition_returns_false_when_command_not_found(self) -> None:
        ring = CommandRing(capacity=10)
        port = CommandRingStatusPort(ring)

        ok = port.transition(command_id=uuid4(), new_status=CommandStatus.IN_PROGRESS)

        assert ok is False

    def test_terminal_guard_logs_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        ring = CommandRing(capacity=10)
        cmd = _make_command(CommandStatus.COMPLETED)
        ring.append(cmd)
        port = CommandRingStatusPort(ring)

        port.transition(command_id=cmd.command_id, new_status=CommandStatus.IN_PROGRESS)

        assert "Refusing" in caplog.text or "terminal" in caplog.text.lower()
