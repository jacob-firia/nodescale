# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request and response bodies of the outbound connector's settings and status routes.

No response carries the bearer token: settings say ``token_set`` instead.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ConnectorSettingsView(BaseModel):
    enabled: bool = Field(description="Whether the gateway sends to the receiver")
    url: str = Field(description="The receiver's URL; empty when none is set")
    token_set: bool = Field(description="Whether a bearer token is stored (the token itself is never returned)")
    heartbeat_interval_s: int = Field(description="Seconds between heartbeats")


class ConnectorSettingsUpdate(BaseModel):
    """An owner's change; a field left out keeps its value."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    url: str | None = Field(default=None, max_length=2048, description="https:// URL of the receiver; empty to unset")
    token: str | None = Field(
        default=None,
        max_length=4096,
        description="The bearer token to send; left out or empty keeps the stored one",
    )
    clear_token: bool = Field(default=False, description="Remove the stored token")
    heartbeat_interval_s: int | None = Field(default=None, ge=10, le=3600)


class ConnectorStatusView(BaseModel):
    enabled: bool
    queued: int = Field(description="Events waiting for the receiver")
    dropped: int = Field(description="Events dropped since the gateway started because the queue was full")
    last_attempt_at: str | None = Field(description="When a batch was last sent")
    last_delivered_at: str | None = Field(description="When the receiver last accepted a batch")
    failing_since: str | None = Field(description="Start of the current run of failed sends, if any")
    last_error: str | None = Field(description="Why the last send failed; never contains the URL or token")
