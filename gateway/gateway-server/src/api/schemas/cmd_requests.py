# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request schemas for device CLI command endpoint."""

from pydantic import BaseModel, Field


class SendCommandRequest(BaseModel):
    """Request body for sending a firmware CLI command."""

    command: str = Field(
        ...,
        min_length=1,
        max_length=256,
        description="Firmware CLI command string (e.g. 'version', 'help')",
    )
