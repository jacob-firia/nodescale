# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Live poll-cycle read for each mesh.

The fleet counterpart to ``poll_schedule.py``, and on its own live-read route
for the same reason: the numbers here move every cycle for a fleet whose state
has not changed, so carrying them in a cached, diff-gated view model would
rebuild and replace every cached VM on every cycle in exchange for nothing.
Served on request instead, scoped to the moment someone is actually watching.

What it answers is a different question from the per-device route's. That one
asks "when will the gateway next talk to *this* device"; this one asks "how is
each mesh's sweep going right now, and when does its next one start" -- the
question left on a page that has no single device to speak for. Each mesh is
polled by its own sweep on its own cadence, so each has its own cycle, and
nothing here adds one mesh's to another's.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class MeshPollSchedule(CamelModel):
    """One mesh's poll cycle, read at the snapshot's moment."""

    mesh: str = Field(description="The mesh, by its radio's id (subghz or 2p4ghz)")
    protocol: Literal["wisun", "thread"] = Field(description="The protocol the mesh runs")
    cycle_started_at: Optional[datetime] = Field(
        None,
        description=(
            "When the sweep now being reported began; null before the first "
            "sweep of this gateway's life. Between sweeps this is the cycle "
            "that just finished, which is what the countdown counts from."
        ),
    )
    next_cycle_at: Optional[datetime] = Field(
        None,
        description=(
            "When the next cycle is predicted to begin: this cycle's start plus "
            "the measured period. Null while the period is unknown -- a reader "
            "shows the reply count without a countdown rather than a guess."
        ),
    )
    poll_replies: int = Field(
        description=(
            "Devices that have answered during this cycle. Counted from the "
            "response-count delta, the same measurement the cycle's history "
            "entry keeps, so a count watched climbing lands on the value kept."
        )
    )
    poll_targets: int = Field(
        description=(
            "Devices this cycle is counting on to answer. Excludes nodes inside "
            "an expected-reboot window: they are still polled, but their silence "
            "is not evidence, and counting them would make a firmware update "
            "across the fleet read as an outage across the fleet. Zero means "
            "nothing was asked -- which is not the same as nothing answered."
        )
    )
    completed_replies: int = Field(
        description=(
            "Devices that answered during the last *finished* cycle. This is the "
            "field to grade the mesh on -- a colour, a threshold, an alarm. "
            "`pollReplies` fills from zero while a sweep runs, so grading it "
            "marks a healthy site as failing for as long as the sweep takes to "
            "climb past the threshold, on every cycle, forever."
        )
    )
    completed_targets: int = Field(
        description=(
            "The denominator for `completedReplies`, on the same exclusions as "
            "`pollTargets`. Zero until the first cycle finishes."
        )
    )
    measured_period_sec: Optional[float] = Field(
        None,
        description=(
            "Seconds between cycles as measured, not as configured. The loop "
            "sleeps the configured interval and then walks the mesh, so the "
            "real gap is that interval plus the sweep's own duration."
        ),
    )
    sweep_in_progress: bool = Field(
        description=(
            "True while a sweep is walking the mesh and `pollReplies` is "
            "still filling; False between sweeps, when the counts are the "
            "finished cycle's frozen tally. A reader cannot derive this from "
            "the numbers -- a cycle that ended at 6/9 and a sweep sitting at "
            "6/9 are identical on every other field -- and it is what lets a "
            "display mark the count as in flight rather than grading it."
        ),
    )



class FleetPollSchedule(CamelModel):
    """A point-in-time snapshot of every mesh's poll cycle."""

    server_now: datetime = Field(
        description=(
            "The gateway's clock at the moment this snapshot was taken. Readers "
            "derive their own offset from it rather than subtracting the other "
            "timestamps here from a local clock -- two operators with skewed "
            "machines would otherwise see different countdowns for one site."
        )
    )
    meshes: list[MeshPollSchedule] = Field(description="Each running mesh's cycle, in radio order")
