# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway mesh and RCP endpoints."""

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Response

from src.api.authz.require import min_role
from src.api.dependencies import (
    get_border_router_control,
    get_mesh_service,
    get_mesh_tuning_store,
    get_meshes,
    get_radio_files,
    get_radio_firmware,
    get_radio_protocols,
    get_radio_services,
    get_wsbrd_gate,
)
from src.api.dependencies.mesh_deps import MESH_NOT_FOUND, mesh_named
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_all_configs
from src.core.devices.schemas.fleet_poll_schedule import FleetPollSchedule, MeshPollSchedule
from src.core.devices.use_cases.commands.device_actions import reset_all_mesh_stats as reset_all_mesh_stats_fn
from src.core.gateway.exceptions.gateway_exceptions import (
    MeshNotConfigurableError,
    MeshNotFoundError,
    MeshUpdateInvalidError,
    NewNetworkNeedsConfirmationError,
    RadioServiceRestartError,
)
from src.core.gateway.use_cases.commands.border_router_control import (
    increment_pan_version_command,
    increment_rpl_dodag_version_command,
)
from src.core.gateway.use_cases.commands.configure_mesh import configure_mesh, update_mesh_tuning
from src.core.gateway.use_cases.commands.reset_rcp import reset_rcp_command
from src.core.gateway.use_cases.queries.get_border_router_info import get_border_router_info
from src.core.gateway.use_cases.queries.get_join_string import get_join_string
from src.core.gateway.use_cases.queries.list_meshes import list_meshes
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    BorderRouterActionResponse,
    BorderRouterInfo,
    CoapResetEvent,
    CoapResetHistoryResponse,
    GatewayResetAllMeshStatsResponse,
    MeshJoinString,
    RCPResetRequest,
    RCPResetResponse,
)
from src.core.gateway.use_cases.schemas.mesh_config_schemas import (
    MeshConfigList,
    MeshConfigUpdate,
    MeshConfigUpdateResponse,
    MeshTuning,
    MeshTuningUpdate,
)
from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
from src.core.shared.clock import now
from src.infrastructure.config import get_settings
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store
from src.mesh.border_router.contract import JoinDatasetUnavailableError

log = logging.getLogger(__name__)

router = APIRouter()


def _epoch_dt(ts: float | None) -> datetime | None:
    """Epoch seconds -> aware UTC datetime, passing None (and 0) through."""
    return datetime.fromtimestamp(ts, tz=UTC) if ts else None


@router.get("/poll-schedule", response_model=ApiResponse[FleetPollSchedule], dependencies=[min_role(Role.VIEWER)])
async def get_fleet_poll_schedule(
    mesh: Any = Depends(get_mesh_service),
) -> ApiResponse[FleetPollSchedule]:
    """Snapshot each mesh's poll cycle (``MeshService.mesh_reports``).

    Every field is read in one breath, so a display built from this cannot show
    a reply count and a countdown from two different moments.

    A viewer may read it, like this router's other reads (``coap-resets``,
    ``meshes``): it reports counts the dashboard already renders, and the
    header dot that polls it is on every page.
    """
    return envelope(
        FleetPollSchedule(
            server_now=now(),
            meshes=[
                MeshPollSchedule(
                    mesh=report.mesh,
                    protocol=report.technology,
                    cycle_started_at=_epoch_dt(report.cycle.started_at),
                    next_cycle_at=_epoch_dt(report.cycle.next_cycle_at),
                    poll_replies=report.cycle.replies,
                    poll_targets=report.cycle.targets,
                    completed_replies=report.cycle.completed_replies,
                    completed_targets=report.cycle.completed_targets,
                    measured_period_sec=report.cycle.period_sec,
                    sweep_in_progress=report.cycle.in_progress,
                )
                for report in mesh.mesh_reports()
            ],
        )
    )


