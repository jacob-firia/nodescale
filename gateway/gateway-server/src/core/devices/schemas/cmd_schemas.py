# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Response schemas for device CLI command endpoint."""

from src.core.shared.schemas.camel_model import CamelModel


class SendCommandResponse(CamelModel):
    """Response from a firmware CLI command."""

    output: str
    duration_ms: int
