# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.core.devices.use_cases.commands.command_handle import CancelResult, CommandHandle
from src.core.observability.use_cases.event_kind import CancellationContract, CommandStatus


def test_command_handle_is_frozen() -> None:
    handle = CommandHandle(
        command_id=uuid4(),
        initial_status=CommandStatus.IN_PROGRESS,
        accepted_at=datetime.now(tz=UTC),
    )
    with pytest.raises((AttributeError, TypeError)):
        handle.initial_status = CommandStatus.COMPLETED  # type: ignore[misc]


def test_cancel_result_is_frozen() -> None:
    result = CancelResult(
        cancelled=True,
        contract=CancellationContract.SOFT_TICK,
        message=None,
    )
    with pytest.raises((AttributeError, TypeError)):
        result.cancelled = False  # type: ignore[misc]


def test_cancel_result_message_defaults_to_none() -> None:
    result = CancelResult(
        cancelled=True,
        contract=CancellationContract.IMMEDIATE,
    )
    assert result.message is None


def test_command_handle_has_slots() -> None:
    """slots=True keeps memory overhead minimal at ring scale."""
    handle = CommandHandle(
        command_id=uuid4(),
        initial_status=CommandStatus.IN_PROGRESS,
        accepted_at=datetime.now(tz=UTC),
    )
    assert not hasattr(handle, "__dict__")


def test_cancel_result_has_slots() -> None:
    result = CancelResult(cancelled=False, contract=CancellationContract.NONE)
    assert not hasattr(result, "__dict__")
