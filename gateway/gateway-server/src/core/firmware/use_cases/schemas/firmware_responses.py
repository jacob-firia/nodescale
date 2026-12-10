# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic schemas for firmware update API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from src.core.firmware.constants import (
    COMMIT_REJOIN_TIMEOUT_SEC,
    DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC,
    DEFAULT_ROLLOUT_MAX_CONCURRENT,
    DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC,
)
from src.core.firmware.rules.multicast_pacing import MAX_FRAG_SIZE, THREAD_PACING, WISUN_PACING
from src.core.shared.schemas.camel_model import CamelModel


class FirmwareInfo(CamelModel):
    """Available firmware file information."""

    processor: str = Field(
        ...,
        description=(
            "an image target's id (GET /api/v1/firmware/targets) for a .gbl image; "
            "app for an application bundle (.fpk); "
            "or a kind a pack registers, for its .bin images, which no rollout targets"
        ),
    )
    version: str = Field(
        ..., description='Firmware version ("1.2"), or for a bundle "<app>@<version>" ("envsensor@0.3.0")'
    )
    filename: str = Field(..., description="Firmware filename")
    size_bytes: int | None = Field(None, description="File size in bytes")
    checksum: str | None = Field(None, description="File checksum (SHA256)")
    uploaded_at: datetime | None = Field(None, description="Upload timestamp")


class AvailableFirmwareResponse(CamelModel):
    """Response for GET /firmware/available."""

    firmware: list[FirmwareInfo]


class FirmwareTargetProperties(CamelModel):
    """The ``node`` set's properties an image target's update reads and writes, by role."""

    goal: str = Field(description="The goal the gateway writes: >0 download, <0 multicast enrollment.")
    current: str = Field(description="The version the chip runs.")
    progress: str = Field(description="Download progress, percent.")
    state: str = Field(description="The OTA state the node reports.")
    error: str = Field(description="Why the OTA failed, when its state is an error.")
    armed: str | None = Field(None, description="The version held armed; a self-applied target only.")
    commit: str | None = Field(None, description="The commit word; a self-applied target only.")


class FirmwareTarget(CamelModel):
    """One kind a rollout or a multicast update targets."""

    id: str = Field(description="The kind: the library's processor and the rollout's key (firmwareTargets).")
    label: str = Field(description="The kind as an operator reads it.")
    description: str = Field(description="One sentence on what it is.")
    kind: Literal["image", "bundle"] = Field(
        description="image: a chip's .gbl, versions M.m; bundle: the application bundles, <app>@<version>."
    )
    apply: Literal["self", "fed", "bundle"] = Field(
        description=(
            "self: the chip the node's core runs on, held armed and installed by a commit; "
            "fed: a chip the node feeds at once; bundle: an application the node installs and runs on trial."
        )
    )
    apply_order: int = Field(description="Where an update applies it among the kinds it carries, 0 first.")
    multicast: bool = Field(description="Whether a multicast campaign can carry it.")
    properties: FirmwareTargetProperties | None = Field(
        None, description="The node set's properties for an image; none for the bundles (their own app set)."
    )


class FirmwareTargetsResponse(CamelModel):
    """Response for GET /firmware/targets: what this product's nodes take, from its packs' tables."""

    targets: list[FirmwareTarget] = Field(description="The image targets in their packs' order, then the bundles.")


# ============================================================================
# Rollout Schemas
# ============================================================================


class CreateRolloutResponse(CamelModel):
    """Response for POST /api/v1/firmware/rollouts."""

    rollout_id: str


class ProcessorRolloutDetail(CamelModel):
    """Processor-level rollout details."""

    processor: str
    status: str
    target_version: str
    current_version: str | None = None
    from_version: str | None = None
    progress_percent: int
    error_code: str | None = None
    error_message: str | None = None
    is_rebooting: bool = False
    next_retry_at: datetime | None = None
    # target_acked distinguishes "requested/sent" from
    # "acknowledged" pre-download; retry_count drives the "Retry N/M" UI label.
    target_acked: bool = False
    retry_count: int = 0
    # The self-applied target's download-then-commit sub-phase (downloading|armed|committing);
    # None for a fed target.
    main_phase: str | None = None
    # When the commit signal was written (the self-applied target only). With is_rebooting, this is
    # what lets the UI say how long a node has been rejoining rather than just
    # "rebooting…" — the rejoin is the long pole on a large mesh.
    commit_sent_at: datetime | None = None


class DeviceRolloutResponse(CamelModel):
    """Device-level rollout status."""

    node_id: str
    name: str
    stage_number: int
    overall_status: str
    overall_progress: float
    current_processor: str | None = None
    processors: list[ProcessorRolloutDetail]


