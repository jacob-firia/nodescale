# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Outbound connector FastAPI dependency."""

from typing import Any

from fastapi import Request

from src.infrastructure.errors import ApiError


async def get_connector(request: Request) -> Any:
    """The ConnectorService from app.state; 503 when the connector did not start."""
    service = getattr(request.app.state, "connector", None)
    if service is None:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail="The outbound connector is not running on this gateway",
            type_uri="urn:problem-type:service-unavailable",
        )
    return service
