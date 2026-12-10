# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Wi-SUN network settings endpoints, under ``/api/v1/gateway/meshes/{radio}``.

``GET /network`` returns the gateway's Wi-SUN network name and size as the
mesh radio (wsbrd) has them: saved in wsbrd.conf, in use by the running
radio, and stored with its network data. The notice and every line of text
in it are worked out by the gateway; the page renders them as given.

``PUT /network/size``, ``POST /network/start`` and ``POST /network/restart``
change the radio. Each is for an operator or owner, needs
``confirm: true``, and takes the one gate every wsbrd operation shares (409
``operation-in-progress`` while another holds it). Each checks what it can,
then answers 202 and runs in the background -- a restart and its check can
outlast the cloud proxy's 30 s request limit -- and the page follows it
through ``operation`` on the GET. A check that fails answers 409
``wisun-precondition-failed`` with text for the operator, before anything
changes.

``POST /network/rename`` renames the network, in two halves. This route
starts the first: it checks the rename can start, then runs it as a
NETWORK_RENAME command that sends every online device the new name and
waits for the switch. ``GET /network/rename`` and
``/network/rename/devices`` follow it (the page polls while it is active),
and ``POST /network/rename/cancel`` sends the old name back. From the first
send until it is switched or cancelled the rename holds the wsbrd gate, so
the routes above answer 409 ``operation-in-progress`` meanwhile. It
survives a gateway-server restart; after one there is no command to cancel
(commands are kept in memory), so the cancel goes to the rename directly.

``POST /network/rename/switch`` runs the second half once the rename is
ready to switch: it moves the mesh radio to the new name (stop, back up,
save, clear its saved network data, start, check) and undoes the move if
the radio does not come up on it. It answers 202 and runs as an operation
the page follows like the others; the rename shows how it ended.

``POST /network/start-with-saved-name`` and ``.../start-with-stored-name``
are the two ways out when wsbrd cannot start because its saved name and its
stored network data disagree: start on the saved name (clearing the data),
or put the stored name back. Each takes the name the admin confirmed, which
must still be the one in the files, and runs as an operation like the others.

``{radio}`` names the radio whose mesh network a route acts on. After the
role check, every route resolves it: 404 ``mesh-not-found`` when the radio
runs no mesh, 409 ``mesh-operation-unsupported`` when its mesh is not the
Wi-SUN one (wsbrd's).

Buttons and their routes are registered together in ``NETWORK_ACTION_ROUTES``.
The GET offers exactly the actions listed there, so a notice never shows a
button whose request would 404, and adding an action's route plus its entry
here is all it takes for the button to appear.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Response

from src.api.authz.require import min_role, require_role
from src.api.dependencies.commands_deps import get_command_service
from src.api.dependencies.mesh_deps import get_network_mesh
from src.api.dependencies.wisun_deps import (
    get_network_rename,
    get_network_switch,
    get_wisun_network_sources,
    get_wisun_operations,
)
from src.core.auth.roles import Role, role_of
from src.core.devices.use_cases.commands.command import Command
from src.core.gateway.exceptions import WisunPreconditionError
from src.core.gateway.use_cases.queries.get_wisun_network import WisunNetworkSources, get_wisun_network
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    WisunActionId,
    WisunConfirmRequest,
    WisunNetworkView,
    WisunOperationStarted,
    WisunOperationView,
    WisunRecoveryRequest,
    WisunRenameDevice,
    WisunRenameRequest,
    WisunRenameStatus,
    WisunRenameSwitchRequest,
    WisunSizeChangeRequest,
)
from src.core.observability.use_cases.event_kind import CancellationContract, CommandKind, CommandStatus
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter()

