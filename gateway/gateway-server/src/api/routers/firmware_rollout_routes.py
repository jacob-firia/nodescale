# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Firmware rollout API routes."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, NoReturn

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role, require_role
from src.api.dependencies import get_command_service, get_rollout_coordinator
from src.api.dependencies.wisun_deps import refuse_while_renaming
from src.api.schemas import CreateRolloutRequest  # noqa: TC001 — FastAPI needs this at runtime for body parsing
from src.core.auth.roles import Role
from src.core.devices.use_cases.commands.command import Command
from src.core.firmware.constants import DEFAULT_ROLLOUT_MAX_CONCURRENT
from src.core.firmware.use_cases.queries.get_rollout_devices import build_rollout_device_responses
from src.core.firmware.use_cases.schemas.firmware_responses import (
    AuditEventResponse,
    CreateRolloutResponse,
    DeviceRolloutResponse,
    RollbackResponse,
    RolloutActionResponse,
    RolloutListResponse,
    RolloutResponse,
    RolloutSummary,
)
from src.core.firmware.use_cases.settings_loader import load_firmware_settings
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.config import Settings, get_settings
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope

log = logging.getLogger(__name__)

router = APIRouter()


def _raise_rollout_error(result: dict[str, Any]) -> None:
    """Raise appropriate ApiError from a rollout action error result."""
    if "not found" in result["message"].lower():
        raise ApiError(
            status=404,
            title="Not Found",
            detail=result["message"],
            type_uri="urn:problem-type:rollout-not-found",
        )
    raise ApiError(
        status=400,
        title="Bad Request",
        detail=result["message"],
        type_uri="urn:problem-type:validation-error",
    )


