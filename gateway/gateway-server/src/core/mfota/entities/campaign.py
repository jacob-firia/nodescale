# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A multicast FOTA campaign: the operator's intent, the sender's position, and its history.

Per-node state is not here. Every node's progress is re-derived from its polled
progress, state and armed properties; the campaign keeps only what no node can
report: what is being sent, how far through a pass the sender is, what each node
held when the current pass began (for "gained last pass"), and the per-pass and
fleet-curve history behind the operator's stop decision.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime


class CampaignStatus(str, Enum):
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"


class PauseReason(str, Enum):
    OPERATOR = "operator"
    IDLE_GUARD = "idle_guard"
    """A full pass ended with no enrolled node gaining."""
    GATEWAY_RESTART = "gateway_restart"
    """The gateway restarted mid-campaign; a campaign never resumes sending on its own."""
    ENROLLMENT_FAILED = "enrollment_failed"
    """No chosen node accepted the enrollment write, so there is no one to send to."""
    SENDER_FAILED = "sender_failed"
    """The sending loop raised; the detail names the error."""


@dataclass(frozen=True)
class PassRecord:
    """What one completed pass achieved."""

    number: int
    ended_at: datetime
    staged: int
    """Enrolled nodes staged when the pass ended."""
    gained: int
    """Enrolled nodes whose held fraction rose during the pass."""


@dataclass(frozen=True)
class CurvePoint:
    at: datetime
    fraction: float
    """Fleet fragments held: sum(held) / (enrolled x K), 0..1."""


# The fleet curve keeps at most this many points; when full it drops every
# other point and doubles its sampling interval, so a campaign of any length
# keeps its whole shape in bounded memory.
CURVE_MAX_POINTS = 720
CURVE_BASE_INTERVAL_S = 60.0


@dataclass
class Campaign:
    campaign_id: str
    processor: str
    version: str
    image_id: int
    image_size: int
    frag_size: int
    frag_count: int
    packets_per_pass: int
    rate_pps: float
    parity: bool
    node_ids: list[str]
    created_by: str
    created_at: datetime
    status: CampaignStatus = CampaignStatus.RUNNING
    pause_reason: PauseReason | None = None
    pause_detail: str | None = None
    stopped_at: datetime | None = None
    pass_number: int = 1
    next_packet: int = 0
    """Position within the current pass's packet sequence (data, then parity tail)."""
    packets_sent: int = 0
    pass_start_pct: dict[str, int] = field(default_factory=dict)
    """Each node's progress when the current pass began."""
    last_pass_gainers: list[str] = field(default_factory=list)
    passes: list[PassRecord] = field(default_factory=list)
    curve: list[CurvePoint] = field(default_factory=list)
    curve_interval_s: float = CURVE_BASE_INTERVAL_S
    baseline_poll_success: float | None = None
    """The mesh's poll success over the window before the campaign started, 0..1."""
    mesh_id: str = "subghz"
    """The mesh the campaign sends on (its radio's id). Campaigns from before a
    gateway ran more than one mesh were all on the sub-GHz Wi-SUN mesh."""

    @property
    def is_active(self) -> bool:
        """Running or paused: the campaign still holds its enrolled nodes."""
        return self.status is not CampaignStatus.STOPPED

    def add_curve_point(self, point: CurvePoint) -> None:
        if self.curve and (point.at - self.curve[-1].at).total_seconds() < self.curve_interval_s:
            return
        self.curve.append(point)
        if len(self.curve) > CURVE_MAX_POINTS:
            self.curve = self.curve[::2]
            self.curve_interval_s *= 2
