# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The health and readiness checks: no auth, no dependencies.

``GET /api/health`` reports the services that failed to start (the
lifespan's ``ServiceRegistry``), or that startup has not finished;
``GET /api/health/ready`` checks the database answers.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

router = APIRouter()


@router.get("/api/health")
async def health_check(request: Request) -> dict[str, Any]:
    registry = getattr(request.app.state, "service_registry", None)
    if registry is None:
        return {"status": "starting"}

    degraded = registry.failed
    return {
        "status": "degraded" if degraded else "ok",
        **({"degraded": degraded} if degraded else {}),
    }


# Readiness check (no auth) — verifies DB connectivity
@router.get("/api/health/ready")
async def readiness_check(response: Response) -> dict[str, Any]:
    from sqlalchemy import text

    from src.infrastructure.database.session import get_session_local

    checks: dict[str, str] = {}
    try:
        session_local = get_session_local()
        db = session_local()
        try:
            db.execute(text("SELECT 1"))
        finally:
            db.close()
    except Exception as exc:  # noqa: BLE001
        checks["database"] = str(exc)

    if checks:
        response.status_code = 503
        return {"status": "not_ready", "checks": checks}

    return {"status": "ready"}
