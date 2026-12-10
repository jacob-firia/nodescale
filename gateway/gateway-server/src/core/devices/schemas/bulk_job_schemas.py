# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request and response bodies of the fleet bulk jobs every product runs.

A bulk job writes one change to many devices and is tracked as one command.
The property batch request and the job-started response live here, apart from
any device kind's schemas, because the core's own bulk property route serves
them. The response carries the job id, status, message and property batch; a
pack that runs job kinds of its own adds their fields on a subclass, given in
the ``bulk_job`` slot of ``PackRegistration.response_models``, and the core's
route answers with that model, leaving those fields null for a property job.
"""

from __future__ import annotations

__all__ = ["BulkJobResponse", "BulkSetPropertiesRequest"]

from typing import Any, Optional

from pydantic import Field

from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.core.shared.bulk_jobs.state import JobStatus
from src.core.shared.schemas.camel_model import CamelModel


class BulkSetPropertiesRequest(CamelModel):
    """Request body for POST /nodes/bulk/properties."""

    device_ids: list[str] = Field(..., min_length=1, description="List of node/device IDs to update")
    properties: dict[str, dict[str, Any]] = Field(
        ...,
        description=(
            "Property batch {featureSet: {prop: value}} written to every target. "
            "Every property must be fleet-writable: RW_NV, not owned by another "
            "command, and not read-only. A refusal names the property and the reason."
        ),
    )
    source_kind: Optional[SourceKind] = Field(None, description="Who is writing. Defaults to 'operator'.")
    source_subsystem: Optional[SourceSubsystem] = Field(
        None,
        description=(
            "Which surface is writing, for the audit trail. Defaults to the fleet "
            "wizard, which is what the UI is; a non-UI caller should name itself so "
            "its writes are not filed as someone else's."
        ),
    )


class BulkJobResponse(CamelModel):
    """Response for bulk operation initiation."""

    job_id: str = Field(..., description="Unique job identifier")
    status: JobStatus = Field(..., description="Job status")
    message: str = Field(..., description="Human-readable status message")
    properties: Optional[dict[str, dict[str, Any]]] = Field(
        None, description="Property batch (set_properties jobs only; None for mode jobs)"
    )
