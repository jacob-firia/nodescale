# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""API routes for bulk commissioning feature."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.core.auth.roles import Role

if TYPE_CHECKING:
    from src.core.commissioning.use_cases.services.bulk_commissioning_service import BulkCommissioningService

from src.api.dependencies import get_bulk_commissioning_service, get_command_service
from src.api.schemas import BulkInstallParamsRequest  # noqa: TC001
from src.core.commissioning.use_cases.schemas import (
    BulkCommissioningJobResponse,
    BulkCommissioningJobSummary,
    CancelJobResponse,
    CreateJobResponse,
    JobListResponse,
    JobStatus,
)
from src.core.devices.use_cases.commands.command import Command
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.server.request_context import get_actor, get_auth_source, get_client_ip

router = APIRouter()


@router.post(
    "/bulk/set-install-params", response_model=ApiResponse[CreateJobResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def create_install_params_job(
    request: BulkInstallParamsRequest,
    command_service=Depends(get_command_service),
) -> ApiResponse[CreateJobResponse]:
    """Create a bulk commissioning job via CommandService.

    Routes through CommandService so the job is tracked in the CommandRing
    audit trail. Use GET /bulk/jobs/{job_id} to monitor progress.
    """
    if not request.node_ids:
        raise ApiError(
            status=400,
            title="Bad Request",
            detail="node_ids cannot be empty",
            type_uri="urn:problem-type:validation-error",
        )

    if not request.install_params:
        raise ApiError(
            status=400,
            title="Bad Request",
            detail="install_params cannot be empty",
            type_uri="urn:problem-type:validation-error",
        )

    command = Command(
        command_id=uuid4(),
        created_at=datetime.now(tz=UTC),
        finished_at=None,
        kind=CommandKind.COMMISSION,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.COMMISSIONING_WIZARD,
        source_actor=get_actor(),
        client_ip=get_client_ip(),
        auth_source=get_auth_source(),
        target_set=tuple(request.node_ids),
        parameters={
            "install_params": request.install_params,
            "timeout_seconds": request.timeout_seconds,
        },
        status=CommandStatus.PENDING,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )

    handle = command_service.execute_command(command)
    if handle.initial_status == CommandStatus.FAILED:
        raise ApiError(
            status=500,
            title="Commissioning Failed",
            detail=f"Handler returned FAILED status for job {handle.command_id}",
            type_uri="urn:problem-type:command-handler-failure",
        )

    return envelope(
        CreateJobResponse(
            job_id=str(handle.command_id),
            status=JobStatus.PENDING,
            message=f"Created bulk commissioning job with {len(request.node_ids)} tasks",
        )
    )


@router.get(
    "/bulk/jobs/{job_id}",
    response_model=ApiResponse[BulkCommissioningJobResponse],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_job_status(
    job_id: str,
    bulk_commissioning_service: BulkCommissioningService = Depends(get_bulk_commissioning_service),
) -> ApiResponse[BulkCommissioningJobResponse]:
    """Get detailed status of a bulk commissioning job."""
    job = bulk_commissioning_service.get_job(job_id)

    if not job:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Bulk commissioning job '{job_id}' not found",
            type_uri="urn:problem-type:job-not-found",
        )

    return envelope(
        BulkCommissioningJobResponse(
            job_id=job.job_id,
            status=job.status,
            created_at=job.created_at,
            started_at=job.started_at,
            completed_at=job.completed_at,
            install_params=job.install_params,
            total_tasks=job.total_tasks,
            completed_tasks=job.completed_tasks,
            failed_tasks=job.failed_tasks,
            progress_percent=job.progress_percent,
            tasks=job.tasks,
        )
    )


@router.post(
    "/bulk/jobs/{job_id}/cancel", response_model=ApiResponse[CancelJobResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def cancel_job(
    job_id: str,
    command_service=Depends(get_command_service),
) -> ApiResponse[CancelJobResponse]:
    """Cancel a bulk commissioning job.

    Jobs can only be cancelled if they are pending or in progress.
    """
    from uuid import UUID

    try:
        cmd_id = UUID(job_id)
    except ValueError as exc:
        raise ApiError(
            status=400,
            title="Invalid Job ID",
            detail=f"'{job_id}' is not a valid UUID",
            type_uri="urn:problem-type:invalid-job-id",
        ) from exc

    result = command_service.cancel(cmd_id)

    if result.cancelled:
        return envelope(
            CancelJobResponse(
                job_id=job_id,
                status=JobStatus.CANCELLED,
                message="Job cancelled successfully",
            )
        )

    msg = result.message or ""
    if "not found" in msg or "expired" in msg:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Bulk commissioning job '{job_id}' not found",
            type_uri="urn:problem-type:job-not-found",
        )
    if "terminal" in msg:
        raise ApiError(
            status=422,
            title="Unprocessable",
            detail=f"Commissioning job '{job_id}' is already in a terminal state",
            type_uri="urn:problem-type:job-terminal",
        )
    raise ApiError(
        status=409,
        title="Conflict",
        detail=f"Commissioning job '{job_id}' cannot be cancelled: {msg}",
        type_uri="urn:problem-type:job-not-cancellable",
    )


@router.get("/bulk/jobs", response_model=ApiResponse[JobListResponse], dependencies=[min_role(Role.VIEWER)])
async def list_jobs(
    bulk_commissioning_service: BulkCommissioningService = Depends(get_bulk_commissioning_service),
) -> ApiResponse[JobListResponse]:
    """List all bulk commissioning jobs."""
    jobs = bulk_commissioning_service.get_all_jobs()

    summaries = [
        BulkCommissioningJobSummary(
            job_id=job.job_id,
            status=job.status,
            created_at=job.created_at,
            total_tasks=job.total_tasks,
            completed_tasks=job.completed_tasks,
            failed_tasks=job.failed_tasks,
            progress_percent=job.progress_percent,
        )
        for job in jobs
    ]

    # Sort by created_at descending (newest first)
    summaries.sort(key=lambda j: j.created_at, reverse=True)

    return envelope(
        JobListResponse(
            jobs=summaries,
            total_count=len(summaries),
        )
    )
