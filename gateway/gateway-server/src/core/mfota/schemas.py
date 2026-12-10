# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Response shapes for the multicast FOTA API (``/api/v1/firmware/multicast``)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel

Bucket = Literal["pending", "silent", "low", "mid", "high", "staged", "applied", "error"]
"""Where an enrolled node stands.

pending: the enrollment write has not been echoed yet · silent: enrolled, 0 % ·
low 1-49 % · mid 50-89 % · high 90-99 % · staged: ARMED with the campaign's
version · error: the receiver reported ``FW_OTA_ERROR``.
"""


class MulticastCandidate(CamelModel):
    node_id: str
    name: str
    device_type: str | None
    main_cur: float | None = Field(
        description="The main SoC's version (the self-applied image target's); versions holds every target's."
    )
    coproc_cur: float | None = Field(description="The first fed image target's version; versions holds every target's.")
    versions: dict[str, float | None] = Field(
        default_factory=dict,
        description="Each image target's running version, by its id (GET /api/v1/firmware/targets).",
    )
    app_cur: str | None = Field(None, description="The application bundle the node runs, <app>@<version>.")
    online: bool
    mesh_id: str | None = Field(None, description="The mesh the node was last polled on.")
    eligible: bool = Field(description="Selected by default.")
    selectable: bool = Field(description="False when the node cannot be enrolled at all.")
    reason: str | None = Field(None, description="Why the node is not eligible, when it is not.")


class MulticastMeshOption(CamelModel):
    """A mesh a campaign can send on, with its pacing."""

    id: str = Field(description="The mesh's id, its radio's: subghz or 2p4ghz.")
    technology: str = Field(description="wisun or thread.")
    default_rate_pps: float = Field(description="The send rate a campaign on this mesh starts from.")
    max_rate_pps: float = Field(description="The highest send rate this mesh accepts.")


class MulticastCandidatesResponse(CamelModel):
    processor: str
    version: str
    mesh_id: str = Field(description="The mesh these candidates were assessed for.")
    meshes: list[MulticastMeshOption] = Field(description="Every mesh a campaign can send on, the default first.")
    items: list[MulticastCandidate]


class MulticastBucketCounts(CamelModel):
    pending: int = 0
    silent: int = 0
    low: int = 0
    mid: int = 0
    high: int = 0
    staged: int = 0
    applied: int = 0
    error: int = 0


class MulticastPass(CamelModel):
    number: int
    ended_at: datetime
    staged: int
    gained: int


class MulticastCurvePoint(CamelModel):
    at: datetime
    fraction: float


class MulticastDepthTier(CamelModel):
    depth: int | None = Field(description="Hops below the border router's children; null when unknown.")
    nodes: int
    median_pct: float


class MulticastGuardrails(CamelModel):
    baseline_poll_success: float | None = Field(
        description="Poll success of the campaign's mesh before the campaign, 0..1."
    )
    current_poll_success: float | None = Field(
        description="Poll success of the campaign's mesh over the last few minutes, 0..1."
    )
    tx_duration: int | None = Field(
        description="wsbrd TxDuration, the border router's rolling transmit time; null on a Thread mesh."
    )
    degraded: bool = Field(
        description="Poll success has fallen well below its baseline: the campaign is starving unicast."
    )


class MulticastNode(CamelModel):
    node_id: str
    name: str
    depth: int | None
    pct: int | None
    bucket: Bucket
    state: int | None = Field(description="fw*sta wire value of the campaign's processor; app.sta for a bundle.")
    state_label: str = Field(description="What the node's receiver is doing, e.g. 'Receiving' or 'Error: slot busy'.")
    error: int | None = Field(description="fw*err wire value of the campaign's processor; app.err for a bundle.")
    online: bool
    last_seen: datetime | None
    gained_last_pass: bool
    stalled: bool = Field(description="Not staged and no gain over the last full pass.")


