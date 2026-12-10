# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependencies for bulk commissioning feature."""

from __future__ import annotations

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.commissioning.use_cases.services.bulk_commissioning_service import BulkCommissioningService


def get_bulk_commissioning_service(request: Request) -> BulkCommissioningService:
    """Get bulk commissioning service from app state.

    Raises:
        ApiError(503): if the service is not initialized.
    """
    return _resolve_from_state(request, "bulk_commissioning_service", BulkCommissioningService)
