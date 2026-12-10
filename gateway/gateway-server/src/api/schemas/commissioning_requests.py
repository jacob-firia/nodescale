# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request models for bulk commissioning API endpoints.

These Pydantic models are used exclusively as router body parameters
for input validation.
"""

from typing import Any

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class BulkInstallParamsRequest(CamelModel):
    """Request to apply install parameters to multiple nodes."""

    node_ids: list[str] = Field(..., description="List of node IDs to apply parameters to")
    install_params: dict[str, Any] = Field(
        ...,
        description="Install parameters to apply, by property name in the installed pack's install feature set",
    )
    timeout_seconds: int = Field(default=1800, ge=60, le=7200, description="Job timeout in seconds (default 30m)")
