# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request and response models for ``POST /api/internal/resync``.

The body is the ``resync_request`` object from the cloud's heartbeat reply,
passed on unchanged by the same-host management sidecar. Field names are snake
case on purpose: the cloud writes them and the sidecar reads the answer, so they
are the wire contract between three components, not this API's own camel-case
surface. Unknown keys are ignored, so a newer cloud can add fields without a
gateway-server change.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

ResyncStatus = Literal["sent", "already_served", "deferred", "ignored"]


class ResyncRequest(BaseModel):
    """The cloud's request to resend the state of one or more domains."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1, max_length=64, description="The cloud's request id, echoed as resync_id")
    domains: list[Annotated[str, Field(min_length=1, max_length=32)]] = Field(
        max_length=16, description="Which state to resend; only 'alarms' is served today"
    )


class ResyncResult(BaseModel):
    """What the request did."""

    resync_id: str
    status: ResyncStatus
    alarm_lines: int
    counted_set_parts: int
    ignored_domains: list[str]
    retry_after_s: int | None
