# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commands: what a radio runs, and how the gateway polls the mesh on it.

A radio's protocol and settings are its file's, read by its radio service when
it starts, so a change is written to the file and the service restarted. What
each radio can run, and which container runs each protocol, come from
``RadioProtocols``. A radio that starts or stops running a protocol, or
changes protocol, changes the set of meshes the gateway runs, which it builds
when it starts: the gateway restarts itself after replying.

A protocol may need another firmware image on the radio (the 2.4 GHz radio runs a
Thread RCP or a Zigbee NCP). On a gateway whose host flashes the radios
(``RadioFirmwarePort.managed``), the host owns that switchover: it sees the
file change, stops both of the radio's services, flashes and starts them. The
gateway then only writes the file and restarts itself.

Tuning is the gateway's own and applies to a running mesh at once.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.gateway.exceptions.gateway_exceptions import (
    MeshNotConfigurableError,
    MeshNotFoundError,
    MeshUpdateInvalidError,
    NewNetworkNeedsConfirmationError,
)
from src.core.gateway.use_cases.queries.list_meshes import get_mesh
from src.core.gateway.use_cases.schemas.mesh_config_schemas import (
    MeshConfigUpdate,
    MeshConfigUpdateResponse,
    MeshTuning,
    MeshTuningUpdate,
    RadioFile,
    ThreadSettings,
    ThreadSettingsUpdate,
)
from src.mesh.border_router.radios import ANTENNA_SWITCH_RADIOS, PROTOCOL_OFF

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.gateway.ports import MeshTuningStorePort, RadioFilesPort, RadioFirmwarePort, RadioServicesPort
    from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
    from src.mesh.border_router.radios import RadioProtocol, RadioProtocols

log = logging.getLogger(__name__)

#: What holds the wsbrd gate during a change, completing "The mesh radio is busy with ...".
_GATE_HOLDER = "a mesh radio change"


def _new_file(radio: str, old: RadioFile, body: MeshConfigUpdate, protocols: RadioProtocols) -> RadioFile:
    """The file ``body`` asks for. Settings it leaves out are kept."""
    supported = protocols.on(radio)
    running = protocols.get(radio, body.protocol)
    if body.protocol != PROTOCOL_OFF and running is None:
        raise MeshUpdateInvalidError(
            f"Radio '{radio}' cannot run {body.protocol}; it runs {', '.join(p.id for p in supported) or 'nothing'}."
        )
    settings_fields = {p.settings_field for p in supported}
    for settings_field, given in (("wisun", body.wisun), ("thread", body.thread)):
        if given is not None and settings_field not in settings_fields:
            raise MeshUpdateInvalidError(f"Radio '{radio}' cannot run {settings_field}.")
    if running is not None and running.settings_field is not None and getattr(body, running.settings_field) is None:
        raise MeshUpdateInvalidError(
            f"Running {running.label} needs the network's settings ({running.settings_field})."
        )
    if body.antenna is not None and radio not in ANTENNA_SWITCH_RADIOS:
        raise MeshUpdateInvalidError(f"Radio '{radio}' has no antenna switch.")

    thread, network_key = old.thread, old.network_key
    if body.thread is not None:
        if body.thread.network_key is not None:
            network_key = body.thread.network_key or None
        thread = _thread_settings(body.thread, network_key)
    return RadioFile(
        protocol=body.protocol,
        wisun=body.wisun if body.wisun is not None else old.wisun,
        thread=thread,
        network_key=network_key,
        antenna=body.antenna if body.antenna is not None else old.antenna,
    )


def _thread_settings(update: ThreadSettingsUpdate, network_key: str | None) -> ThreadSettings:
    return ThreadSettings(
        **update.model_dump(by_alias=False, exclude={"network_key"}),
        network_key_set=network_key is not None,
    )


def _new_network(old: RadioFile, new: RadioFile) -> list[str]:
    """What in ``new`` forms a network other than the one ``old`` holds; empty when nothing does.

    A radio whose file holds no network yet forms its first, which strands
    nobody.
    """
    changes: list[str] = []
    if old.wisun is not None and new.wisun is not None and old.wisun.network_name != new.wisun.network_name:
        changes.append("Wi-SUN network name")
    if old.thread is not None and new.thread is not None:
        if old.thread.network_name != new.thread.network_name:
            changes.append("Thread network name")
        if old.network_key != new.network_key:
            changes.append("Thread network key")
        if old.thread.pan_id != new.thread.pan_id:
            changes.append("Thread PAN ID")
    return changes


def _host_flashes(
    radio: str, old: RadioFile, new: RadioFile, protocols: RadioProtocols, firmware: RadioFirmwarePort | None
) -> RadioProtocol | None:
    """The protocol whose image the host flashes for this change; None when the radio keeps its image.

    The record says what the radio runs. With none, the host flashes once, as
    it does for any radio it has no record of; a record still flashing or
    failed is no image.
    """
    if firmware is None or not firmware.managed or old.protocol == new.protocol:
        return None
    running = protocols.get(radio, new.protocol)
    if running is None or running.firmware_image is None:
        return None
    record = firmware.record(radio)
    if record is not None and record.state == "ok" and record.image == running.firmware_image:
        return None
    return running