#: Each action the notice may offer, mapped to the path (under
#: ``/api/v1/gateway``) of the POST route that performs it. Register an action
#: here in the same change that mounts its route on this router; a test checks
#: every path listed is mounted.
NETWORK_ACTION_ROUTES: dict[WisunActionId, str] = {
    "start_radio": "/meshes/{radio}/network/start",
    "restart_radio": "/meshes/{radio}/network/restart",
    "rename_network": "/meshes/{radio}/network/rename",
    "use_saved_name_and_start": "/meshes/{radio}/network/start-with-saved-name",
    "restore_stored_name_and_start": "/meshes/{radio}/network/start-with-stored-name",
}

#: The lowest role that may take each action: it matches the role its route
#: declares, so the card never offers a button the route would refuse.
NETWORK_ACTION_MIN_ROLE: dict[WisunActionId, Role] = {
    "start_radio": Role.OPERATOR,
    "restart_radio": Role.OPERATOR,
    "rename_network": Role.OPERATOR,
    "use_saved_name_and_start": Role.OPERATOR,
    "restore_stored_name_and_start": Role.OPERATOR,
}

_STARTED_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"description": "Nothing to do: the network already has that size saved and in use"},
    202: {"description": "Started; follow it through `operation` on GET /api/v1/gateway/meshes/{radio}/network"},
}


def _require_confirm(*, confirm: bool) -> None:
    if not confirm:
        raise ApiError(
            status=400,
            title="Confirmation Required",
            detail="Confirmation required. Set confirm=true to proceed.",
            type_uri="urn:problem-type:confirmation-required",
        )


def _started(response: Response, operation: WisunOperationView | None, nothing_to_do: str) -> ApiResponse[Any]:
    if operation is None:
        response.status_code = 200
        return envelope(WisunOperationStarted(operation=None, message=nothing_to_do))
    return envelope(WisunOperationStarted(operation=operation, message=None))


@router.get("/meshes/{radio}/network", response_model=ApiResponse[WisunNetworkView])
async def get_mesh_network(
    user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
    _mesh: Any = Depends(get_network_mesh),
    sources: WisunNetworkSources = Depends(get_wisun_network_sources),
    operations: Any = Depends(get_wisun_operations),
    rename: Any = Depends(get_network_rename),
) -> ApiResponse[WisunNetworkView]:
    """The Wi-SUN network name and size, the one notice that applies, and any operation.

    A viewer may read it. ``canEdit`` (size and radio) and ``canRename`` are
    true for operator or owner. The notice offers only the
    buttons the caller's role may press.
    Read fresh from the files, wsbrd's D-Bus and Docker on every call, so a
    hand edit to wsbrd.conf shows on the next load. When gateway-server cannot
    see wsbrd's config folder (a compose file that predates the mount) the
    reply is still 200, with ``available: false`` and the reason.
    """
    role = role_of(user)
    view = await get_wisun_network(
        sources,
        can_edit=role.at_least(Role.OPERATOR),
        can_rename=role.at_least(Role.OPERATOR),
        offered_actions=frozenset(a for a in NETWORK_ACTION_ROUTES if role.at_least(NETWORK_ACTION_MIN_ROLE[a])),
        operation=operations.current(),
        rename_active=rename.is_active(),
    )
    return envelope(view)


@router.put(
    "/meshes/{radio}/network/size",
    response_model=ApiResponse[WisunOperationStarted],
    status_code=202,
    responses=_STARTED_RESPONSES,
    dependencies=[min_role(Role.OPERATOR), Depends(get_network_mesh)],
)
async def change_network_size(
    body: WisunSizeChangeRequest,
    response: Response,
    operations: Any = Depends(get_wisun_operations),
) -> ApiResponse[WisunOperationStarted]:
    """Change the network size: save it, restart the mesh radio, check it, undo on failure.

    Starts the radio instead when it is stopped. Every device must use the
    same size, so device firmware has to be updated to match.
    """
    _require_confirm(confirm=body.confirm)
    operation = await operations.start_size_change(body.size)
    return _started(response, operation, "The network already has that size saved and in use.")


