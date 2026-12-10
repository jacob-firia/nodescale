# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Cancel bulk job command."""

from __future__ import annotations

import logging
from typing import Any

from src.core.devices.exceptions.bulk_job_exceptions import (
    BulkJobAlreadyFinishedError,
    BulkJobNotFoundError,
)

log = logging.getLogger(__name__)


def cancel_bulk_job_command(job_id: str, orchestrator: Any) -> Any:
    """Cancel an active bulk job, returning the job object on success.

    Args:
        job_id: The unique job identifier.
        orchestrator: BulkJobOrchestrator instance.

    Returns:
        The cancelled BulkJob object.

    Raises:
        BulkJobNotFoundError: job_id doesn't match any active job.
        BulkJobAlreadyFinishedError: job exists but is in a non-cancellable state.
    """
    job = orchestrator.get_bulk_job(job_id)
    if job is None:
        raise BulkJobNotFoundError(job_id)

    cancelled = orchestrator.cancel_bulk_job(job_id)
    if not cancelled:
        raise BulkJobAlreadyFinishedError(job_id, job.status.value)

    log.info("Cancelled bulk job %s", job_id)
    return job
