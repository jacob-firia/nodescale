# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the Command dataclass."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from src.core.devices.use_cases.commands.command import Command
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


def _make_command(**overrides: object) -> Command:
    defaults: dict[str, object] = {
        "command_id": uuid4(),
        "created_at": datetime(2026, 5, 12, 14, 0, 0, tzinfo=UTC),
        "finished_at": None,
        "kind": CommandKind.FLEET_SET_PROPERTIES,
        "source_kind": SourceKind.OPERATOR,
        "source_subsystem": SourceSubsystem.FLEET_WIZARD,
        "source_actor": "alice",
        "target_set": ("d1", "d2", "d3"),
        "parameters": {"tagctl": {"scan_en": 1}},
        "status": CommandStatus.PENDING,
        "cancellation_contract": CancellationContract.SOFT_TICK,
        "message": None,
    }
    defaults.update(overrides)
    return Command(**defaults)  # type: ignore[arg-type]


class TestCommand:
    def test_required_fields(self) -> None:
        c = _make_command()
        assert c.kind == CommandKind.FLEET_SET_PROPERTIES
        assert c.target_set == ("d1", "d2", "d3")
        assert c.parameters == {"tagctl": {"scan_en": 1}}

    def test_command_id_is_uuid(self) -> None:
        c = _make_command()
        assert isinstance(c.command_id, UUID)

    def test_frozen(self) -> None:
        c = _make_command()
        with pytest.raises((AttributeError, TypeError)):
            c.status = CommandStatus.COMPLETED  # type: ignore[misc]

    def test_target_set_is_tuple(self) -> None:
        # tuple, not list, so it's hashable and frozen-safe
        c = _make_command()
        assert isinstance(c.target_set, tuple)

    def test_single_target_command(self) -> None:
        c = _make_command(
            kind=CommandKind.SET_PROPERTY,
            target_set=("aa:bb:cc:dd:ee:ff",),
            parameters={"feature_set": "envsns", "property": "temp_high", "value": 45.0},
            cancellation_contract=CancellationContract.IMMEDIATE,
        )
        assert len(c.target_set) == 1

    def test_broadcast_command(self) -> None:
        # A fleet-wide broadcast the gateway starts names no targets
        c = _make_command(
            kind=CommandKind.MULTICAST_FOTA,
            source_kind=SourceKind.SYSTEM,
            source_subsystem=SourceSubsystem.MFOTA,
            source_actor=None,
            target_set=(),
            parameters={"image": "wp2-app"},
            cancellation_contract=CancellationContract.BROADCAST,
        )
        assert c.target_set == ()
        assert c.source_actor is None