@router.post(
    "/meshes/{radio}/network/start",
    response_model=ApiResponse[WisunOperationStarted],
    status_code=202,
    dependencies=[min_role(Role.OPERATOR), Depends(get_network_mesh)],
)
async def start_network(
    body: WisunConfirmRequest,
    response: Response,
    operations: Any = Depends(get_wisun_operations),
) -> ApiResponse[WisunOperationStarted]:
    """Start the stopped mesh radio on the saved settings, and check it comes up."""
    _require_confirm(confirm=body.confirm)
    return _started(response, await operations.start_radio(), "The mesh radio is already running.")


@router.post(
    "/meshes/{radio}/network/restart",
    response_model=ApiResponse[WisunOperationStarted],
    status_code=202,
    dependencies=[min_role(Role.OPERATOR), Depends(get_network_mesh)],
)
async def restart_network(
    body: WisunConfirmRequest,
    response: Response,
    operations: Any = Depends(get_wisun_operations),
) -> ApiResponse[WisunOperationStarted]:
    """Restart the mesh radio so it uses the saved settings (a size edited by hand), and check it."""
    _require_confirm(confirm=body.confirm)
    return _started(response, await operations.restart_radio(), "Nothing to restart.")


# ── Network rename ───────────────────────────────────────────────────────


@router.get(
    "/meshes/{radio}/network/rename",
    response_model=ApiResponse[WisunRenameStatus],
    dependencies=[min_role(Role.VIEWER), Depends(get_network_mesh)],
)
async def get_network_rename_status(
    rename: Any = Depends(get_network_rename),
) -> ApiResponse[WisunRenameStatus]:
    """The rename running now, or the last one, and how many devices a new one would reach.

    A viewer may read it. The page polls it every 2 s while
    ``job.active`` is true.
    """
    return envelope(rename.status())


@router.get(
    "/meshes/{radio}/network/rename/devices",
    response_model=ApiResponse[list[WisunRenameDevice]],
    dependencies=[min_role(Role.VIEWER), Depends(get_network_mesh)],
)
async def get_network_rename_devices(
    rename: Any = Depends(get_network_rename),
) -> ApiResponse[list[WisunRenameDevice]]:
    """Every device in the current or last rename, with its result; empty before the first."""
    return envelope(rename.devices())


@router.post(
    "/meshes/{radio}/network/rename",
    response_model=ApiResponse[WisunRenameStatus],
    status_code=202,
    responses={202: {"description": "Started; follow it through GET /api/v1/gateway/meshes/{radio}/network/rename"}},
)
async def start_network_rename(
    body: WisunRenameRequest,
    user: dict[str, Any] = Depends(require_role(Role.OPERATOR)),
    _mesh: Any = Depends(get_network_mesh),
    rename: Any = Depends(get_network_rename),
    command_service: Any = Depends(get_command_service),
) -> ApiResponse[WisunRenameStatus]:
    """Send every online device the new network name, then wait for the switch.

    The gateway keeps using the old name until it is switched, so nothing
    changes for the mesh yet. A device offline now is listed and not sent.
    With ``whileStopped`` (the radio is stopped, so no device can be told)
    nothing is sent and the gateway switches to the new name at once.
    """
    from src.infrastructure.server.request_context import get_auth_source, get_client_ip

    _require_confirm(confirm=body.confirm)
    async with rename.preparing(body.new_name, while_stopped=body.while_stopped) as plan:
        command = Command(
            command_id=uuid4(),
            created_at=datetime.now(tz=UTC),
            finished_at=None,
            kind=CommandKind.NETWORK_RENAME,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.WISUN_CARD,
            source_actor=user.get("display_name", user["username"]),
            client_ip=get_client_ip(),
            auth_source=get_auth_source(),
            target_set=plan.online_macs,
            parameters={"new_name": plan.new_name, "old_name": plan.old_name},
            status=CommandStatus.PENDING,
            cancellation_contract=CancellationContract.SOFT_TICK,
            message=None,
        )
        handle = command_service.execute_command(command)
    if handle.initial_status is CommandStatus.FAILED:
        cmd = command_service.get_command(command.command_id)
        detail = (cmd.message or "").removeprefix("handler raised: ") if cmd is not None else ""
        raise ApiError(
            status=500,
            title="Rename Not Started",
            detail=detail or "The rename could not start.",
            type_uri="urn:problem-type:rename-not-started",
        )
    return envelope(rename.status())


