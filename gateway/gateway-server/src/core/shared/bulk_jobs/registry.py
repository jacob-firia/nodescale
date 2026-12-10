# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory registry for managing bulk jobs.

Provides thread-safe storage, lookup, and lifecycle management for
``BulkJob`` instances. Terminal jobs are cleaned up after a configurable TTL.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Optional

from src.core.shared.clock import now

from .state import TERMINAL_JOB_STATUSES, BulkJob


class JobRegistry:
    """Manages a collection of bulk jobs with TTL-based cleanup."""

    def __init__(self, ttl_hours: int = 24) -> None:
        self._jobs: dict[str, BulkJob] = {}
        self._ttl = timedelta(hours=ttl_hours)

    def add(self, job: BulkJob) -> None:
        """Register a new job in the registry."""
        self._jobs[job.job_id] = job

    def get(self, job_id: str) -> Optional[BulkJob]:
        """Retrieve a job by ID, or ``None`` if not found."""
        return self._jobs.get(job_id)

    def list_active(self) -> list[BulkJob]:
        """Return jobs that are not in a terminal status."""
        return [job for job in self._jobs.values() if job.status not in TERMINAL_JOB_STATUSES]

    def list_all(self) -> list[BulkJob]:
        """Return all jobs, sorted by ``created_at`` descending (newest first)."""
        return sorted(
            self._jobs.values(),
            key=lambda j: j.created_at,
            reverse=True,
        )

    def cancel(self, job_id: str) -> Optional[BulkJob]:
        """Cancel a job. Returns the cancelled job, or ``None`` if not found or already terminal."""
        job = self._jobs.get(job_id)
        if job is None:
            return None
        if job.status in TERMINAL_JOB_STATUSES:
            return None
        job.cancel()
        return job

    def cleanup(self) -> int:
        """Remove terminal jobs older than the TTL. Returns count of jobs removed."""
        current_time = now()
        to_remove: list[str] = []

        for job_id, job in self._jobs.items():
            if job.status in TERMINAL_JOB_STATUSES:
                age = current_time - job.created_at
                if age > self._ttl:
                    to_remove.append(job_id)

        for job_id in to_remove:
            del self._jobs[job_id]

        return len(to_remove)
