# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for CommandRing.add_status_observer hook.

Observer fires once per status transition; never on same-status updates; observer
exceptions never propagate to the producer."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.core.devices.use_cases.commands.command import Command
from src.core.observability.use_cases.command_ring import CommandRing
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)

pytestmark = pytest.mark.unit


def _make_command(
    status: CommandStatus = CommandStatus.PENDING,
) -> Command:
    return Command(
        command_id=uuid4(),
        created_at=datetime.now(UTC),
        finished_at=None,
        kind=CommandKind.FLEET_SET_PROPERTIES,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.FLEET_WIZARD,
        source_actor="alice@example.com",
        target_set=("N-10",),
        parameters={},
        status=status,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )


def test_observer_fires_on_status_transition() -> None:
    ring = CommandRing(capacity=10)
    events: list = []
    ring.add_status_observer(lambda cmd, prev, new: events.append((cmd.command_id, prev, new)))

    cmd = _make_command(status=CommandStatus.PENDING)
    ring.append(cmd)
    ring.update_status(cmd.command_id, CommandStatus.IN_PROGRESS)
    ring.update_status(cmd.command_id, CommandStatus.COMPLETED)

    assert events == [
        (cmd.command_id, CommandStatus.PENDING, CommandStatus.IN_PROGRESS),
        (cmd.command_id, CommandStatus.IN_PROGRESS, CommandStatus.COMPLETED),
    ]


def test_observer_exception_does_not_break_ring() -> None:
    ring = CommandRing(capacity=10)

    def boom(*_: object) -> None:
        raise RuntimeError("boom")

    ring.add_status_observer(boom)
    cmd = _make_command()
    ring.append(cmd)
    ring.update_status(cmd.command_id, CommandStatus.COMPLETED)
    assert ring.get_by_id(cmd.command_id) is not None
    assert ring.get_by_id(cmd.command_id).status == CommandStatus.COMPLETED  # type: ignore[union-attr]


def test_no_event_when_status_unchanged() -> None:
    ring = CommandRing(capacity=10)
    events: list = []
    ring.add_status_observer(lambda *a: events.append(a))

    cmd = _make_command(status=CommandStatus.COMPLETED)
    ring.append(cmd)
    ring.update_status(cmd.command_id, CommandStatus.COMPLETED)  # no-op

    assert events == []
