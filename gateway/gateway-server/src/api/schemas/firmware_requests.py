# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request models for firmware rollout API endpoints.

These Pydantic models are used exclusively as router body parameters
for input validation.
"""

from datetime import datetime
from typing import Optional

from pydantic import Field

from src.core.firmware.constants import DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC, DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC
from src.core.shared.schemas.camel_model import CamelModel


class CreateRolloutRequest(CamelModel):
    """Request body for POST /api/v1/firmware/rollouts."""

    node_ids: list[str] = Field(..., min_length=1, description="Node IDs to include")
    firmware_targets: dict[str, str] = Field(
        ...,
        min_length=1,
        description=(
            "Processor to target version mapping: each image target (GET /api/v1/firmware/targets) "
            'takes an image version ("1.2"), "app" an application bundle, "<app>@<version>" '
            '("envsensor@0.3.0"), which must be in the firmware library. Applied in the targets\' '
            "applyOrder, then app."
        ),
    )
    stage_percentages: list[int] = Field(
        default=[5, 25, 100],
        description="Cumulative percentages for each stage (must end with 100)",
    )
    auto_advance_stages: bool = Field(default=False, description="Auto-advance to next stage when current completes")
    auto_pause_threshold: Optional[int] = Field(
        default=None, description="Failure rate percentage (0-100) to auto-pause"
    )
    scheduled_for: Optional[datetime] = Field(
        default=None,
        description="ISO 8601 datetime to start rollout (null = immediate)",
    )
    trigger_timeout_sec: int = Field(
        default=30,
        ge=5,
        le=120,
        description="Timeout for first progress after trigger (seconds)",
    )
    stall_timeout_sec: int = Field(
        default=DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC,
        ge=60,
        le=3600,
        description="Timeout for stalled progress (seconds)",
    )
    max_retries: Optional[int] = Field(
        default=None,
        ge=0,
        le=10,
        description="Maximum retry attempts for failed/timed-out processors; null takes the firmware settings'",
    )
    max_concurrent: Optional[int] = Field(
        default=None,
        ge=1,
        le=50,
        description="Maximum concurrent device updates; null takes the firmware settings'",
    )
    soak_time_minutes: int = Field(
        default=0,
        ge=0,
        le=1440,
        description="Minutes to soak between stages (0 = disabled)",
    )
    min_success_rate: Optional[int] = Field(
        default=None,
        ge=0,
        le=100,
        description="Minimum success rate percentage to advance",
    )
    arm_timeout_sec: int = Field(
        default=DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC,
        ge=60,
        le=3600,
        description="Max seconds to wait for every node in a stage to arm its self-applied image "
        "before releasing the commit with whatever is armed",
    )
