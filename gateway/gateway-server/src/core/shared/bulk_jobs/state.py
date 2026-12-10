# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Generic state models for bulk job orchestration.

Provides domain-agnostic BulkJob and BulkTask dataclasses that track
ephemeral in-memory state during multi-target operations. Features store
domain-specific payload in the ``config`` dict.

Used by: firmware rollouts, a pack's fleet commands, commissioning bulk.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime  # noqa: TC003 — used at runtime in field types
from enum import Enum
from typing import Any, Optional

from src.core.shared.clock import now


class TaskStatus(str, Enum):
    """Status of an individual task within a bulk job."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class JobStatus(str, Enum):
    """Status of a bulk job."""

    PENDING = "pending"
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_TASK_STATUSES: frozenset[TaskStatus] = frozenset(
    {
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.SKIPPED,
        TaskStatus.CANCELLED,
    }
)

TERMINAL_JOB_STATUSES: frozenset[JobStatus] = frozenset(
    {
        JobStatus.COMPLETED,
        JobStatus.PARTIAL,
        JobStatus.FAILED,
        JobStatus.CANCELLED,
    }
)


@dataclass
class BulkTask:
    """State for a single target within a bulk job.

    Tracks lifecycle timestamps and error information.
    The ``target_id`` is domain-agnostic (node ID, device ID, etc.).
    """

    target_id: str
    status: TaskStatus = TaskStatus.PENDING
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    @property
    def is_terminal(self) -> bool:
        """True if the task is in a terminal state."""
        return self.status in TERMINAL_TASK_STATUSES

    def mark_started(self) -> None:
        """Transition task to IN_PROGRESS."""
        self.status = TaskStatus.IN_PROGRESS
        self.started_at = now()

    def mark_completed(self) -> None:
        """Transition task to COMPLETED."""
        self.status = TaskStatus.COMPLETED
        self.completed_at = now()

    def mark_failed(self, message: str) -> None:
        """Transition task to FAILED with an error message."""
        self.status = TaskStatus.FAILED
        self.error_message = message
        self.completed_at = now()


@dataclass
class BulkJob:
    """State for a bulk operation targeting multiple devices.

    Domain-specific payload lives in ``config``. The generic state
    machinery (counts, progress, cancellation, final status) is
    handled here so feature code can focus on orchestration.
    """

    job_id: str
    config: dict[str, Any]
    tasks: dict[str, BulkTask]
    status: JobStatus = JobStatus.PENDING
    created_at: datetime = field(default_factory=lambda: now())
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    timeout_seconds: Optional[int] = None
    user: str = "system"
    source: Any = None  # Reserved for caller metadata

    # -- Factory ----------------------------------------------------------

    @classmethod
    def create(
        cls,
        job_id: str,
        target_ids: list[str],
        config: dict[str, Any],
        timeout_seconds: Optional[int] = None,
        user: str = "system",
    ) -> BulkJob:
        """Build a new job with PENDING tasks for each target."""
        tasks = {tid: BulkTask(target_id=tid) for tid in target_ids}
        return cls(
            job_id=job_id,
            config=config,
            tasks=tasks,
            timeout_seconds=timeout_seconds,
            user=user,
        )

    # -- Count properties -------------------------------------------------

    @property
    def total_count(self) -> int:
        """Total number of tasks in the job."""
        return len(self.tasks)

    @property
    def pending_count(self) -> int:
        return sum(1 for t in self.tasks.values() if t.status == TaskStatus.PENDING)

    @property
    def in_progress_count(self) -> int:
        return sum(1 for t in self.tasks.values() if t.status == TaskStatus.IN_PROGRESS)

    @property
    def completed_count(self) -> int:
        return sum(1 for t in self.tasks.values() if t.status == TaskStatus.COMPLETED)

    @property
    def failed_count(self) -> int:
        return sum(1 for t in self.tasks.values() if t.status == TaskStatus.FAILED)

    @property
    def skipped_count(self) -> int:
        return sum(1 for t in self.tasks.values() if t.status == TaskStatus.SKIPPED)

    @property
    def cancelled_count(self) -> int:
        return sum(1 for t in self.tasks.values() if t.status == TaskStatus.CANCELLED)

    # -- Derived state ----------------------------------------------------

    @property
    def is_complete(self) -> bool:
        """True if every task is in a terminal state."""
        return all(t.is_terminal for t in self.tasks.values())

    @property
    def progress_percent(self) -> float:
        """Percentage of tasks in a terminal state (0.0 -- 100.0)."""
        if not self.tasks:
            return 100.0
        terminal = sum(1 for t in self.tasks.values() if t.is_terminal)
        return (terminal / len(self.tasks)) * 100

    # -- Mutations --------------------------------------------------------

    def cancel(self) -> int:
        """Cancel all non-terminal tasks. Returns count of newly cancelled tasks."""
        count = 0
        for task in self.tasks.values():
            if not task.is_terminal:
                task.status = TaskStatus.CANCELLED
                task.completed_at = now()
                count += 1
        self.status = JobStatus.CANCELLED
        self.completed_at = now()
        return count

    def compute_final_status(self) -> JobStatus:
        """Determine the job-level status based on task outcomes.

        Returns IN_PROGRESS if any tasks are still running. Otherwise:
        - COMPLETED: all tasks completed (or skipped)
        - FAILED: all non-skipped tasks failed
        - PARTIAL: mix of completed and failed/cancelled
        - CANCELLED: all tasks cancelled
        """
        if not self.is_complete:
            return JobStatus.IN_PROGRESS

        if not self.tasks:
            return JobStatus.COMPLETED

        c = self.completed_count
        f = self.failed_count
        ca = self.cancelled_count

        # All cancelled
        if ca > 0 and c == 0 and f == 0:
            return JobStatus.CANCELLED

        # Pure success (completed + skipped only)
        if f == 0 and ca == 0:
            return JobStatus.COMPLETED

        # Pure failure (failed + skipped only)
        if c == 0 and ca == 0:
            return JobStatus.FAILED

        # Mix of outcomes
        return JobStatus.PARTIAL