@router.post(
    "/meshes/{radio}/network/rename/switch",
    response_model=ApiResponse[WisunOperationStarted],
    status_code=202,
    dependencies=[min_role(Role.OPERATOR), Depends(get_network_mesh)],
)
async def switch_network_rename(
    body: WisunRenameSwitchRequest,
    switch: Any = Depends(get_network_switch),
) -> ApiResponse[WisunOperationStarted]:
    """Switch the gateway to the waiting rename's new name, and undo it if the radio does not come up.

    Every device logs in again. ``newName`` is the name the admin typed to
    confirm; it must be the rename's, exactly.
    """
    _require_confirm(confirm=body.confirm)
    operation = await switch.start_rename_switch(body.new_name)
    return envelope(WisunOperationStarted(operation=operation, message=None))


@router.post(
    "/meshes/{radio}/network/rename/cancel",
    response_model=ApiResponse[WisunRenameStatus],
    status_code=202,
    dependencies=[min_role(Role.OPERATOR), Depends(get_network_mesh)],
)
async def cancel_network_rename(
    body: WisunConfirmRequest,
    rename: Any = Depends(get_network_rename),
    command_service: Any = Depends(get_command_service),
) -> ApiResponse[WisunRenameStatus]:
    """Stop the rename and send the name the gateway uses back to every device that was sent the new one.

    Answers 202 at once with the rename ``cancelling``; it shows
    ``cancelled``, with what the send-back reached, when done.
    """
    _require_confirm(confirm=body.confirm)
    job = rename.status().job
    if job is None or not job.active:
        raise WisunPreconditionError("There is no network rename to cancel.")
    # A rename started in this process has a command, and cancelling it marks
    # that record too. One restored after a restart has none, so the rename
    # is cancelled directly; it raises the operator's text if it cannot be.
    result = command_service.cancel(UUID(job.id))
    if not result.cancelled:
        rename.cancel(job.id)
    return envelope(rename.status())


@router.post(
    "/meshes/{radio}/network/start-with-saved-name",
    response_model=ApiResponse[WisunOperationStarted],
    status_code=202,
    dependencies=[min_role(Role.OPERATOR), Depends(get_network_mesh)],
)
async def start_network_with_saved_name(
    body: WisunRecoveryRequest,
    switch: Any = Depends(get_network_switch),
) -> ApiResponse[WisunOperationStarted]:
    """Start the stopped radio on the name saved by hand, clearing network data saved under another.

    For a radio that cannot start because its saved name and its stored
    network data disagree. Every device then needs moving to the saved name.
    If the radio does not start, the data is put back and the radio is left
    stopped.
    """
    _require_confirm(confirm=body.confirm)
    operation = await switch.use_saved_name_and_start(body.name)
    return envelope(WisunOperationStarted(operation=operation, message=None))


@router.post(
    "/meshes/{radio}/network/start-with-stored-name",
    response_model=ApiResponse[WisunOperationStarted],
    status_code=202,
    dependencies=[min_role(Role.OPERATOR), Depends(get_network_mesh)],
)
async def start_network_with_stored_name(
    body: WisunRecoveryRequest,
    switch: Any = Depends(get_network_switch),
) -> ApiResponse[WisunOperationStarted]:
    """Save the name the stored network data belongs to, exactly as stored, then start the radio.

    Undoes a hand edit of the name (or one the radio cannot read), so devices
    reconnect without logging in again.
    """
    _require_confirm(confirm=body.confirm)
    operation = await switch.restore_stored_name_and_start(body.name)
    return envelope(WisunOperationStarted(operation=operation, message=None))
