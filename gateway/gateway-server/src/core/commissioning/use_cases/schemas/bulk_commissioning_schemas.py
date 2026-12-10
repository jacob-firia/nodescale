# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic schemas for bulk commissioning feature."""

from datetime import datetime
from typing import Any, Optional

from src.core.shared.bulk_jobs.state import JobStatus, TaskStatus
from src.core.shared.schemas.camel_model import CamelModel


class BulkCommissioningTaskState(CamelModel):
    """State of an individual bulk commissioning task."""

    node_id: str
    status: TaskStatus = TaskStatus.PENDING
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    retry_count: int = 0


class BulkCommissioningJobState(CamelModel):
    """State of a bulk commissioning job."""

    job_id: str
    status: JobStatus = JobStatus.PENDING
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    install_params: dict[str, Any]
    tasks: list[BulkCommissioningTaskState]
    timeout_seconds: int = 1800
    # Who asked for this job, carried from the originating Command's
    # source_actor so each node the job commissions can be attributed to a
    # person rather than to "the system". "unknown" matches what request
    # context reports for an unauthenticated call, so the audit row is honest
    # about not knowing instead of inventing an actor.
    actor: str = "unknown"

    @property
    def total_tasks(self) -> int:
        return len(self.tasks)

    @property
    def completed_tasks(self) -> int:
        return sum(1 for t in self.tasks if t.status in [TaskStatus.COMPLETED, TaskStatus.FAILED])

    @property
    def failed_tasks(self) -> int:
        return sum(1 for t in self.tasks if t.status == TaskStatus.FAILED)

    @property
    def progress_percent(self) -> float:
        if not self.tasks:
            return 100.0
        return (self.completed_tasks / self.total_tasks) * 100


class BulkCommissioningJobResponse(CamelModel):
    """Response containing bulk commissioning job details."""

    job_id: str
    status: JobStatus
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    install_params: dict[str, Any]
    total_tasks: int
    completed_tasks: int
    failed_tasks: int
    progress_percent: float
    tasks: list[BulkCommissioningTaskState]


class BulkCommissioningJobSummary(CamelModel):
    """Summary of a bulk commissioning job for list views."""

    job_id: str
    status: JobStatus
    created_at: datetime
    total_tasks: int
    completed_tasks: int
    failed_tasks: int
    progress_percent: float


class CreateJobResponse(CamelModel):
    """Response when creating a new bulk commissioning job."""

    job_id: str
    status: JobStatus
    message: str


class CancelJobResponse(CamelModel):
    """Response when cancelling a bulk commissioning job."""

    job_id: str
    status: JobStatus
    message: str


class JobListResponse(CamelModel):
    """Response containing list of bulk commissioning jobs."""

    jobs: list[BulkCommissioningJobSummary]
    total_count: int
