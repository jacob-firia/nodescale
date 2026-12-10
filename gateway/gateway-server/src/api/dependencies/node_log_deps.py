# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node-log FastAPI dependencies."""

from typing import Any

from fastapi import Request

from src.infrastructure.errors import ApiError


async def get_node_log(request: Request) -> tuple[Any, Any]:
    """``(NodeLogService, NodeLogReader)`` from app.state; 503 when the node log did not start."""
    service = getattr(request.app.state, "node_log_service", None)
    if service is None:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail="The node log is not running on this gateway",
            type_uri="urn:problem-type:service-unavailable",
        )
    return service, getattr(request.app.state, "node_log_reader", None)