@router.get("/rollouts", response_model=ApiResponse[RolloutListResponse], dependencies=[min_role(Role.VIEWER)])
async def list_rollouts(
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[RolloutListResponse]:
    """List all active firmware rollouts."""
    rollouts = await coordinator.list_rollouts()

    summaries = [
        RolloutSummary(
            rollout_id=r["rollout_id"],
            status=r["status"],
            total_devices=r["total_devices"],
            devices_completed=r["devices_completed"],
            devices_failed=r["devices_failed"],
            devices_awaiting_rejoin=r.get("devices_awaiting_rejoin", 0),
            current_stage=r["current_stage"],
            total_stages=r["total_stages"],
            overall_progress=r["overall_progress"],
            firmware_targets=r["firmware_targets"],
            created_at=r["created_at"],
            had_failures=r.get("had_failures", False),
            awaiting_approval=r.get("awaiting_approval", False),
            holding_since=r.get("holding_since"),
        )
        for r in rollouts
    ]

    return envelope(
        RolloutListResponse(
            items=summaries,
            total_count=len(summaries),
            has_more=False,
        )
    )


@router.post(
    "/rollouts",
    response_model=ApiResponse[CreateRolloutResponse],
    status_code=201,
    dependencies=[min_role(Role.OPERATOR), Depends(refuse_while_renaming("a firmware rollout"))],
)
async def create_rollout(
    body: CreateRolloutRequest,
    command_service: Any = Depends(get_command_service),
    user: dict[str, Any] = Depends(require_role(Role.OPERATOR)),
    settings: Settings = Depends(get_settings),
) -> ApiResponse[CreateRolloutResponse]:
    """Create a new firmware rollout.

    Rollouts enable staged firmware deployments across multiple nodes
    with configurable stage percentages and auto-advance options. Retries and
    nodes at a time the request leaves out come from the firmware settings.
    """
    from datetime import UTC, datetime
    from uuid import uuid4

    from src.infrastructure.server.request_context import get_auth_source, get_client_ip

    display_name = user.get("display_name", user["username"])
    fw_settings = load_firmware_settings(Path(settings.FIRMWARE_SETTINGS_PATH))
    max_retries = fw_settings.max_retries if body.max_retries is None else body.max_retries
    max_concurrent = fw_settings.max_concurrent if body.max_concurrent is None else body.max_concurrent
    try:
        command = Command(
            command_id=uuid4(),
            created_at=datetime.now(tz=UTC),
            finished_at=None,
            kind=CommandKind.FIRMWARE_ROLLOUT,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.OTA_WIZARD,
            source_actor=display_name,
            client_ip=get_client_ip(),
            auth_source=get_auth_source(),
            target_set=tuple(body.node_ids),
            parameters={
                "firmware_targets": body.firmware_targets,
                "stage_percentages": body.stage_percentages,
                "auto_advance": body.auto_advance_stages,
                "auto_pause_threshold": body.auto_pause_threshold,
                "created_by": display_name,
                "scheduled_for": body.scheduled_for,
                "trigger_timeout_sec": body.trigger_timeout_sec,
                "stall_timeout_sec": body.stall_timeout_sec,
                "max_retries": max_retries,
                "max_concurrent": max_concurrent,
                "soak_min": body.soak_time_minutes,
                "min_success": body.min_success_rate,
                "arm_timeout_sec": body.arm_timeout_sec,
            },
            status=CommandStatus.PENDING,
            cancellation_contract=CancellationContract.SOFT_TICK,
            message=None,
        )
        handle = command_service.execute_command(command)
    except ValueError as e:
        log.warning("Invalid request for firmware rollout: %s", e)
        raise ApiError(
            status=400,
            title="Invalid Request",
            detail=str(e),
            type_uri="urn:problem-type:invalid-request",
        ) from e
    except KeyError as e:
        log.error("Missing configuration for firmware rollout: %s", e, exc_info=True)
        raise ApiError(
            status=500,
            title="Configuration Error",
            detail=f"Server configuration missing for: {e}",
            type_uri="urn:problem-type:configuration-error",
        ) from e
    except Exception as e:
        log.error("Unexpected error creating firmware rollout: %s", e, exc_info=True)
        raise ApiError(
            status=500,
            title="Internal Server Error",
            detail="An unexpected error occurred. Please contact support.",
            type_uri="urn:problem-type:unexpected-error",
        ) from e

    if handle.initial_status is CommandStatus.FAILED:
        # The coordinator refused the rollout; the command service recorded why.
        failed = command_service.get_command(handle.command_id)
        detail = (failed.message or "").removeprefix("handler raised: ") if failed is not None else ""
        raise ApiError(
            status=400,
            title="Invalid Request",
            detail=detail or "The rollout could not be created",
            type_uri="urn:problem-type:invalid-request",
        )

    log.info(
        "Created firmware rollout command %s: nodes=%d",
        handle.command_id,
        len(body.node_ids),
    )
    return envelope(CreateRolloutResponse(rollout_id=str(handle.command_id)))


@router.get("/rollouts/{rollout_id}", response_model=ApiResponse[RolloutResponse], dependencies=[min_role(Role.VIEWER)])
async def get_rollout_status(
    rollout_id: str,
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[RolloutResponse]:
    """Get detailed status of a firmware rollout."""
    result = await coordinator.get_rollout_status(rollout_id)

    if not result:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Rollout '{rollout_id}' not found",
            type_uri="urn:problem-type:rollout-not-found",
        )

    return envelope(
        RolloutResponse(
            rollout_id=result["rollout_id"],
            status=result["status"],
            created_at=result["created_at"],
            node_ids=result.get("node_ids", []),
            firmware_targets=result["firmware_targets"],
            stage_percentages=result["stage_percentages"],
            current_stage=result["current_stage"],
            overall_progress=result["overall_progress"],
            devices_completed=result["devices_completed"],
            devices_failed=result["devices_failed"],
            devices_in_progress=result["devices_in_progress"],
            devices_awaiting_rejoin=result.get("devices_awaiting_rejoin", 0),
            failure_rate=result["failure_rate"],
            max_retries=result.get("max_retries", 3),
            max_concurrent=result.get("max_concurrent", DEFAULT_ROLLOUT_MAX_CONCURRENT),
            soak_time_minutes=result.get("soak_time_minutes", 0),
            min_success_rate=result.get("min_success_rate"),
            stages=result.get("stages", []),
            had_failures=result.get("had_failures", False),
            auto_advance_stages=result.get("auto_advance_stages", False),
            created_by=result.get("created_by", "unknown"),
            awaiting_approval=result.get("awaiting_approval", False),
            holding_since=result.get("holding_since"),
        )
    )


@router.get(
    "/rollouts/{rollout_id}/devices",
    response_model=ApiResponse[list[DeviceRolloutResponse]],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_rollout_devices(
    rollout_id: str,
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[list[DeviceRolloutResponse]]:
    """Get device-level rollout status with processor details."""
    result = await coordinator.get_rollout_status(rollout_id)
    if not result:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Rollout '{rollout_id}' not found",
            type_uri="urn:problem-type:rollout-not-found",
        )
    return envelope(build_rollout_device_responses(result.get("devices", [])))


@router.post(
    "/rollouts/{rollout_id}/pause",
    response_model=ApiResponse[RolloutActionResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def pause_rollout(
    rollout_id: str,
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[RolloutActionResponse]:
    """Pause an active rollout.

    Prevents new firmware updates from being triggered until resumed.
    """
    result = await coordinator.pause_rollout(rollout_id)

    if result["status"] == "error":
        _raise_rollout_error(result)

    return envelope(RolloutActionResponse(status="paused"))


@router.post(
    "/rollouts/{rollout_id}/resume",
    response_model=ApiResponse[RolloutActionResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def resume_rollout(
    rollout_id: str,
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[RolloutActionResponse]:
    """Resume a paused rollout."""
    result = await coordinator.resume_rollout(rollout_id)

    if result["status"] == "error":
        _raise_rollout_error(result)

    return envelope(RolloutActionResponse(status="resumed"))


@router.post(
    "/rollouts/{rollout_id}/approve-next-stage",
    response_model=ApiResponse[RolloutActionResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def approve_next_stage(
    rollout_id: str,
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[RolloutActionResponse]:
    """Approve and advance to the next rollout stage.

    Only valid when current stage is complete and not at the last stage.
    """
    result = await coordinator.approve_next_stage(rollout_id)

    if result["status"] == "error":
        _raise_rollout_error(result)

    return envelope(RolloutActionResponse(status="approved"))


@router.post(
    "/rollouts/{rollout_id}/retry-failed",
    response_model=ApiResponse[RolloutActionResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def retry_failed_devices(
    rollout_id: str,
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[RolloutActionResponse]:
    """Retry all failed and timed-out devices in a rollout."""
    result = await coordinator.retry_failed_devices(rollout_id)
    if result["status"] == "error":
        _raise_rollout_error(result)
    return envelope(RolloutActionResponse(status="retried"))


def _raise_cancel_error(rollout_id: str, msg: str) -> NoReturn:
    """Map a cancel refusal onto the problem type it deserves.

    Shared by both cancel tiers so a refusal reads the same however it was
    reached. Terminal-state wording differs between them — the command tier
    says "already terminal", the coordinator names the status it refused on —
    so both spellings map to the same 422.
    """
    if "not found" in msg or "expired" in msg:
        raise ApiError(
            status=404,
            title="Rollout Not Found",
            detail=f"Rollout '{rollout_id}' not found",
            type_uri="urn:problem-type:rollout-not-found",
        )
    if "terminal" in msg or "Cannot cancel rollout with status" in msg:
        raise ApiError(
            status=422,
            title="Unprocessable",
            detail=f"Firmware rollout '{rollout_id}' is already in a terminal state",
            type_uri="urn:problem-type:rollout-terminal",
        )
    raise ApiError(
        status=409,
        title="Conflict",
        detail=f"Rollout '{rollout_id}' cannot be cancelled: {msg}",
        type_uri="urn:problem-type:rollout-not-cancellable",
    )


@router.post(
    "/rollouts/{rollout_id}/cancel",
    response_model=ApiResponse[RolloutActionResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def cancel_rollout(
    rollout_id: str,
    command_service: Any = Depends(get_command_service),
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[RolloutActionResponse]:
    """Cancel a rollout. In-progress devices finish; pending devices are cancelled."""
    # Two tiers, because the command tier cannot reach every rollout. A rollout
    # created in this process has a Command record, and cancelling through the
    # command service stops the rollout *and* marks that record terminal — worth
    # keeping. But the command ring is in-memory and keyed by UUID, so it holds
    # nothing for a rollout the gateway restarted into, and nothing at all for
    # one whose id is not a UUID (create_rollout still mints rollout-<hex12>).
    #
    # Cancel was the only rollout action wired solely to that tier, which is why
    # it was the one action that could not reach a restored rollout — the
    # rollouts an operator most needs to stop. When the command tier has no
    # record, fall through to the coordinator, which owns the durable rollout.
    from uuid import UUID

    try:
        cmd_id: UUID | None = UUID(rollout_id)
    except ValueError:
        cmd_id = None

    if cmd_id is not None:
        result = command_service.cancel(cmd_id)
        if result.cancelled:
            return envelope(RolloutActionResponse(status="cancelled"))
        # Fall through only when the command tier has nothing to say about this
        # rollout. A genuine refusal (already terminal) is reported as-is.
        if "not found" not in (result.message or "") and "expired" not in (result.message or ""):
            _raise_cancel_error(rollout_id, result.message or "")

    coordinator_result = await coordinator.cancel_rollout(rollout_id)
    if coordinator_result["status"] != "error":
        return envelope(RolloutActionResponse(status="cancelled"))

    _raise_cancel_error(rollout_id, coordinator_result.get("message") or "")


@router.get(
    "/rollouts/{rollout_id}/events",
    response_model=ApiResponse[list[AuditEventResponse]],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_rollout_events(
    rollout_id: str,
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[list[AuditEventResponse]]:
    """Get audit events for a firmware rollout."""
    events = await coordinator.get_rollout_events(rollout_id)
    return envelope(events)


@router.post(
    "/rollouts/{rollout_id}/rollback",
    response_model=ApiResponse[RollbackResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def create_rollback(
    rollout_id: str,
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[RollbackResponse]:
    """Get rollback info for a completed/failed rollout."""
    result = await coordinator.create_rollback(rollout_id)
    if result["status"] == "error":
        _raise_rollout_error(result)
    # Project the coordinator's snake_case dict into RollbackResponse so
    # CamelModel's alias generator emits camelCase keys to match the
    # frontend's Zod schema (pre-existing bug surfaced when
    # we started actually consuming rollbackNodeIds in the wizard).
    return envelope(
        RollbackResponse(
            status=result["status"],
            message=result["message"],
            rollback_node_ids=result.get("rollback_node_ids", []),
            original_firmware_targets=result.get("original_firmware_targets", {}),
            from_version_available=result.get("from_version_available", True),
        )
    )
