# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""RFC 9457 Problem Details error classes.

ApiError and ProblemDetail — the HTTP-aware exception hierarchy.
Raised in router/ and dependencies/ only.
"""

from typing import Any, Optional

from pydantic import BaseModel, Field


class ProblemDetail(BaseModel):
    """RFC 9457 Problem Details response.

    Standard error response format with optional extensions.

    Example:
        {
            "type": "urn:problem-type:node-not-found",
            "title": "Node Not Found",
            "status": 404,
            "detail": "No node found with ID 'node-001'",
            "instance": "/api/v1/nodes/node-001",
            "request_id": "abc-123"
        }
    """

    type: str = Field(
        default="about:blank",
        description="URI reference identifying the problem type",
    )
    title: str = Field(..., description="Short human-readable summary")
    status: int = Field(..., description="HTTP status code")
    detail: Optional[str] = Field(default=None, description="Human-readable explanation specific to this occurrence")
    instance: Optional[str] = Field(default=None, description="URI reference identifying the specific occurrence")
    request_id: str = Field(..., description="Request ID for tracing")

    # Extension fields
    errors: Optional[list[dict[str, Any]]] = Field(default=None, description="Validation errors for 422 responses")


class ApiError(Exception):
    """API error exception with RFC 9457 support.

    Raise this exception in route handlers to return standardized
    error responses.

    Example:
        raise ApiError(
            status=404,
            title="Node Not Found",
            detail=f"No node found with ID '{node_id}'",
            type_uri="urn:problem-type:node-not-found",
        )
    """

    def __init__(
        self,
        status: int,
        title: str,
        detail: Optional[str] = None,
        type_uri: str = "about:blank",
        instance: Optional[str] = None,
        errors: Optional[list[Any]] = None,
    ):
        self.status = status
        self.title = title
        self.detail = detail
        self.type_uri = type_uri
        self.instance = instance
        self.errors = errors
        super().__init__(detail or title)

    def to_problem_detail(self, request_id: str) -> ProblemDetail:
        """Convert to ProblemDetail response model."""
        return ProblemDetail(
            type=self.type_uri,
            title=self.title,
            status=self.status,
            detail=self.detail,
            instance=self.instance,
            request_id=request_id,
            errors=self.errors,
        )
