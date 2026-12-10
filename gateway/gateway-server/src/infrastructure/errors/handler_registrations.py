# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI exception-handler registrations for domain exceptions.

Domain exception classes (`src.core.<context>.exceptions.*`) are plain
Exception subclasses with no HTTP awareness. This module wires each one to a
FastAPI handler that returns an RFC 9457 Problem Details response with the
correct HTTP status, title, and type URI.

Handler registration is invoked from the composition root (`src.app.create_app`)
after the generic ApiError / HTTPException / RequestValidationError handlers.
"""

from __future__ import annotations

import time
import traceback
from typing import TYPE_CHECKING, Any

from fastapi import Request  # noqa: TC002
from fastapi.responses import JSONResponse

from src.core.auth.exceptions.auth_exceptions import (
    AssertionExpiredException,
    AssertionInvalidException,
    AssertionReplayedException,
    ForbiddenException,
    InvalidCredentialsException,
    SessionNotFoundException,
)
from src.core.auth.first_owner import (
    AlreadyClaimedError,
    InvalidOwnerError,
    SetupError,
    TooManyCodesError,
    WrongCodeError,
)
from src.core.auth.one_time_codes import WRONG_CODE_WINDOW_S
from src.core.auth.people import PeopleError
from src.core.auth.user_changes import LastOwnerError, UsersUnreadableError
from src.core.connector.settings import ConnectorSettingsError, ConnectorStorageError
from src.core.devices.exceptions import (
    BulkJobAlreadyFinishedError,
    BulkJobNotFoundError,
    MeshCommandTimeoutError,
    MeshNodeNotFoundError,
    MeshNodeOfflineError,
    MeshNodeRpcError,
    MeshServiceUnavailableError,
    MeshTransportError,
    MeshTransportTransientError,
    NodeDecommissioningError,
    NodeNotFoundError,
)
from src.core.devices.exceptions import (
    InvalidPropertyValueError as DeviceInvalidPropertyValueError,
)
from src.core.devices.exceptions.node_already_exists import (
    NodeAlreadyExistsError,
)
from src.core.devices.exceptions.node_commissioning_error import (
    NodeCommissioningError,
)
from src.core.devices.exceptions.node_offline_error import (
    NodeOfflineError,
)
from src.core.devices.features.advanced.exceptions.advanced_exceptions import (
    InvalidPropertyValueError,
    PropertyNotWritableError,
    UnknownFeatureSetError,
    UnknownPropertyError,
)
from src.core.devices.use_cases.commands.command_errors import (
    CommandKindUnsupportedError,
    DuplicateCommandError,
    EmptyTargetSetError,
    InvalidSourceError,
)
from src.core.firmware.exceptions.firmware_exceptions import (
    FirmwareDeleteRefusedError,
    FirmwareVersionInUseError,
    FirmwareVersionNotFoundError,
    FirmwareVersionRetainedError,
)
from src.core.firmware.site_key import PublicSiteKeyError
from src.core.gateway.exceptions import NetworkRenameActiveError, WisunPreconditionError, WsbrdBusyError
from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity
from src.core.overlays.exceptions.overlay_exceptions import (
    InvalidFileTypeError,
    OverlayNotFoundError,
)
from src.infrastructure.errors.base_exceptions import ProblemDetail
from src.infrastructure.errors.error_store import get_error_store
from src.infrastructure.server.request_context import get_request_id

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from fastapi import FastAPI


def _record(
    *,
    request: Request,
    error_code: str,
    message: str,
    request_id: str,
    severity: Severity,
    exc: BaseException,
) -> None:
    """Record the error to the ErrorStore (no-op if store not initialized)."""
    store = get_error_store()
    if store is None:
        return

    tb_lines = traceback.format_exception(type(exc), exc, exc.__traceback__)[-20:]
    component = "unknown"
    parts = str(request.url.path).strip("/").split("/")
    if len(parts) >= 3 and parts[0] == "api":
        component = parts[2]

    store.record(
        ErrorRecord(
            timestamp=time.time(),
            error_code=error_code,
            severity=severity,
            component=component,
            message=message[:500],
            request_id=request_id,
            traceback_lines=tb_lines,
            context={"method": request.method, "path": str(request.url.path)},
        )
    )


def _problem_response(
    *,
    request: Request,
    status: int,
    title: str,
    detail: str,
    type_uri: str,
    severity: Severity,
    exc: BaseException,
    errors: list[dict[str, Any]] | None = None,
    extensions: Mapping[str, Any] | None = None,
) -> JSONResponse:
    """Build an RFC 9457 Problem Details JSONResponse and record the error.

    ``errors`` lists per-field problems for a 422, each ``{field, message,
    type}`` like a framework validation error, so a client handles both the
    same way. ``extensions`` adds RFC 9457 extension members, the facts a
    client needs to act on this particular problem; they are named in
    camelCase like every other field the web reads, and must be JSON
    values.
    """
    request_id = get_request_id()

    problem = ProblemDetail(
        type=type_uri,
        title=title,
        status=status,
        detail=detail,
        instance=str(request.url.path),
        request_id=request_id,
        errors=errors,
    )

    _record(
        request=request,
        error_code=type_uri,
        message=detail,
        request_id=request_id,
        severity=severity,
        exc=exc,
    )

    content = problem.model_dump(exclude_none=True)
    if extensions:
        content.update(extensions)
    return JSONResponse(
        status_code=status,
        content=content,
        media_type="application/problem+json",
        headers={"X-Request-ID": request_id},
    )


# --- auth ----------------------------------------------------------------


async def _handle_invalid_credentials(request: Request, exc: InvalidCredentialsException) -> JSONResponse:
    return _problem_response(
        request=request,
        status=401,
        title="Unauthorized",
        detail=InvalidCredentialsException.DETAIL,
        type_uri="urn:problem-type:invalid-credentials",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_session_not_found(request: Request, exc: SessionNotFoundException) -> JSONResponse:
    return _problem_response(
        request=request,
        status=401,
        title="Unauthorized",
        detail=SessionNotFoundException.DETAIL,
        type_uri="urn:problem-type:session-not-found",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_assertion_invalid(request: Request, exc: AssertionInvalidException) -> JSONResponse:
    """401 with the actual reason.

    Deliberately specific, unlike the credential handlers above. Nothing here is
    secret — the caller presented the token and the keyset is public — and the
    audience is a developer on an SSH session trying to work out why a gateway
    will not let them in. A bare "unauthorized" turns a five-second fix (wrong
    gateway, stale key id) into an afternoon.
    """
    return _problem_response(
        request=request,
        status=401,
        title="Unauthorized",
        detail=exc.reason,
        type_uri="urn:problem-type:assertion-invalid",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_assertion_expired(request: Request, exc: AssertionExpiredException) -> JSONResponse:
    """401 under its own type URI, because this one is usually a clock.

    An expired assertion and a forged one are the same status code and utterly
    different problems. Separating them is what stops a drifted gateway clock
    being debugged as a key or signature failure.
    """
    return _problem_response(
        request=request,
        status=401,
        title="Unauthorized",
        detail=exc.reason,
        type_uri="urn:problem-type:assertion-expired",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_assertion_replayed(request: Request, exc: AssertionReplayedException) -> JSONResponse:
    return _problem_response(
        request=request,
        status=401,
        title="Unauthorized",
        detail=AssertionReplayedException.DETAIL,
        type_uri="urn:problem-type:assertion-replayed",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_forbidden(request: Request, exc: ForbiddenException) -> JSONResponse:
    """403, not 401: the caller IS authenticated, they just lack the privilege.

    Keeping this distinct from `_handle_session_not_found` is the whole reason
    `ForbiddenException` exists — its docstring names the misleading "Session not
    found or expired" an operator saw when a permissions check failed.
    """
    # The role refusal's fields: snake_case
    # ``role`` and ``required_role``, the same spelling the cloud doors send,
    # so one client parser reads both. Present only on a role refusal.
    extensions: dict[str, Any] = {}
    if exc.role is not None:
        extensions["role"] = exc.role
    if exc.required_role is not None:
        extensions["required_role"] = exc.required_role
    return _problem_response(
        request=request,
        status=403,
        title="Forbidden",
        detail=exc.detail,
        type_uri="urn:problem-type:forbidden",
        severity=Severity.LOW,
        exc=exc,
        extensions=extensions or None,
    )


# Each refused claim of the setup code, by the problem type a console branches on.
_SETUP_PROBLEM_TYPES: dict[type[SetupError], str] = {
    AlreadyClaimedError: "urn:problem-type:setup-already-claimed",
    WrongCodeError: "urn:problem-type:setup-wrong-code",
    TooManyCodesError: "urn:problem-type:setup-too-many-codes",
    InvalidOwnerError: "urn:problem-type:setup-invalid-owner",
}


async def _handle_setup_refused(request: Request, exc: SetupError) -> JSONResponse:
    """A claim of the setup code refused: the status and words the refusal carries."""
    answer = _problem_response(
        request=request,
        status=exc.status,
        title="Setup refused",
        detail=str(exc),
        type_uri=_SETUP_PROBLEM_TYPES.get(type(exc), "urn:problem-type:setup-refused"),
        severity=Severity.LOW,
        exc=exc,
    )
    if exc.status == 429:  # too many wrong codes from this address: say when to try again
        answer.headers["Retry-After"] = str(int(WRONG_CODE_WINDOW_S))
    return answer


async def _handle_users_unreadable(request: Request, exc: UsersUnreadableError) -> JSONResponse:
    """The users file cannot be read and no good copy is held: refuse, never answer as if there were no users.

    The file's path and the parse error are kept in the error record only;
    the answer says what to do without describing the host.
    """
    return _problem_response(
        request=request,
        status=503,
        title="Users file unreadable",
        detail="The gateway's users file cannot be read. Fix it or restore it on the gateway; nothing was changed.",
        type_uri="urn:problem-type:users-file-unreadable",
        severity=Severity.HIGH,
        exc=exc,
    )


async def _handle_people_refused(request: Request, exc: PeopleError) -> JSONResponse:
    """A change to the people who sign in refused: the status, title and words the refusal carries."""
    answer = _problem_response(
        request=request,
        status=exc.status,
        title=exc.title,
        detail=exc.detail,
        type_uri=f"urn:problem-type:{exc.problem}",
        severity=Severity.LOW,
        exc=exc,
    )
    if exc.status == 429:  # too many wrong codes: say when to try again
        answer.headers["Retry-After"] = str(int(WRONG_CODE_WINDOW_S))
    return answer


async def _handle_last_owner(request: Request, exc: LastOwnerError) -> JSONResponse:
    """A change that would leave the gateway with no owner: the Users page's words, and nothing written."""
    return _problem_response(
        request=request,
        status=409,
        title=f"{exc.name} is the only owner",
        detail="Make someone else an owner first, so this gateway always has one.",
        type_uri="urn:problem-type:last-owner",
        severity=Severity.LOW,
        exc=exc,
    )