class MulticastCampaignView(CamelModel):
    campaign_id: str
    status: Literal["running", "paused", "stopped"]
    pause_reason: Literal["operator", "idle_guard", "gateway_restart", "enrollment_failed", "sender_failed"] | None
    pause_detail: str | None
    mesh_id: str = Field(description="The mesh the campaign sends on.")
    processor: str
    version: str
    image_id: str = Field(description="CRC-32 of the image, 0x-prefixed hex.")
    image_size: int
    frag_size: int
    frag_count: int
    packets_per_pass: int
    rate_pps: float
    sent_pps: float = Field(description="Packets per second actually sent over the last minute.")
    parity: bool
    pass_number: int
    next_packet: int
    packets_sent: int
    created_by: str
    created_at: datetime
    stopped_at: datetime | None
    enrolled: int
    buckets: MulticastBucketCounts
    fleet_fraction: float = Field(description="Fleet fragments held, 0..1.")
    gaining: int = Field(description="Nodes that gained during the last full pass.")
    stalled: int
    summary: str = Field(
        description="Running or paused: the stop rule of thumb. Stopped: what the campaign achieved, node by node."
    )
    oldest_report_s: float | None = Field(description="Age of the stalest enrolled node's last poll.")
    passes: list[MulticastPass]
    curve: list[MulticastCurvePoint]
    depth_tiers: list[MulticastDepthTier]
    guardrails: MulticastGuardrails


class MulticastStatusResponse(CamelModel):
    campaign: MulticastCampaignView | None


class MulticastActionResponse(CamelModel):
    campaign_id: str
    status: Literal["running", "paused", "stopped"]


# ─── multicast updates ──────────────────────────────────────────────────────

UpdateStatusLiteral = Literal["running", "paused", "done", "cancelled"]
StepPhaseLiteral = Literal["pending", "sending", "applying", "done", "skipped"]
NotUpdatedReasonLiteral = Literal[
    "offline",
    "never_received",
    "stalled",
    "receive_error",
    "not_enrolled",
    "apply_failed",
    "apply_timeout",
    "cancelled",
]


class UpdateCandidatesResponse(CamelModel):
    """Every commissioned node, judged for an update of these targets on this mesh.

    A node is eligible when it is eligible for at least one step, and selectable
    when at least one step can take it; ``reason`` gathers the steps' reasons.
    """

    targets: dict[str, str]
    mesh_id: str
    meshes: list[MulticastMeshOption]
    items: list[MulticastCandidate]


class MulticastUpdateStep(CamelModel):
    processor: str
    version: str
    phase: StepPhaseLiteral
    campaign_id: str | None = Field(description="The step's campaign, while and after it sends.")
    nodes: int = Field(description="Nodes that take this step.")
    staged: int = Field(description="Of them, those that had the whole image when sending ended.")
    applying: int = Field(description="Staged nodes told to apply that have not finished.")
    applied: int
    failed: int = Field(description="Staged nodes whose apply failed or timed out.")
    started_at: datetime | None
    apply_started_at: datetime | None
    ended_at: datetime | None


class MulticastUpdateView(CamelModel):
    update_id: str
    status: UpdateStatusLiteral
    pause_reason: Literal["operator", "gateway_restart", "sender"] | None
    pause_detail: str | None
    mesh_id: str
    targets: dict[str, str] = Field(description="What the update installs, by kind: an image target's id, or app.")
    created_by: str
    created_at: datetime
    ended_at: datetime | None
    nodes: int = Field(description="Nodes the operator chose.")
    step_index: int = Field(description="The step it is on; equal to the step count once it has finished.")
    steps: list[MulticastUpdateStep]
    updated: int
    not_updated: int
    in_progress: int
    summary: str


class MulticastUpdateStatusResponse(CamelModel):
    update: MulticastUpdateView | None


class MulticastUpdateNode(CamelModel):
    node_id: str
    name: str
    online: bool
    step: str | None = Field(description="The step the node is on, or the one it left at; null once updated.")
    state: Literal["waiting", "sending", "staged", "applying", "updated", "not_updated"]
    state_label: str = Field(description="Where the node stands, in words: 'Receiving 40 %', 'Applying'.")
    pct: int | None = Field(description="Of the current step's image held, while it sends.")
    reason: NotUpdatedReasonLiteral | None
    detail: str | None = Field(description="Why it was not updated, in words: 'stalled at 62 %'.")


class MulticastUpdateActionResponse(CamelModel):
    update_id: str
    status: UpdateStatusLiteral
