# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic response schema for DELETE /api/v1/commands/{command_id}."""

from __future__ import annotations

from uuid import UUID

from src.core.observability.use_cases.event_kind import CancellationContract, CommandStatus
from src.core.shared.schemas.camel_model import CamelModel


class CommandCancelResponse(CamelModel):
    command_id: UUID
    cancelled: bool
    contract: CancellationContract
    status_after: CommandStatus
    message: str | None = None
