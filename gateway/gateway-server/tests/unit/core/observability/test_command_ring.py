# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the CommandRing — in-memory ring buffer for Commands."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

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
    *,
    command_id: UUID | None = None,
    kind: CommandKind = CommandKind.FLEET_SET_PROPERTIES,
    source_kind: SourceKind = SourceKind.OPERATOR,
    source_subsystem: SourceSubsystem = SourceSubsystem.FLEET_WIZARD,
    source_actor: str | None = "alice",
    target_set: tuple[str, ...] = ("d1",),
    status: CommandStatus = CommandStatus.PENDING,
) -> Command:
    return Command(
        command_id=command_id or uuid4(),
        created_at=datetime.now(UTC),
        finished_at=None,
        kind=kind,
        source_kind=source_kind,
        source_subsystem=source_subsystem,
        source_actor=source_actor,
        target_set=target_set,
        parameters={},
        status=status,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )


class TestBasicOperations:
    def test_append_then_get_by_id(self) -> None:
        ring = CommandRing(capacity=10)
        cmd = _make_command()
        ring.append(cmd)
        assert ring.get_by_id(cmd.command_id) == cmd

    def test_get_by_id_returns_none_when_missing(self) -> None:
        ring = CommandRing(capacity=10)
        assert ring.get_by_id(uuid4()) is None


class TestUpdateStatus:
    def test_update_command_replaces_in_place(self) -> None:
        ring = CommandRing(capacity=10)
        cmd = _make_command(status=CommandStatus.PENDING)
        ring.append(cmd)
        # Build an updated version with same command_id
        updated = replace(cmd, status=CommandStatus.IN_PROGRESS)
        ring.update(updated)
        retrieved = ring.get_by_id(cmd.command_id)
        assert retrieved is not None
        assert retrieved.status == CommandStatus.IN_PROGRESS

    def test_update_missing_command_is_noop(self) -> None:
        ring = CommandRing(capacity=10)
        cmd = _make_command()
        # Don't append; updating should silently do nothing (returns False)
        result = ring.update(cmd)
        assert result is False


class TestQueries:
    def test_get_recent_newest_first(self) -> None:
        ring = CommandRing(capacity=10)
        cmds = [_make_command() for _ in range(3)]
        for c in cmds:
            ring.append(c)
        result = ring.get_recent()
        assert result[0].command_id == cmds[2].command_id
        assert result[2].command_id == cmds[0].command_id

    def test_filter_by_source_actor(self) -> None:
        ring = CommandRing(capacity=10)
        ring.append(_make_command(source_actor="carol"))
        ring.append(_make_command(source_actor="alice"))
        ring.append(_make_command(source_actor="carol"))
        result = ring.get_recent(actor="carol")
        assert len(result) == 2

    def test_filter_by_status(self) -> None:
        ring = CommandRing(capacity=10)
        ring.append(_make_command(status=CommandStatus.PENDING))
        ring.append(_make_command(status=CommandStatus.COMPLETED))
        result = ring.get_recent(statuses={CommandStatus.COMPLETED})
        assert len(result) == 1
        assert result[0].status == CommandStatus.COMPLETED

    def test_filter_by_kind(self) -> None:
        ring = CommandRing(capacity=10)
        ring.append(_make_command(kind=CommandKind.FLEET_SET_PROPERTIES))
        ring.append(_make_command(kind=CommandKind.FIRMWARE_ROLLOUT))
        result = ring.get_recent(kinds={CommandKind.FIRMWARE_ROLLOUT})
        assert len(result) == 1


class TestDeviceQuery:
    def test_get_for_device_finds_target_set_members(self) -> None:
        ring = CommandRing(capacity=10)
        ring.append(_make_command(target_set=("d1", "d2", "d3")))
        ring.append(_make_command(target_set=("d4",)))
        ring.append(_make_command(target_set=("d2",)))
        result = ring.get_for_device("d2")
        assert len(result) == 2


class TestCapacityOverflow:
    def test_oldest_evicted_when_full(self) -> None:
        ring = CommandRing(capacity=2)
        cmds = [_make_command() for _ in range(4)]
        for c in cmds:
            ring.append(c)
        result = ring.get_recent()
        assert len(result) == 2
        assert result[0].command_id == cmds[3].command_id
        assert result[1].command_id == cmds[2].command_id
