# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic schemas for the core's dev endpoints: force-read and wait-for."""

from typing import Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class ForceReadRequest(CamelModel):
    """Request to enqueue a force-read for a node.

    Targets are property names grouped by feature set, e.g.::

        {"envsns": ["air_temp", "humidity"]}

    Unknown feature/property names are skipped server-side with a log warning.
    """

    targets: dict[str, list[str]] = Field(
        ...,
        description="Per-feature-set list of property names to force-report on the next poll.",
    )


class ForceReadResponse(CamelModel):
    """Response confirming a force-read was queued."""

    mac: str = Field(..., description="Node MAC the read was queued for")
    queued: dict[str, list[str]] = Field(..., description="Targets accepted into the queue")
    message: str = Field(..., description="Human-readable status")


class WaitForResponse(CamelModel):
    """Compact result of a wait-for poll loop."""

    matched: bool = Field(..., description="True if the field reached the expected value before timeout")
    target: str = Field(..., description="Observed target")
    field: str = Field(..., description="Observed field")
    expected: str = Field(..., description="Expected value (stringified)")
    observed: Optional[str] = Field(None, description="Last observed value (stringified)")
    attempts: int = Field(..., description="Number of observe attempts made")