async def configure_mesh(
    radio: str,
    body: MeshConfigUpdate,
    *,
    files: RadioFilesPort,
    services: RadioServicesPort,
    tuning: MeshTuningStorePort,
    protocols: RadioProtocols,
    gate: WsbrdGate | None = None,
    firmware: RadioFirmwarePort | None = None,
) -> MeshConfigUpdateResponse:
    """Run ``body`` on ``radio``: write its file, restart what reads it.

    The services restarted are those of the protocol the radio ran and the one
    it is to run, each by its ``RadioProtocols`` entry's container, unless the
    new protocol needs another firmware image and the host flashes it
    (``firmware``): then the host restarts them, and none is restarted here. A change
    that restarts a protocol whose border router is wsbrd holds ``gate``, the
    one every wsbrd operation takes, from the write until the service is back:
    an RCP reset or a network rename is not cut off by it, and it is not cut
    off by them.

    Raises:
        WsbrdBusyError: The change restarts wsbrd and another wsbrd
            operation holds ``gate``. Nothing is written.
        MeshNotFoundError: The gateway has no radio ``radio``.
        MeshNotConfigurableError: The radio is configured at setup.
        MeshUpdateInvalidError: A protocol the radio cannot run, or one with no
            settings; an antenna for a radio with no antenna switch.
        NewNetworkNeedsConfirmationError: The change forms a new network and
            ``body.confirm_new_network`` is not set. Nothing is written.
        RadioServiceRestartError: The file is written, and a radio service did
            not come back; the gateway is not restarted.
    """
    if radio not in files.radios():
        raise MeshNotFoundError(radio)
    if not files.configurable:
        raise MeshNotConfigurableError(radio)

    old = files.read(radio)
    new = _new_file(radio, old, body, protocols)
    if new == old:
        return MeshConfigUpdateResponse(
            mesh=get_mesh(radio, files=files, tuning=tuning, protocols=protocols, firmware=firmware),
            restarted=[],
            gateway_restarting=False,
            message="Nothing changed.",
        )
    changes = _new_network(old, new)
    if changes and not body.confirm_new_network:
        raise NewNetworkNeedsConfirmationError(radio, changes)

    # The service that ran the radio stops driving it first, so the radio is
    # free when the next one starts. Each reads the file when it starts.
    flashed = _host_flashes(radio, old, new, protocols, firmware)
    restart: list[str] = []
    if flashed is None:
        if old.protocol != PROTOCOL_OFF and old.protocol != new.protocol:
            restart.append(old.protocol)
        if new.protocol != PROTOCOL_OFF:
            restart.append(new.protocol)

    restarts_wsbrd = any(p.border_router == "wsbrd" for p in protocols.on(radio) if p.id in restart)
    hold = await gate.acquire(_GATE_HOLDER) if gate is not None and restarts_wsbrd else None
    try:
        files.write(radio, new)
        log.info(
            "Radio %s: %s -> %s%s%s",
            radio,
            old.protocol,
            new.protocol,
            f" ({', '.join(changes)})" if changes else "",
            f"; the host flashes {flashed.firmware_image}" if flashed is not None else "",
        )
        for protocol in restart:
            await services.restart(protocol)
    finally:
        if hold is not None:
            hold.release()

    gateway_restarting = old.protocol != new.protocol
    if gateway_restarting:
        services.restart_gateway()
    return MeshConfigUpdateResponse(
        mesh=get_mesh(radio, files=files, tuning=tuning, protocols=protocols, firmware=firmware),
        restarted=restart,
        gateway_restarting=gateway_restarting,
        message=_message(
            protocols.get(radio, new.protocol), restart, gateway_restarting=gateway_restarting, flashed=flashed
        ),
    )


def _message(
    running: RadioProtocol | None,
    restarted: list[str],
    *,
    gateway_restarting: bool,
    flashed: RadioProtocol | None = None,
) -> str:
    if flashed is not None:
        return (
            f"Saved. The radio is flashed with its {flashed.label} firmware and the gateway restarts; "
            "both are back within two minutes."
        )
    if gateway_restarting:
        if running is not None and not running.mesh:
            return (
                f"Saved. The radio runs {running.label}; the gateway restarts to apply it and is back within a minute."
            )
        verb = "stopped" if running is None else "started"
        return f"Saved. The mesh is {verb}; the gateway restarts to apply it and is back within a minute."
    if restarted:
        if running is not None and not running.mesh:
            return "Saved and applied. The radio service restarted."
        return "Saved and applied. The radio service restarted; its nodes rejoin over the next few minutes."
    return "Saved. It applies when the radio runs this protocol."


def update_mesh_tuning(
    radio: str,
    body: MeshTuningUpdate,
    *,
    radios: tuple[str, ...],
    tuning: MeshTuningStorePort,
    apply_live: Callable[[str, dict[str, Any]], None],
) -> MeshTuning:
    """Store ``radio``'s tuning and apply it to its mesh, if one runs.

    Raises:
        MeshNotFoundError: The gateway has no radio ``radio``.
    """
    if radio not in radios:
        raise MeshNotFoundError(radio)
    saved = tuning.save(radio, body)
    apply_live(radio, saved.model_dump(by_alias=False))
    return saved
