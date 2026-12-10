# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Send a firmware CLI command to a device via the mesh and return the timed result.

The raw ``/cmd`` channel bypasses CommandService and the property system entirely
(direct CoAP ``cmd`` RPC, synchronous text reply). It is the one operator path with
no other audit substrate, so this use case emits a single operator-attributed
``COMMAND_ISSUED`` DeviceEvent per invocation — on both success and failure — when an
emission sink is supplied. That record carries who/from-where (source_actor / client_ip
/ auth_source) into the cloud ``audit.command_issued`` line and the in-memory event ring,
without routing the command through CommandService.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem

if TYPE_CHECKING:
    from src.core.observability.use_cases.sync_event_port import SyncEventPort
    from src.mesh.service import MeshService


async def send_device_command(
    device_id: str,
    command: str,
    mesh_service: MeshService,
    *,
    event_sink: SyncEventPort | None = None,
    source_actor: str | None = None,
    client_ip: str | None = None,
    auth_source: str | None = None,
    request_id: str | None = None,
) -> tuple[Any, int]:
    """Send a CLI command to a device via CoAP and measure round-trip time.

    Args:
        device_id: Hardware device identifier for CoAP routing.
        command: Firmware CLI command string to send.
        mesh_service: Mesh transport for sending the command.
        event_sink: Optional emission port. When supplied, one attributed
            ``COMMAND_ISSUED`` DeviceEvent is emitted (``outcome=SENT`` on success,
            ``outcome=ERROR`` on failure). ``None`` (the default) emits nothing — keeps
            the use case a pure passthrough for off-request callers.
        source_actor: Authenticated username (operator attribution).
        client_ip: Operator client IP.
        auth_source: How the operator authenticated ('cloud' | 'session' | 'dev').
        request_id: Correlates this action to the originating HTTP request.

    Returns:
        Tuple of (output, duration_ms) where output is the device response text
        and duration_ms is the round-trip time in milliseconds.
    """
    start = time.monotonic()
    try:
        output = await mesh_service.send_command(device_id, command)
    except Exception as exc:
        _emit_cli_audit(
            event_sink,
            device_id=device_id,
            command=command,
            outcome=Outcome.ERROR,
            message=f"{type(exc).__name__}: {exc}"[:200],
            source_actor=source_actor,
            client_ip=client_ip,
            auth_source=auth_source,
            request_id=request_id,
        )
        raise
    duration_ms = int((time.monotonic() - start) * 1000)
    _emit_cli_audit(
        event_sink,
        device_id=device_id,
        command=command,
        outcome=Outcome.SENT,
        message=None,
        source_actor=source_actor,
        client_ip=client_ip,
        auth_source=auth_source,
        request_id=request_id,
    )
    return output, duration_ms


def _emit_cli_audit(
    event_sink: SyncEventPort | None,
    *,
    device_id: str,
    command: str,
    outcome: Outcome,
    message: str | None,
    source_actor: str | None,
    client_ip: str | None,
    auth_source: str | None,
    request_id: str | None,
) -> None:
    """Emit one operator-attributed CLI-passthrough DeviceEvent, or no-op without a sink.

    The command rides in ``value`` (synthetic ``feature_set="cli"`` /
    ``property_name="command"``) so the existing ``audit.command_issued`` consumers
    (e.g. the cloud log line) surface the exact CLI string with its operator
    attribution. The sink (``SyncEventPortAdapter``) swallows its own errors, so
    emission never disturbs the command's result or error propagation.
    """
    if event_sink is None:
        return
    event_sink.emit(
        device_id=device_id,
        event_kind=EventKind.COMMAND_ISSUED,
        feature_set="cli",
        property_name="command",
        value=command,
        previous_value=None,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.CLI_PASSTHROUGH,
        source_actor=source_actor,
        request_id=request_id,
        client_ip=client_ip,
        auth_source=auth_source,
        outcome=outcome,
        message=message,
    )
