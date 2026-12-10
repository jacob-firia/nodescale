# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CommandHandle + CancelResult — return types for CommandService.

CommandHandle is returned by execute_command(). CancelResult is returned
by cancel(). Both are frozen, slotted dataclasses. Spec §6.2.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from src.core.observability.use_cases.event_kind import (
        CancellationContract,
        CommandStatus,
    )


@dataclass(frozen=True, slots=True)
class CommandHandle:
    command_id: UUID
    initial_status: CommandStatus
    accepted_at: datetime


@dataclass(frozen=True, slots=True)
class CancelResult:
    cancelled: bool
    contract: CancellationContract
    message: str | None = None
