# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI exception handlers — formats RFC 9457 ProblemDetail responses.

Registered in the composition root (app.py). Catches ApiError, HTTPException,
RequestValidationError, and unhandled Exception, producing consistent JSON
error responses. Each handler records errors to the centralized ErrorStore.
"""

import logging
import time
import traceback

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity
from src.infrastructure.server.request_context import get_request_id

from .base_exceptions import ApiError, ProblemDetail
from .error_store import get_error_store

log = logging.getLogger(__name__)


def _status_to_severity(status: int) -> Severity:
    """Map HTTP status code to error severity."""
    if status >= 500:
        return Severity.HIGH
    if status == 429:
        return Severity.MEDIUM
    return Severity.LOW


def _extract_component(path: str) -> str:
    """Extract feature name from request path: /api/v1/{feature}/... → feature."""
    parts = path.strip("/").split("/")
    # /api/v1/{feature}/...
    if len(parts) >= 3 and parts[0] == "api":
        return parts[2]
    return "unknown"


def _record_error(
    *,
    request: Request,
    status: int,
    error_code: str,
    message: str,
    request_id: str,
    severity: Severity | None = None,
    exc: BaseException | None = None,
) -> None:
    """Record an error to the ErrorStore if initialized."""
    store = get_error_store()
    if store is None:
        return

    sev = severity if severity is not None else _status_to_severity(status)

    tb_lines: list[str] = []
    if exc is not None:
        tb_lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
        tb_lines = tb_lines[-20:]

    record = ErrorRecord(
        timestamp=time.time(),
        error_code=error_code,
        severity=sev,
        component=_extract_component(str(request.url.path)),
        message=message[:500],
        request_id=request_id,
        traceback_lines=tb_lines,
        context={"method": request.method, "path": str(request.url.path)},
    )
    store.record(record)


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    """Handle ApiError exceptions.

    Returns RFC 9457 Problem Details response with application/problem+json
    content type.
    """
    request_id = get_request_id()
    problem = exc.to_problem_detail(request_id)

    _record_error(
        request=request,
        status=exc.status,
        error_code=exc.type_uri,
        message=exc.detail or exc.title,
        request_id=request_id,
        exc=exc,
    )

    return JSONResponse(
        status_code=exc.status,
        content=problem.model_dump(exclude_none=True),
        media_type="application/problem+json",
        headers={"X-Request-ID": request_id},
    )


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Handle FastAPI HTTPException as RFC 9457 Problem Details.

    Converts standard HTTPException to Problem Details format for
    consistent error responses.
    """
    request_id = get_request_id()

    # Map common status codes to titles
    status_titles = {
        400: "Bad Request",
        401: "Unauthorized",
        403: "Forbidden",
        404: "Not Found",
        405: "Method Not Allowed",
        409: "Conflict",
        422: "Unprocessable Entity",
        500: "Internal Server Error",
        502: "Bad Gateway",
        503: "Service Unavailable",
    }

    problem = ProblemDetail(
        type="about:blank",
        title=status_titles.get(exc.status_code, "Error"),
        status=exc.status_code,
        detail=str(exc.detail) if exc.detail else None,
        instance=str(request.url.path),
        request_id=request_id,
    )

    _record_error(
        request=request,
        status=exc.status_code,
        error_code=f"HTTP_{exc.status_code}",
        message=str(exc.detail) if exc.detail else status_titles.get(exc.status_code, "Error"),
        request_id=request_id,
        exc=exc,
    )

    return JSONResponse(
        status_code=exc.status_code,
        content=problem.model_dump(exclude_none=True),
        media_type="application/problem+json",
        headers={"X-Request-ID": request_id},
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Handle Pydantic validation errors as RFC 9457 Problem Details.

    Includes validation errors in the response for debugging.
    """
    request_id = get_request_id()

    # Format validation errors for response
    errors = []
    for error in exc.errors():
        loc = ".".join(str(x) for x in error["loc"])
        errors.append(
            {
                "field": loc,
                "message": error["msg"],
                "type": error["type"],
            }
        )

    problem = ProblemDetail(
        type="urn:problem-type:validation-error",
        title="Validation Error",
        status=422,
        detail="Request validation failed",
        instance=str(request.url.path),
        request_id=request_id,
        errors=errors if errors else None,
    )

    _record_error(
        request=request,
        status=422,
        error_code="validation_error",
        message="Request validation failed",
        request_id=request_id,
        severity=Severity.LOW,
        exc=exc,
    )

    return JSONResponse(
        status_code=422,
        content=problem.model_dump(exclude_none=True),
        media_type="application/problem+json",
        headers={"X-Request-ID": request_id},
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler for unhandled exceptions.

    Returns a generic 500 ProblemDetail and records as CRITICAL severity.
    """
    request_id = get_request_id()

    log.critical(
        "Unhandled exception on %s %s: %s",
        request.method,
        request.url.path,
        exc,
        exc_info=exc,
    )

    problem = ProblemDetail(
        type="urn:problem-type:internal-error",
        title="Internal Server Error",
        status=500,
        detail="An unexpected error occurred",
        instance=str(request.url.path),
        request_id=request_id,
    )

    _record_error(
        request=request,
        status=500,
        error_code=type(exc).__name__,
        message=str(exc),
        request_id=request_id,
        severity=Severity.CRITICAL,
        exc=exc,
    )

    return JSONResponse(
        status_code=500,
        content=problem.model_dump(exclude_none=True),
        media_type="application/problem+json",
        headers={"X-Request-ID": request_id},
    )
