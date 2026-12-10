# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Development endpoints every product serves: drive the mesh and the mock fleet.

These endpoints are only available when DEV_ENABLE_DEV_ENDPOINTS=true. They
let a test poll, advertise and force reads on demand, and wait on an
observable instead of sleeping. A pack's own dev endpoints ride its
``dev_routers``.
"""

import logging
import math
from collections.abc import Iterable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from src.api.authz import Role, min_role
from src.api.dependencies import get_mesh_service, get_mocknet_manager
from src.api.routers.dev_mocknet_routes import build_mocknet_router
from src.api.routers.dev_sync_routes import router as dev_sync_router
from src.api.routers.dev_wsbrd_routes import router as dev_wsbrd_router
from src.api.schemas.dev import ForceReadRequest, ForceReadResponse, WaitForResponse
from src.api.schemas.dev_requests import WaitForRequest
from src.composition.response_models import composed_response_model
from src.core.shared.clock import sleep
from src.infrastructure.response.envelope import ApiResponse, envelope

log = logging.getLogger(__name__)

# The routes of this module; ``build_dev_router`` mounts them with the others.
_routes = APIRouter()


# =====================================================================
# Endpoints
# =====================================================================


@_routes.post("/poll")
async def trigger_poll(
    mesh_service: Any = Depends(get_mesh_service),
) -> dict[str, Any]:
    """Trigger one immediate mesh poll cycle.

    Used by the frontend e2e test harness for deterministic clock control.
    Eliminates the 5-second polling wait in tests.

    Also reports which nodes did **not** answer this cycle, in
    ``unresponsive``. A CoAP poll can time out under load, and a caller that
    treats "the poll returned" as "my property landed" then reads the
    pre-poll value and fails against it. Success is per node — a node
    answered iff its ``response_count`` advanced — so the harness can retry
    the one node it cares about instead of guessing or polling blind.

    Nodes that registered *during* this cycle are not reported: they have no
    prior count to compare against, so there is nothing to conclude.
    """
    before = {node.mac: node.response_count for node in mesh_service.get_discovered_nodes()}
    polled = await mesh_service.poll_once()
    unresponsive = [
        node.mac
        for node in mesh_service.get_discovered_nodes()
        if node.mac in before and node.response_count == before[node.mac]
    ]
    return {"success": True, "polled": polled, "unresponsive": unresponsive}


@_routes.post("/advertise")
async def trigger_advertise(
    mesh_service: Any = Depends(get_mesh_service),
) -> dict[str, Any]:
    """Trigger one multicast advertisement (node discovery).

    Used by the frontend e2e test harness to ensure mock nodes
    register with the gateway before polling.
    """
    await mesh_service.advertise_once()
    return {"success": True}


@_routes.post("/process-bulk-jobs")
async def trigger_process_bulk_jobs(request: Request) -> dict[str, Any]:
    """Run one bulk-job processing iteration immediately.

    Used by the frontend e2e test harness to flush pending bulk tasks
    without waiting the 10s orchestration loop interval.
    """
    orchestrator = getattr(request.app.state, "bulk_orchestrator", None)
    if orchestrator is None:
        return {"success": False, "reason": "orchestrator not available"}
    await orchestrator._process_bulk_jobs()
    return {"success": True}


@_routes.post("/force-read/{mac}", response_model=ApiResponse[ForceReadResponse])
async def force_read(
    mac: str,
    request_body: ForceReadRequest,
    mesh_service: Any = Depends(get_mesh_service),
) -> ApiResponse[ForceReadResponse]:
    """Enqueue a force-report for the next poll of ``mac``.

    Bypasses the firmware deadband for the specified properties on one poll
    cycle. Useful for calibration flows that need full-precision values from
    deadband-suppressed properties (e.g. ``envsns.air_temp/humidity``).

    Targets are sent as ``{feature_name: [property_name, ...]}``; unknown
    feature/property names are silently dropped server-side. Multiple calls
    for the same MAC coalesce until the next poll drains the entry.

    Example::

        POST /api/v1/dev/force-read/AA:BB:CC:DD:EE:FF
        {"targets": {"envsns": ["air_temp", "humidity"]}}
    """
    if not mesh_service.enqueue_force_read(mac, request_body.targets):
        return envelope(
            ForceReadResponse(
                mac=mac,
                queued={},
                message="OnDemandReadQueue not configured on this gateway",
            )
        )
    log.info("dev: queued force-read for %s: %s", mac, request_body.targets)
    return envelope(
        ForceReadResponse(
            mac=mac,
            queued=request_body.targets,
            message="Queued; will be force-reported on the next poll cycle for this node.",
        )
    )


def _values_equal(observed: Any, expected: Any, tolerance: float | None = None) -> bool:
    """Loose equality for wait-for: exact match, else case-insensitive string match.

    With a ``tolerance``, numeric observables match within that band instead —
    a device settles a little either side of where it was sent, and the
    reading carries sensor noise on top, so an exact compare on such a reading
    waits until the timeout and then reports no match.
    """
    if tolerance is not None:
        try:
            return abs(float(observed) - float(expected)) <= tolerance
        except (TypeError, ValueError):
            return False
    if observed == expected:
        return True
    return str(observed).lower() == str(expected).lower()


async def _observe(request: Request, target: str, field: str, *, force_check: bool) -> Any:
    """Read one observable of a target a pack adds, from the observer the pack set.

    The pack puts an awaitable taking the field and ``force_check`` on
    ``app.state.wait_for_<target>``. A product whose packs add no target still
    waits on nodes; only a target with no observer answers 503.
    """
    component = f"wait_for_{target}"
    observe = getattr(request.app.state, component, None)
    if observe is None:
        raise HTTPException(status_code=503, detail=f"Component {component!r} is not initialized")
    return await observe(field, force_check=force_check)


async def _wait_for(request_body: WaitForRequest, request: Request, mesh_service: Any, manager: Any) -> WaitForResponse:
    """Drive, read and compare until the observable matches or the attempts run out."""
    model = type(request_body)
    target = request_body.target
    field = request_body.field
    allowed = model.observables.get(target)
    if allowed is None:
        raise HTTPException(
            status_code=400,
            detail=f"target {target!r} is not supported; expected one of {sorted(model.observables)}",
        )
    if field not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"field {field!r} is not supported for target {target!r}; expected one of {sorted(allowed)}",
        )

    max_attempts = max(1, math.ceil(request_body.timeout_seconds / request_body.poll_interval_seconds))
    observed: Any = None
    matched = False
    attempts = 0

    while attempts < max_attempts:
        if target not in model.node_targets:
            observed = await _observe(request, target, field, force_check=request_body.force_check)
        else:
            device_id = request_body.device_id
            if not device_id:
                raise HTTPException(status_code=400, detail=f"device_id is required for target {target!r}")
            if request_body.drive_poll:
                await mesh_service.poll_once()
            try:
                observed = manager.get_node_info(device_id).get(field)
            except ValueError as e:
                raise HTTPException(status_code=404, detail=str(e)) from e

        attempts += 1
        if _values_equal(observed, request_body.equals, request_body.tolerance):
            matched = True
            break
        if attempts < max_attempts:
            await sleep(request_body.poll_interval_seconds)

    return WaitForResponse(
        matched=matched,
        target=target,
        field=field,
        expected=str(request_body.equals),
        observed=None if observed is None else str(observed),
        attempts=attempts,
    )


def _add_wait_for_route(router: APIRouter, model: type[WaitForRequest]) -> None:
    """Mount POST /wait-for taking ``model``, the product's wait-for request."""

    async def wait_for(
        request_body: model,  # type: ignore[valid-type]
        request: Request,
        mesh_service: Any = Depends(get_mesh_service),
        manager: Any = Depends(get_mocknet_manager),
    ) -> ApiResponse[WaitForResponse]:
        """Poll a deterministic observable until it matches the expected value (dev/test only).

        Removes the manual drive → poll → read loop: each attempt optionally
        drives the system (a mesh poll for a node; a fresh check of its source
        for a target a pack observes), reads the observable, and compares.
        Returns a compact matched/observed signal.
        """
        return envelope(await _wait_for(request_body, request, mesh_service, manager))

    router.add_api_route("/wait-for", wait_for, methods=["POST"], response_model=ApiResponse[WaitForResponse])


def build_dev_router(packs: Iterable[Any] = ()) -> APIRouter:
    """The dev routes, with the models the product's packs give the ones they extend.

    Every dev route, the included ones too, is the owner's: they reset state,
    inject faults and drive the mock fleet.
    """
    router = APIRouter(prefix="/api/v1/dev", tags=["Development"], dependencies=[min_role(Role.OWNER)])
    # The MockNet routes, under their own /mocknet prefix.
    router.include_router(build_mocknet_router(packs))
    # Seeded sync-divergence fixture (prefix /sync, so /api/v1/dev/sync/*).
    router.include_router(dev_sync_router)
    # The mock-mode wsbrd stand-in behind the Wi-SUN card (/api/v1/dev/wsbrd).
    router.include_router(dev_wsbrd_router)
    router.include_router(_routes)
    _add_wait_for_route(router, composed_response_model(packs, "wait_for", WaitForRequest))
    return router


#: The dev routes of a product whose packs extend none of their models.
router = build_dev_router()
