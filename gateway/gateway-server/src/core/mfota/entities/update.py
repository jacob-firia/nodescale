# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A multicast update: one operator request, any mix of kinds, carried by multicast alone.

An update names what each node should end up running (a coprocessor image, a main SoC
image, an application bundle, any of them) and runs one *step* per kind, in the
rollout's order: the fed image targets, the self-applied one, then the
application. Each step is a campaign that stages the
image on the step's nodes, then an apply that installs it on the nodes that
staged it, and nowhere else: there is no download fallback. A node that does not
stage, or fails its apply, leaves the update there, not updated, with the reason,
and takes no later step. A node that already runs a step's version passes
through that step untouched.

Per-node progress through a step is re-derived from each node's polled words, as
a campaign's is. The update keeps what no node reports: which step it is on,
which nodes are still in it, when each apply was written, and each node's result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime


class UpdateStatus(str, Enum):
    RUNNING = "running"
    PAUSED = "paused"
    DONE = "done"
    CANCELLED = "cancelled"


class UpdatePauseReason(str, Enum):
    OPERATOR = "operator"
    GATEWAY_RESTART = "gateway_restart"
    """The gateway restarted; an update never resumes on its own."""
    SENDER = "sender"
    """The step's campaign paused itself (its sender failed); the detail says why."""


class StepPhase(str, Enum):
    PENDING = "pending"
    SENDING = "sending"
    """The step's campaign is broadcasting the image to the step's nodes."""
    APPLYING = "applying"
    """The staged nodes are installing it."""
    DONE = "done"
    SKIPPED = "skipped"
    """No node still in the update needed this step."""


class NodeOutcome(str, Enum):
    UPDATED = "updated"
    """Runs every version the update named."""
    NOT_UPDATED = "not_updated"
    """Left the update at a step; ``reason`` says why."""


class NotUpdatedReason(str, Enum):
    OFFLINE = "offline"
    """Offline when its step's sending ended, or while it waited to apply."""
    NEVER_RECEIVED = "never_received"
    """Online and enrolled, but no fragment of the image arrived."""
    STALLED = "stalled"
    """Received part of the image (``pct``) and stopped gaining."""
    RECEIVE_ERROR = "receive_error"
    """Its receiver reported an error (slot busy, verify failed, ...)."""
    NOT_ENROLLED = "not_enrolled"
    """Its enrollment write was refused, or never echoed."""
    APPLY_FAILED = "apply_failed"
    """Staged, but the install failed: a refused commit or DFU, or a bundle's failed trial."""
    APPLY_TIMEOUT = "apply_timeout"
    """Staged and told to apply, but never reported the new version."""
    CANCELLED = "cancelled"
    """The operator cancelled the update before it finished with the node."""


@dataclass
class NodeResult:
    outcome: NodeOutcome
    step: str | None = None
    """The processor of the step the node left at (an image target's id, or ``app``); None when updated."""
    reason: NotUpdatedReason | None = None
    detail: str | None = None
    """The reason in words, with what the node reported: "stalled at 62 %", "trial crash"."""
    pct: int | None = None
    """How much of the image it held when it left, for a distribution reason."""


@dataclass
class ApplyRecord:
    """One node's apply in the current step."""

    first_written_at: datetime
    last_written_at: datetime
    writes: int = 1


@dataclass
class UpdateStep:
    processor: str
    version: str
    phase: StepPhase = StepPhase.PENDING
    campaign_id: str | None = None
    node_ids: list[str] = field(default_factory=list)
    """The nodes that take this step: still in the update and not already running the version."""
    started_at: datetime | None = None
    apply_started_at: datetime | None = None
    ended_at: datetime | None = None
    staged_ids: list[str] = field(default_factory=list)
    """The nodes that had the whole image when sending ended: the only ones the apply touches."""
    applies: dict[str, ApplyRecord] = field(default_factory=dict)
    applied_ids: list[str] = field(default_factory=list)
    failed_ids: list[str] = field(default_factory=list)
    """Staged nodes whose apply failed or timed out (their results say which)."""


@dataclass
class Update:
    update_id: str
    mesh_id: str
    node_ids: list[str]
    """Every node the operator chose."""
    steps: list[UpdateStep]
    created_by: str
    created_at: datetime
    status: UpdateStatus = UpdateStatus.RUNNING
    pause_reason: UpdatePauseReason | None = None
    pause_detail: str | None = None
    ended_at: datetime | None = None
    step_index: int = 0
    results: dict[str, NodeResult] = field(default_factory=dict)
    """A node's result once it has left the update, or once the update is over."""

    @property
    def is_active(self) -> bool:
        return self.status in (UpdateStatus.RUNNING, UpdateStatus.PAUSED)

    @property
    def current_step(self) -> UpdateStep | None:
        return self.steps[self.step_index] if self.step_index < len(self.steps) else None

    @property
    def remaining_ids(self) -> list[str]:
        """The nodes still in the update: chosen, and not yet given a result."""
        return [w for w in self.node_ids if w not in self.results]

    def targets(self) -> dict[str, str]:
        return {s.processor: s.version for s in self.steps}

    def not_updated_ids(self) -> list[str]:
        return [w for w, r in self.results.items() if r.outcome is NodeOutcome.NOT_UPDATED]