@router.post(
    "/meshes/{radio}/rcp/reset", response_model=ApiResponse[RCPResetResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def reset_rcp(
    radio: str,
    body: RCPResetRequest,
    meshes: Any = Depends(get_meshes),
    gate: WsbrdGate = Depends(get_wsbrd_gate),
) -> ApiResponse[RCPResetResponse]:
    """Restart one mesh's border-router radio: the operator's button, and the only path that does.

    Nothing in the gateway restarts a border router on its own. A restart
    costs the whole mesh a re-authentication, so it is the operator's call.
    ``{radio}`` names the radio. The body's ``mesh`` is optional and, when
    given, must name the same radio (422 otherwise). 404 when the radio runs
    no mesh.

    Restarting the Wi-SUN mesh restarts wsbrd, so that restart holds the gate
    every wsbrd operation takes: while a network size change or another reset
    holds it, this answers 409 rather than stopping the radio under it. A
    Thread mesh's radio is not wsbrd's, so its restart does not take the gate.
    """
    if not body.confirm:
        raise ApiError(
            status=400,
            title="Confirmation Required",
            detail="Confirmation required. Set confirm=true to proceed.",
            type_uri="urn:problem-type:confirmation-required",
        )
    if body.mesh is not None and body.mesh != radio:
        raise ApiError(
            status=422,
            title="Mesh Mismatch",
            detail=f"The body names mesh '{body.mesh}' but the path names radio '{radio}'; drop 'mesh' from the body.",
            type_uri="urn:problem-type:mesh-mismatch",
        )
    mesh = mesh_named(meshes, radio)
    # The mesh's border router supplies the RCP manager, so the restart
    # targets that mesh's radio whichever stack it is.
    rcp_manager = mesh.adapter.create_rcp_manager(get_settings().DEV_RCP_USE_CONTAINER)
    if mesh.technology == "wisun":
        async with gate.hold("an RCP network reset"):
            result = await reset_rcp_command(rcp_manager)
    else:
        result = await reset_rcp_command(rcp_manager)

    return envelope(RCPResetResponse(**result))


@router.get("/border-router", response_model=ApiResponse[list[BorderRouterInfo]], dependencies=[min_role(Role.VIEWER)])
async def get_border_router_endpoint(
    meshes: Any = Depends(get_meshes),
) -> ApiResponse[list[BorderRouterInfo]]:
    """The meshes this gateway runs, in radio order: each one's border router and what it can do.

    Empty when every radio is off. Read-only, so a viewer may read it, like
    this router's other reads.
    """
    return envelope(get_border_router_info(meshes))


@router.get(
    "/meshes/{radio}/join-string", response_model=ApiResponse[MeshJoinString], dependencies=[min_role(Role.OPERATOR)]
)
async def get_mesh_join_string(
    radio: str,
    response: Response,
    meshes: Any = Depends(get_meshes),
) -> ApiResponse[MeshJoinString]:
    """The string a node joins this radio's mesh with (a Thread mesh's active dataset), for an operator.

    It holds the network key, which no other route shows. So: operator or
    owner only (a viewer never gets it), read from the radio on every request and never kept,
    marked ``no-store`` so no browser or proxy keeps it either, and never
    logged. 404 when the radio runs no mesh; 409 when its mesh has no join
    string (Wi-SUN) or no network yet; 503 when the radio does not answer.
    """
    response.headers["Cache-Control"] = "no-store"
    mesh = mesh_named(meshes, radio)
    try:
        join = await get_join_string(mesh)
    except JoinDatasetUnavailableError as exc:
        raise ApiError(
            status=503 if exc.retryable else 409,
            title="Join String Unavailable",
            detail=str(exc),
            type_uri="urn:problem-type:join-string-unavailable",
        ) from None
    if join is None:
        raise ApiError(
            status=409,
            title="No Join String",
            detail=f"The {mesh.technology} mesh on radio '{radio}' has no join string; its nodes join another way.",
            type_uri="urn:problem-type:no-join-string",
        )
    return envelope(join)


@router.post(
    "/pan-version/increment",
    response_model=ApiResponse[BorderRouterActionResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def increment_pan_version(
    br_control: Any = Depends(get_border_router_control),
) -> ApiResponse[BorderRouterActionResponse]:
    """Force a Wi-SUN PAN Version increment via wsbrd (IeCustomInsert, empty payload)."""
    result = await increment_pan_version_command(br_control)
    return envelope(BorderRouterActionResponse(**result))


@router.post(
    "/rpl-dodag-version/increment",
    response_model=ApiResponse[BorderRouterActionResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def increment_rpl_dodag_version(
    br_control: Any = Depends(get_border_router_control),
) -> ApiResponse[BorderRouterActionResponse]:
    """Force an RPL DODAG version increment via wsbrd (global routing-tree repair)."""
    result = await increment_rpl_dodag_version_command(br_control)
    return envelope(BorderRouterActionResponse(**result))


@router.post(
    "/reset-all-mesh-stats",
    response_model=ApiResponse[GatewayResetAllMeshStatsResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def reset_all_mesh_stats_endpoint(
    mesh_service: Any = Depends(get_mesh_service),
    store: Any = Depends(get_store),
) -> ApiResponse[GatewayResetAllMeshStatsResponse]:
    """Reset mesh polling statistics for all nodes (whole-mesh counters; operator)."""
    total = len(get_all_configs(store))
    reset_count, skipped_count = reset_all_mesh_stats_fn(mesh_service)

    log.info("Reset mesh stats for %d of %d nodes", reset_count, total)

    return envelope(
        GatewayResetAllMeshStatsResponse(
            status="success",
            total_nodes=total,
            reset_count=reset_count,
            skipped_count=skipped_count,
            message=f"Reset mesh stats for {reset_count} of {total} nodes",
        )
    )


@router.get("/coap-resets", response_model=ApiResponse[CoapResetHistoryResponse], dependencies=[min_role(Role.VIEWER)])
async def get_coap_reset_history(
    mesh_service: Any = Depends(get_mesh_service),
) -> ApiResponse[CoapResetHistoryResponse]:
    """CoAP context-reset history (in-memory ring, oldest first).

    Surfaces the full reset ring off-box; ``GET /gateway/status`` →
    ``coapContext`` carries only the latest reset.
    """
    transport = mesh_service.transport_snapshot() if mesh_service is not None else None
    entries = transport.context_resets if transport is not None else ()
    resets = [CoapResetEvent(**entry) for entry in entries]
    return envelope(CoapResetHistoryResponse(resets=resets, count=len(resets)))


@router.get("/meshes", response_model=ApiResponse[MeshConfigList], dependencies=[min_role(Role.VIEWER)])
async def get_mesh_configs(
    files: Any = Depends(get_radio_files),
    tuning: Any = Depends(get_mesh_tuning_store),
    protocols: Any = Depends(get_radio_protocols),
    firmware: Any = Depends(get_radio_firmware),
) -> ApiResponse[MeshConfigList]:
    """Every radio the gateway has, a radio that is off included: what it runs, with what settings and tuning.

    The Thread network key is never shown, only whether the network has one of its own.
    """
    return envelope(list_meshes(files=files, tuning=tuning, protocols=protocols, firmware=firmware))


@router.put(
    "/meshes/{radio}", response_model=ApiResponse[MeshConfigUpdateResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def put_mesh_config(
    radio: str,
    body: MeshConfigUpdate,
    files: Any = Depends(get_radio_files),
    services: Any = Depends(get_radio_services),
    tuning: Any = Depends(get_mesh_tuning_store),
    protocols: Any = Depends(get_radio_protocols),
    gate: WsbrdGate = Depends(get_wsbrd_gate),
    firmware: Any = Depends(get_radio_firmware),
) -> ApiResponse[MeshConfigUpdateResponse]:
    """Set what a radio runs, and with what settings.

    The radio's file is written and its radio service restarted, so the
    radio's nodes rejoin over the next few minutes. Starting or stopping a mesh
    restarts the gateway too (``gatewayRestarting``). A change that forms a new
    network (a new name; on Thread a new key or PAN ID) strands every node on
    the old one, and is refused with ``new-network-needs-confirmation`` until
    the request carries ``confirmNewNetwork``. A change that restarts wsbrd
    answers 409 while another wsbrd operation (an RCP reset, a rename) runs.
    A protocol that needs another firmware image on the radio, on a gateway
    whose host flashes it, restarts no radio service: the host flashes the
    radio and restarts them (``restarted`` is empty).
    """
    try:
        result = await configure_mesh(
            radio,
            body,
            files=files,
            services=services,
            tuning=tuning,
            protocols=protocols,
            gate=gate,
            firmware=firmware,
        )
    except MeshNotFoundError as err:
        raise ApiError(status=404, title="Mesh Not Found", detail=str(err), type_uri=MESH_NOT_FOUND) from err
    except MeshNotConfigurableError as err:
        raise ApiError(
            status=409, title="Configured At Setup", detail=str(err), type_uri="urn:problem-type:mesh-not-configurable"
        ) from err
    except MeshUpdateInvalidError as err:
        raise ApiError(
            status=422, title="Invalid Mesh Change", detail=str(err), type_uri="urn:problem-type:invalid-mesh-change"
        ) from err
    except NewNetworkNeedsConfirmationError as err:
        raise ApiError(
            status=409,
            title="New Network",
            detail=str(err),
            type_uri="urn:problem-type:new-network-needs-confirmation",
        ) from err
    except RadioServiceRestartError as err:
        raise ApiError(
            status=502,
            title="Radio Service Did Not Restart",
            detail=str(err),
            type_uri="urn:problem-type:radio-service-restart-failed",
        ) from err
    return envelope(result)


@router.put("/meshes/{radio}/tuning", response_model=ApiResponse[MeshTuning], dependencies=[min_role(Role.OPERATOR)])
async def put_mesh_tuning(
    radio: str,
    body: MeshTuningUpdate,
    files: Any = Depends(get_radio_files),
    tuning: Any = Depends(get_mesh_tuning_store),
    mesh_service: Any = Depends(get_mesh_service),
) -> ApiResponse[MeshTuning]:
    """Set how the gateway polls and advertises on one radio's mesh. A running mesh takes it at once."""
    try:
        saved = update_mesh_tuning(
            radio, body, radios=files.radios(), tuning=tuning, apply_live=mesh_service.update_tuning
        )
    except MeshNotFoundError as err:
        raise ApiError(status=404, title="Mesh Not Found", detail=str(err), type_uri=MESH_NOT_FOUND) from err
    return envelope(saved)
