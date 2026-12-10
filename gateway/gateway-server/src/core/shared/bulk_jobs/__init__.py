# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Bulk job state models.

Generic state tracking for multi-target operations (firmware rollouts,
fleet commands, bulk commissioning). Domain-specific payload is stored
in ``BulkJob.config``.
"""

from .event_log import AuditEvent, EventLog
from .registry import JobRegistry
from .state import (
    TERMINAL_JOB_STATUSES,
    TERMINAL_TASK_STATUSES,
    BulkJob,
    BulkTask,
    JobStatus,
    TaskStatus,
)

__all__ = [
    "TERMINAL_JOB_STATUSES",
    "TERMINAL_TASK_STATUSES",
    "AuditEvent",
    "BulkJob",
    "BulkTask",
    "EventLog",
    "JobRegistry",
    "JobStatus",
    "TaskStatus",
]
