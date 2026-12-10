# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

from uuid import uuid4

from src.core.devices.use_cases.commands.command_status_port import (
    CommandStatusPort,
    NoopCommandStatusPort,
)
from src.core.observability.use_cases.event_kind import CommandStatus


def test_noop_satisfies_protocol():
    assert isinstance(NoopCommandStatusPort(), CommandStatusPort)


def test_noop_transition_returns_true():
    port = NoopCommandStatusPort()
    result = port.transition(
        command_id=uuid4(),
        new_status=CommandStatus.IN_PROGRESS,
    )
    assert result is True