class StageDetail(CamelModel):
    """Stage-level detail for a rollout status response."""

    stage_number: int
    target_percentage: int
    device_count: int
    approved_at: datetime | None = None
    completed_at: datetime | None = None
    soak_until: datetime | None = None


class RolloutResponse(CamelModel):
    """Response for GET /api/v1/firmware/rollouts/{rollout_id}."""

    rollout_id: str
    status: str
    created_at: datetime
    node_ids: list[str]
    firmware_targets: dict[str, str]
    stage_percentages: list[int]
    current_stage: int
    overall_progress: float
    devices_completed: int
    devices_failed: int
    devices_in_progress: int
    # Subset of devices_in_progress that have applied an image and not yet been
    # heard from again. Visible separately because on a large mesh this bucket
    # is where a rollout spends most of its wall-clock time.
    devices_awaiting_rejoin: int = 0
    failure_rate: float
    trigger_timeout_sec: int = 30
    stall_timeout_sec: int = DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC
    max_retries: int = 3
    max_concurrent: int = DEFAULT_ROLLOUT_MAX_CONCURRENT
    soak_time_minutes: int = 0
    min_success_rate: int | None = None
    arm_timeout_sec: int = DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC
    stages: list[StageDetail] = Field(default_factory=list)
    error_summary: dict[str, int] = Field(default_factory=dict)
    had_failures: bool = False
    auto_advance_stages: bool = Field(
        default=False,
        description="Whether completed stages release the next one without operator approval",
    )
    created_by: str = Field(default="unknown", description="Operator who started the rollout")
    awaiting_approval: bool = Field(
        default=False,
        description=(
            "True when the rollout has finished its current stage and is waiting for an "
            "operator to approve the next one. `status` stays `active` while this holds — "
            "the orchestrator is idle, not working, so treat the pair as the real state."
        ),
    )
    holding_since: datetime | None = Field(
        default=None,
        description="When the current approval hold began; null unless awaitingApproval is true",
    )


class RolloutSummary(CamelModel):
    """Summary of a rollout for list responses."""

    rollout_id: str
    status: str
    total_devices: int
    devices_completed: int
    devices_failed: int
    # Zero for finalized rollouts read back from the history ring, which keeps
    # only outcome counts.
    devices_awaiting_rejoin: int = 0
    current_stage: int
    total_stages: int
    overall_progress: float = Field(
        ...,
        ge=0,
        le=100,
        description=(
            "Average per-device firmware progress across the rollout, 0-100. "
            "Computed from RolloutState.overall_progress so the rollouts list "
            "page can render smooth progress for single-device rollouts (where "
            "devices_completed/total_devices is binary)."
        ),
    )
    firmware_targets: dict[str, str]
    created_at: datetime
    had_failures: bool = False
    awaiting_approval: bool = Field(
        default=False,
        description=(
            "True when the rollout is stopped at a stage gate waiting for operator approval. "
            "Same derivation as the rollout detail response."
        ),
    )
    holding_since: datetime | None = Field(
        default=None,
        description="When the current approval hold began; null unless awaitingApproval is true",
    )


class RolloutListResponse(CamelModel):
    """Response for GET /api/v1/firmware/rollouts."""

    items: list[RolloutSummary]
    total_count: int
    has_more: bool = False


class RolloutActionResponse(CamelModel):
    """Response for rollout actions (pause/resume/approve)."""

    status: str


class RollbackResponse(CamelModel):
    """Response for POST /api/v1/firmware/rollouts/{id}/rollback.

    A model rather than a raw ``dict[str, Any]`` so the snake_case keys are
    serialized to camelCase via the CamelModel alias generator — the
    frontend's Zod schema and `useCreateRollback` mutation read camelCase,
    and unaliased keys would be dropped silently.
    """

    status: str
    message: str
    rollback_node_ids: list[str] = Field(default_factory=list)
    original_firmware_targets: dict[str, str] = Field(default_factory=dict)
    # False when pre-update versions are unavailable (pruned rollout or
    # rebuilt-state degenerate case). The wizard then prompts for manual version
    # selection instead of pre-filling targets. Default True keeps decoding of
    # any older payload backward-compatible; the backend always sets it.
    from_version_available: bool = True


# ============================================================================
# Audit Event Schemas
# ============================================================================


