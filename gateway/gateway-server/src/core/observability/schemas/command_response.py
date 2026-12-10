# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic response schemas for /commands endpoints.

CommandResponse mirrors the in-memory :py:class:`Command` dataclass from
``src.core.devices.use_cases.commands.command`` and decorates it with a
derived :py:class:`CommandProgress` rollup for bulk commands. The progress
field is computed by joining the DeviceEvent ring on ``request_id`` and is
``None`` for commands that didn't fan out to multiple devices.

Field names use snake_case in Python and are serialized to camelCase JSON
via :py:class:`CamelModel` so OpenAPI codegen on the frontend produces
camelCase TypeScript types without a hand-maintained mapping layer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.core.shared.schemas.camel_model import CamelModel


class CommandProgress(CamelModel):
    """Aggregate counts across the DeviceEvents tied to a single command.

    Derived from joining the DeviceEvent ring on ``request_id``; only
    populated when the parent command fanned out to multiple devices.
    """

    total: int
    pending: int
    in_flight: int
    synced: int
    failed: int
    offline: int


class CommandResponse(CamelModel):
    """One Command as returned by the REST API."""

    command_id: str  # UUID stringified
    created_at: datetime
    finished_at: datetime | None = None
    kind: CommandKind
    source_kind: SourceKind
    source_subsystem: SourceSubsystem
    source_actor: str | None = None
    target_set: list[str]
    parameters: dict[str, Any]
    status: CommandStatus
    cancellation_contract: CancellationContract
    message: str | None = None
    progress: CommandProgress | None = None


class CommandListResponse(CamelModel):
    """A page of Commands plus cursor metadata."""

    items: list[CommandResponse]
    total_count: int
    has_more: bool
