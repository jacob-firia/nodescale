# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Bulk job exceptions.

These are business-layer exceptions. The API layer catches them and converts
them to HTTP responses.
"""


class BulkJobError(Exception):
    """Base exception for bulk job operations."""


class BulkJobNotFoundError(BulkJobError):
    """Bulk job not found."""

    def __init__(self, job_id: str):
        self.job_id = job_id
        super().__init__(f"Bulk job not found: {job_id}")


class BulkJobAlreadyFinishedError(BulkJobError):
    """Raised when a bulk job cannot be cancelled because it has already finished."""

    def __init__(self, job_id: str, status: str = "") -> None:
        self.job_id = job_id
        self.status = status
        detail = f"Job '{job_id}' cannot be cancelled"
        if status:
            detail += f" (status: {status})"
        super().__init__(detail)