class AuditEventResponse(CamelModel):
    """A single audit-log entry for a firmware rollout.

    Returned by ``GET /api/v1/firmware/rollouts/{rollout_id}/events`` and
    rendered by the frontend ``AuditTimeline`` widget. ``id`` is monotonic
    within the in-memory rollout event log; values reset to 0 on server
    restart and are unique only within a single ``EventLog`` instance.
    """

    id: int = Field(..., description="Monotonic event ID within the rollout event log")
    rollout_id: str = Field(..., description="ID of the rollout this event belongs to")
    event_type: str = Field(..., description="Event type (e.g. rollout_paused, device_trigger_sent)")
    actor: str = Field(..., description="User or system actor that triggered the event")
    timestamp: datetime = Field(..., description="UTC timestamp of the event")
    details: dict[str, Any] | None = Field(
        None,
        description=(
            "Structured event details. Shape varies by event_type "
            "(e.g. {device_id, processor, reason} for device_trigger_failed)."
        ),
    )


# ============================================================================
# Upload Schemas
# ============================================================================


class FirmwareUploadResponse(CamelModel):
    """Response for POST /firmware/upload."""

    filename: str
    processor: str
    version: str
    size_bytes: int
    checksum: str = Field(..., description="SHA-256 hex digest of uploaded file")
    message: str


class SiteKeyResponse(CamelModel):
    """Response for GET /firmware/site-key: the public half of the gateway's site key, never the private."""

    point: str = Field(
        ..., description="The public key's point, X then Y, as 128 hex digits: what a secure node is given"
    )
    fingerprint: str = Field(..., description="SHA-256 of the public key's DER, hex: the name signing tools give it")
    join_line: str = Field(..., description="The line to type at a secure node's USB console: site key <point>")


class FirmwareDeleteResponse(CamelModel):
    """Response for DELETE /firmware/{processor}/{version}."""

    processor: str
    version: str
    message: str


# ============================================================================
# Settings Schemas
# ============================================================================


class FirmwareSettings(CamelModel):
    """How the gateway sends firmware: a TFTP rollout's pace and retries, and each mesh's multicast pacing.

    Every update the gateway starts takes these unless its request names its own.
    """

    max_concurrent: int = Field(
        default=10, ge=1, le=50, description="How many nodes a TFTP rollout downloads to at once."
    )
    max_retries: int = Field(
        default=3,
        ge=0,
        le=10,
        description=(
            "How many times a rollout retries a node's failed or timed-out step before the node fails; "
            "used only while auto_retry_enabled."
        ),
    )
    auto_retry_enabled: bool = Field(
        default=True,
        description="Whether a rollout retries a failed step by itself, after the delay, up to max_retries times.",
    )
    auto_retry_delay_sec: int = Field(default=300, ge=60, le=3600)
    commit_rejoin_timeout_sec: int = Field(
        default=COMMIT_REJOIN_TIMEOUT_SEC,
        ge=300,
        le=7200,
        description=(
            "How long to wait for a node to rejoin its mesh (Wi-SUN or Thread) "
            "after the commit signal was written before the wait is given up as "
            "a connectivity failure. The waiting node holds a max_concurrent commit "
            "slot; expiry frees it. The node is not retried on a timer: if it rejoins "
            "while the rollout is active, the rollout picks it up again without "
            "spending a retry."
        ),
    )
    wisun_rate_pps: float = Field(
        default=WISUN_PACING.default_rate_pps,
        gt=0,
        le=WISUN_PACING.max_rate_pps,
        description="The rate a multicast on a Wi-SUN mesh sends at, in fragments a second.",
    )
    wisun_frag_size: int = Field(
        default=WISUN_PACING.frag_size,
        ge=4,
        le=MAX_FRAG_SIZE,
        multiple_of=4,
        description=(
            "A multicast fragment on a Wi-SUN mesh, in bytes. An image that would need more than the "
            "receiver's 1024 fragments is sent in the smallest size that fits."
        ),
    )
    thread_rate_pps: float = Field(
        default=THREAD_PACING.default_rate_pps,
        gt=0,
        le=THREAD_PACING.max_rate_pps,
        description="The rate a multicast on a Thread mesh sends at, in fragments a second.",
    )
    thread_frag_size: int = Field(
        default=THREAD_PACING.frag_size,
        ge=4,
        le=MAX_FRAG_SIZE,
        multiple_of=4,
        description=(
            "A multicast fragment on a Thread mesh, in bytes. An image that would need more than the "
            "receiver's 1024 fragments is sent in the smallest size that fits."
        ),
    )

    def multicast_pacing(self, technology: str) -> tuple[float, int]:
        """A mesh technology's rate and fragment size; Wi-SUN's for any other."""
        if technology == "thread":
            return self.thread_rate_pps, self.thread_frag_size
        return self.wisun_rate_pps, self.wisun_frag_size


class FirmwareSettingsResponse(CamelModel):
    """Response for GET/POST /firmware/settings."""

    settings: FirmwareSettings
    defaults: FirmwareSettings = Field(
        default_factory=FirmwareSettings, description="What each setting is on a gateway that was never told otherwise."
    )
    message: str | None = None
