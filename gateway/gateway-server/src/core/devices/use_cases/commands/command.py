# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Command dataclass — discrete operator/system intents.

A Command represents an explicit, named intent to change device state.
Property writes from the Properties tab and Twin Wins re-queues are NOT
Commands — they only emit DeviceEvents.

Command.command_id reuses existing identifiers (BulkJob.job_id,
FirmwareRollout.rollout_id) so a single ID flows through the system.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from src.core.observability.use_cases.event_kind import (
        CancellationContract,
        CommandKind,
        CommandStatus,
    )
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )


@dataclass(frozen=True, slots=True)
class Command:
    """A discrete operator or system intent to change device state."""

    command_id: UUID
    """Also used as request_id of child DeviceEvents (formatted: f"cmd:{command_id}")."""

    created_at: datetime
    finished_at: datetime | None

    kind: CommandKind
    source_kind: SourceKind
    source_subsystem: SourceSubsystem
    source_actor: str | None

    target_set: tuple[str, ...]
    """1..N device_ids. Empty tuple for fleet-wide broadcast Commands."""

    parameters: dict[str, Any]
    """Kind-specific (e.g. {mode: MANUAL, target: 10})."""

    status: CommandStatus
    cancellation_contract: CancellationContract
    message: str | None

    # Operator attribution; None for system/sync commands.
    client_ip: str | None = None
    auth_source: str | None = None
