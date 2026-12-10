# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commissioning feature dependencies for FastAPI Depends injection."""

from typing import Any

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from src.core.commissioning.use_cases.services.commissioning_service import CommissioningService
from src.infrastructure.database import get_db


def get_commissioning_service(
    db: Session = Depends(get_db),
) -> CommissioningService:
    """Factory for CommissioningService dependency.

    Args:
        db: Database session from core dependencies

    Returns:
        CommissioningService instance
    """
    return CommissioningService(db=db)


async def get_commissioning_summary_contributions(request: Request) -> tuple[Any, ...]:
    """The packs' additions to the commissioning summary (``PackServices.commissioning_summary_contributions``).

    Empty before the lifespan has run them, and for a product whose packs add
    none: the summary is then the core's alone.
    """
    return getattr(request.app.state, "commissioning_summary_contributions", ())
