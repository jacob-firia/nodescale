# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Live poll-schedule read for one node.

Answers "when is this device next polled, and is a poll happening right now" as
a single snapshot taken against the gateway's own clock. It exists because the
next-poll anchor is deliberately excluded from the view-model patch diff: the
anchor advances every cycle, so including it would emit a patch per device per
cycle for a fleet whose state never changed. Excluded, a reader can only
extrapolate -- and extrapolation drifts, because the poll loop is a sleep plus
however long the previous sweep took plus a wait for a concurrency slot.

So the anchor is served on request instead, scoped to one device and to the
moment someone is actually watching it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class NodePollSchedule(CamelModel):
    """A point-in-time snapshot of the gateway's poll loop for one node."""

    server_now: datetime = Field(
        description=(
            "The gateway's clock at the moment this snapshot was taken. Readers "
            "derive their own offset from it rather than subtracting the other "
            "timestamps here from a local clock -- two operators with skewed "
            "machines would otherwise see different countdowns for one device."
        )
    )
    online: bool = Field(description="The gateway's current reachability verdict for the node")
    last_seen: Optional[datetime] = Field(None, description="When the gateway last received a response from this node")
    next_poll_at: Optional[datetime] = Field(
        None,
        description=(
            "When this node is next due to be polled: the sweep's last visit to "
            "this node plus the measured period between recent poll cycles. "
            "Measured rather than configured, because the loop sleeps the "
            "configured interval and then walks the fleet, so a node is "
            "revisited every interval plus sweep duration. An out-of-band poll "
            "(dispatched immediately after a user property write) is extra "
            "contact and does not move this. Status-aware: an offline node is "
            "skipped by sweeps and reports its slower offline-retry window."
        ),
    )
    poll_interval_sec: Optional[float] = Field(
        None,
        description=(
            "Seconds between this node's polls as measured, not as configured; the value that produced nextPollAt"
        ),
    )
    failed_polls: int = Field(description="Consecutive polls missed since the last response")
    max_failed_polls: int = Field(description="Misses tolerated before the gateway calls the node offline")
    attempt_in_flight: bool = Field(
        description=(
            "True while a poll has gone out and neither a reply nor a timeout has "
            "landed. Distinguishes 'the poll is late' from 'the poll is happening "
            "and the answer is not back yet', which look identical from outside."
        )
    )
    attempt_deadline_at: Optional[datetime] = Field(
        None,
        description=(
            "When the in-flight attempt must produce a verdict; null when nothing "
            "is in flight. A missed poll is not a fact until this passes."
        ),
    )
