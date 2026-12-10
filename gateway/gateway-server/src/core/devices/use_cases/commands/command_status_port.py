# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CommandStatusPort — how handlers report Command status transitions
back to CommandRing without reaching into ring internals.

Mirrors the SyncEventPort pattern.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from src.core.observability.use_cases.event_kind import CommandStatus


@runtime_checkable
class CommandStatusPort(Protocol):
    def transition(
        self,
        *,
        command_id: UUID,
        new_status: CommandStatus,
        finished_at: datetime | None = None,
        message: str | None = None,
    ) -> bool: ...


class NoopCommandStatusPort:
    """Test/composition-root default — accepts every transition silently.
    Returns True to signal 'no-op success'.
    """

    def transition(
        self,
        *,
        command_id: UUID,  # noqa: ARG002
        new_status: CommandStatus,  # noqa: ARG002
        finished_at: datetime | None = None,  # noqa: ARG002
        message: str | None = None,  # noqa: ARG002
    ) -> bool:
        return True