# --- overlays ------------------------------------------------------------


async def _handle_overlay_not_found(request: Request, exc: OverlayNotFoundError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=404,
        title="Not Found",
        detail=OverlayNotFoundError.DETAIL,
        type_uri="urn:problem-type:overlay-not-found",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_invalid_file_type(request: Request, exc: InvalidFileTypeError) -> JSONResponse:
    detail = (
        f"Invalid file type for '{exc.filename}'. " f"Allowed types: {InvalidFileTypeError.ALLOWED_TYPES_DESCRIPTION}"
    )
    return _problem_response(
        request=request,
        status=400,
        title="Bad Request",
        detail=detail,
        type_uri="urn:problem-type:invalid-file-type",
        severity=Severity.LOW,
        exc=exc,
    )


# --- devices/features/advanced ------------------------------------------


async def _handle_unknown_feature_set(request: Request, exc: UnknownFeatureSetError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=404,
        title="Unknown Feature Set",
        detail=f"Feature set '{exc.feature_set}' does not exist",
        type_uri="urn:problem-type:unknown-feature-set",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_unknown_property(request: Request, exc: UnknownPropertyError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=404,
        title="Unknown Property",
        detail=(f"Property '{exc.property_name}' does not exist in " f"feature set '{exc.feature_set}'"),
        type_uri="urn:problem-type:unknown-property",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_property_not_writable(request: Request, exc: PropertyNotWritableError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=400,
        title="Property Not Writable",
        detail=(f"Property '{exc.property_name}' in feature set " f"'{exc.feature_set}' is read-only"),
        type_uri="urn:problem-type:property-not-writable",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_invalid_property_value(request: Request, exc: InvalidPropertyValueError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=400,
        title="Invalid Property Value",
        detail=exc.message,
        type_uri="urn:problem-type:invalid-property-value",
        severity=Severity.LOW,
        exc=exc,
    )


# --- devices / mesh ------------------------------------------------------


async def _handle_node_not_found(request: Request, exc: NodeNotFoundError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=404,
        title="Not Found",
        detail=f"Node '{exc.node_id}' not found",
        type_uri="urn:problem-type:node-not-found",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_mesh_node_not_found(request: Request, exc: MeshNodeNotFoundError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=404,
        title="Not Found",
        detail=f"Device '{exc.device_id}' not found on mesh network",
        type_uri="urn:problem-type:device-not-found",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_mesh_node_offline(request: Request, exc: MeshNodeOfflineError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=409,
        title="Conflict",
        detail=f"Device '{exc.device_id}' is offline",
        type_uri="urn:problem-type:device-offline",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_mesh_service_unavailable(request: Request, exc: MeshServiceUnavailableError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=503,
        title="Service Unavailable",
        detail=exc.message,
        type_uri="urn:problem-type:service-unavailable",
        severity=Severity.HIGH,
        exc=exc,
    )


async def _handle_mesh_command_timeout(request: Request, exc: MeshCommandTimeoutError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=504,
        title="Gateway Timeout",
        detail=f"Command '{exc.command}' timed out after {exc.timeout_seconds}s",
        type_uri="urn:problem-type:command-timeout",
        severity=Severity.MEDIUM,
        exc=exc,
    )


async def _handle_mesh_transport_error(request: Request, exc: MeshTransportError) -> JSONResponse:
    """Transient mesh transport error → 502 Bad Gateway with retry hint."""
    return _problem_response(
        request=request,
        status=502,
        title="Mesh transport error",
        detail=str(exc),
        type_uri="urn:problem-type:mesh-transport-error",
        severity=Severity.MEDIUM,
        exc=exc,
    )


async def _handle_mesh_transport_transient_error(request: Request, exc: MeshTransportTransientError) -> JSONResponse:
    """Mid-restart context race → 503 Service Unavailable with retry hint."""
    return _problem_response(
        request=request,
        status=503,
        title="Mesh transport temporarily unavailable",
        detail=str(exc),
        type_uri="urn:problem-type:mesh-transport-transient",
        severity=Severity.MEDIUM,
        exc=exc,
    )


async def _handle_mesh_node_rpc_error(request: Request, exc: MeshNodeRpcError) -> JSONResponse:
    """4.xx -> 422 (device rejected our request); 5.xx -> 502 (device error responding).

    ``MeshNodeRpcError.code`` carries the CoAP wire-int ``(class << 5) | detail``
    (e.g. 4.04 = 132, 5.00 = 160), not an HTTP status. Compare on the class
    nibble so 4.xx maps to 422 and 5.xx maps to 502.
    """
    coap_class = exc.code >> 5
    status = 422 if coap_class == 4 else 502
    type_uri = "urn:problem-type:mesh-device-rejected" if status == 422 else "urn:problem-type:mesh-device-error"
    severity = Severity.LOW if status == 422 else Severity.MEDIUM
    return _problem_response(
        request=request,
        status=status,
        title=exc.code_name,
        detail=str(exc),
        type_uri=type_uri,
        severity=severity,
        exc=exc,
    )


async def _handle_device_invalid_property_value(request: Request, exc: DeviceInvalidPropertyValueError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=400,
        title="Validation Error",
        detail=exc.detail,
        type_uri="urn:problem-type:invalid-property-value",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_node_decommissioning(request: Request, exc: NodeDecommissioningError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=409,
        title="Decommissioning Error",
        detail=str(exc),
        type_uri="urn:problem-type:node-decommissioning-error",
        severity=Severity.MEDIUM,
        exc=exc,
    )


async def _handle_node_already_exists(request: Request, exc: NodeAlreadyExistsError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=409,
        title="Conflict",
        detail=f"Node already exists with device_id: {exc.device_id}",
        type_uri="urn:problem-type:node-conflict",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_node_offline(request: Request, exc: NodeOfflineError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=409,
        title="Conflict",
        detail=f"Node is offline: {exc.node_id}",
        type_uri="urn:problem-type:node-offline",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_node_commissioning(request: Request, exc: NodeCommissioningError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=409,
        title="Conflict",
        detail=str(exc),
        type_uri="urn:problem-type:commissioning-failed",
        severity=Severity.MEDIUM,
        exc=exc,
    )


# --- firmware ------------------------------------------------------------


async def _handle_firmware_version_not_found(request: Request, exc: FirmwareVersionNotFoundError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=404,
        title="Not Found",
        detail=str(exc),
        type_uri="urn:problem-type:firmware-not-found",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_firmware_version_in_use(request: Request, exc: FirmwareVersionInUseError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=409,
        title="Conflict",
        detail=str(exc),
        type_uri="urn:problem-type:firmware-in-use",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_public_site_key(request: Request, exc: PublicSiteKeyError) -> JSONResponse:
    # The key store holds a key anyone can sign bundles for (one derived from repository
    # text); the gateway neither shares nor signs with it until an owner removes it.
    return _problem_response(
        request=request,
        status=409,
        title="Site key refused",
        detail=f"The gateway will not share or sign with its site key: {exc}.",
        type_uri="urn:problem-type:site-key-public",
        severity=Severity.HIGH,
        exc=exc,
    )


async def _handle_firmware_version_retained(request: Request, exc: FirmwareVersionRetainedError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=409,
        title="Conflict",
        detail=str(exc),
        type_uri="urn:problem-type:firmware-retained",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_firmware_delete_refused(request: Request, exc: FirmwareDeleteRefusedError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=500,
        title="Server Error",
        detail=str(exc),
        type_uri="urn:problem-type:firmware-delete-error",
        severity=Severity.HIGH,
        exc=exc,
    )


# --- bulk job ------------------------------------------------------------


async def _handle_bulk_job_not_found(request: Request, exc: BulkJobNotFoundError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=404,
        title="Job Not Found",
        detail=f"Bulk job '{exc.job_id}' not found",
        type_uri="urn:problem-type:job-not-found",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_bulk_job_already_finished(request: Request, exc: BulkJobAlreadyFinishedError) -> JSONResponse:
    detail = f"Job '{exc.job_id}' cannot be cancelled"
    if exc.status:
        detail += f" (status: {exc.status})"
    return _problem_response(
        request=request,
        status=409,
        title="Conflict",
        detail=detail,
        type_uri="urn:problem-type:job-not-cancellable",
        severity=Severity.LOW,
        exc=exc,
    )


# --- command-system ------------------------------------------------------


async def _handle_empty_target_set(request: Request, exc: EmptyTargetSetError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=400,
        title="Bad Request",
        detail=str(exc),
        type_uri="urn:problem-type:empty-target-set",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_duplicate_command(request: Request, exc: DuplicateCommandError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=409,
        title="Conflict",
        detail=str(exc),
        type_uri="urn:problem-type:duplicate-command",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_command_kind_unsupported(request: Request, exc: CommandKindUnsupportedError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=503,
        title="Service Unavailable",
        detail=str(exc),
        type_uri="urn:problem-type:command-kind-unsupported",
        severity=Severity.HIGH,
        exc=exc,
    )


async def _handle_invalid_source(request: Request, exc: InvalidSourceError) -> JSONResponse:
    return _problem_response(
        request=request,
        status=400,
        title="Bad Request",
        detail=str(exc),
        type_uri="urn:problem-type:invalid-source",
        severity=Severity.LOW,
        exc=exc,
    )


# --- gateway / wsbrd ----------------------------------------------------


async def _handle_wsbrd_busy(request: Request, exc: WsbrdBusyError) -> JSONResponse:
    # LOW: refusing a second operation on the mesh radio is the gate working,
    # not a fault.
    return _problem_response(
        request=request,
        status=409,
        title="Operation In Progress",
        detail=str(exc),
        type_uri="urn:problem-type:operation-in-progress",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_network_rename_active(request: Request, exc: NetworkRenameActiveError) -> JSONResponse:
    # LOW: refusing a fleet job while the network is renamed is the rule
    # working; the detail tells the operator how to end the rename.
    return _problem_response(
        request=request,
        status=409,
        title="Operation In Progress",
        detail=str(exc),
        type_uri="urn:problem-type:operation-in-progress",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_wisun_precondition(request: Request, exc: WisunPreconditionError) -> JSONResponse:
    # LOW: the gateway refused a Wi-SUN change before touching anything, and
    # the detail tells the operator what stands in the way.
    return _problem_response(
        request=request,
        status=409,
        title="Cannot Change The Mesh Radio Now",
        detail=str(exc),
        type_uri="urn:problem-type:wisun-precondition-failed",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_connector_settings(request: Request, exc: ConnectorSettingsError) -> JSONResponse:
    # LOW: the owner sent settings the connector cannot use; the detail says why,
    # and the settings in force are unchanged.
    return _problem_response(
        request=request,
        status=422,
        title="Settings Not Usable",
        detail=f"The connector settings were not saved: {exc}. The settings in force are unchanged.",
        type_uri="urn:problem-type:validation-error",
        severity=Severity.LOW,
        exc=exc,
    )


async def _handle_connector_storage(request: Request, exc: ConnectorStorageError) -> JSONResponse:
    # MEDIUM: the gateway could not write its own settings file (a full or
    # read-only data volume), which the owner cannot fix from the request.
    return _problem_response(
        request=request,
        status=507,
        title="Settings Not Saved",
        detail=f"The connector settings were not saved: {exc}. The settings in force are unchanged.",
        type_uri="urn:problem-type:storage-error",
        severity=Severity.MEDIUM,
        exc=exc,
    )


# --- registration --------------------------------------------------------

# The **core baseline** exception→HTTP mappings — every product carries these.
# A pack's own mappings travel on its ``PackRegistration``
# (``exception_handlers``), so a product without that pack answers the pack's
# routes with a plain 404 and never imports the pack's exception classes. The
# name is ``DOMAIN_EXCEPTION_HANDLERS`` because tests import it to seed a bare
# app's core handlers.
DOMAIN_EXCEPTION_HANDLERS: tuple[
    tuple[type[Exception], Callable[[Request, Exception], Awaitable[JSONResponse]]],
    ...,
] = (  # type: ignore[assignment]
    (InvalidCredentialsException, _handle_invalid_credentials),
    (SessionNotFoundException, _handle_session_not_found),
    (AssertionInvalidException, _handle_assertion_invalid),
    (AssertionExpiredException, _handle_assertion_expired),
    (AssertionReplayedException, _handle_assertion_replayed),
    (ForbiddenException, _handle_forbidden),
    (AlreadyClaimedError, _handle_setup_refused),
    (WrongCodeError, _handle_setup_refused),
    (TooManyCodesError, _handle_setup_refused),
    (InvalidOwnerError, _handle_setup_refused),
    (SetupError, _handle_setup_refused),
    (UsersUnreadableError, _handle_users_unreadable),
    (PeopleError, _handle_people_refused),
    (LastOwnerError, _handle_last_owner),
    (OverlayNotFoundError, _handle_overlay_not_found),
    (InvalidFileTypeError, _handle_invalid_file_type),
    (UnknownFeatureSetError, _handle_unknown_feature_set),
    (UnknownPropertyError, _handle_unknown_property),
    (PropertyNotWritableError, _handle_property_not_writable),
    (InvalidPropertyValueError, _handle_invalid_property_value),
    # Device / mesh domain exceptions
    (NodeNotFoundError, _handle_node_not_found),
    (MeshNodeNotFoundError, _handle_mesh_node_not_found),
    (MeshNodeOfflineError, _handle_mesh_node_offline),
    (MeshServiceUnavailableError, _handle_mesh_service_unavailable),
    (MeshCommandTimeoutError, _handle_mesh_command_timeout),
    (MeshNodeRpcError, _handle_mesh_node_rpc_error),
    (MeshTransportError, _handle_mesh_transport_error),
    (MeshTransportTransientError, _handle_mesh_transport_transient_error),
    (DeviceInvalidPropertyValueError, _handle_device_invalid_property_value),
    (NodeDecommissioningError, _handle_node_decommissioning),
    (NodeAlreadyExistsError, _handle_node_already_exists),
    (NodeOfflineError, _handle_node_offline),
    (NodeCommissioningError, _handle_node_commissioning),
    # Firmware domain exceptions
    (FirmwareVersionNotFoundError, _handle_firmware_version_not_found),
    (FirmwareVersionRetainedError, _handle_firmware_version_retained),
    (FirmwareVersionInUseError, _handle_firmware_version_in_use),
    (PublicSiteKeyError, _handle_public_site_key),
    (FirmwareDeleteRefusedError, _handle_firmware_delete_refused),
    # Bulk job domain exceptions
    (BulkJobNotFoundError, _handle_bulk_job_not_found),
    (BulkJobAlreadyFinishedError, _handle_bulk_job_already_finished),
    # Command-system domain exceptions
    (EmptyTargetSetError, _handle_empty_target_set),
    (DuplicateCommandError, _handle_duplicate_command),
    (CommandKindUnsupportedError, _handle_command_kind_unsupported),
    (InvalidSourceError, _handle_invalid_source),
    # Gateway / wsbrd domain exceptions
    (WsbrdBusyError, _handle_wsbrd_busy),
    (WisunPreconditionError, _handle_wisun_precondition),
    (NetworkRenameActiveError, _handle_network_rename_active),
    # Connector settings
    (ConnectorSettingsError, _handle_connector_settings),
    (ConnectorStorageError, _handle_connector_storage),
)


def register_domain_exception_handlers(app: FastAPI) -> None:
    """Register one FastAPI handler per domain exception class.

    Composes the **core baseline** (``DOMAIN_EXCEPTION_HANDLERS``) with each
    product pack's ``exception_handlers`` contribution, read from
    ``app.state.product_packs`` (set by ``create_app`` before this call). A
    product registers the core handlers plus its packs', and answers a route no
    composed pack serves with a plain 404.

    Call this from the composition root after the generic ApiError /
    HTTPException / RequestValidationError handlers have been registered. A bare
    app with no ``app.state.product_packs`` (e.g. a focused unit test) gets the
    core baseline only.
    """
    for exc_type, handler in DOMAIN_EXCEPTION_HANDLERS:
        app.add_exception_handler(exc_type, handler)
    for pack in getattr(app.state, "product_packs", ()):
        for exc_type, handler in pack.exception_handlers:
            app.add_exception_handler(exc_type, handler)
