# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Zigbee API, ``/api/v1/zigbee``: Zigbee2MQTT's devices and network, and its device actions.

Every route goes through one ``ZigbeeBridge``. Reads are for a viewer (the
network read never carries the key). Every action needs an operator:
interview, reconfigure and rename are device work (a rename moves the device's
MQTT topic, so anything listening on the old one must follow), and permit join
and remove change the network. Zigbee2MQTT out of reach is 503, a request it
does not answer in time 504, and one it refuses 502 with its own words. A
new name that cannot be a topic, or is the device's own address, is 422, and
one another device has 409, both before Zigbee2MQTT is asked; the name the
device has already is 200 with nothing sent.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, Path

from src.api.authz.redact import redact_fields, should_redact
from src.api.authz.require import min_role, require_role
from src.core.auth.roles import Role
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.packs.zigbee.bridge import (
    ZigbeeBridge,
    ZigbeeRequestError,
    ZigbeeTimeoutError,
    ZigbeeUnavailableError,
    scrub,
)
from src.packs.zigbee.schemas import (
    PermitJoinResponse,
    RemoveRequest,
    RenameRequest,
    ZigbeeActionResult,
    ZigbeeDevice,
    ZigbeeDeviceDetail,
    ZigbeeDeviceList,
    ZigbeeNetwork,
    friendly_name_problem,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

#: How long permit join opens the network: fixed, as the console offers no other.
PERMIT_JOIN_S = 120

_IEEE = Path(pattern=r"^0x[0-9a-fA-F]{16}$", description="The device's IEEE address")


@asynccontextmanager
async def _answering() -> AsyncIterator[None]:
    """Turn the bridge's failures into the route's problem responses."""
    try:
        yield
    except ZigbeeUnavailableError as exc:
        raise ApiError(
            status=503, title="Zigbee Unavailable", detail=str(exc), type_uri="urn:problem-type:zigbee-unavailable"
        ) from exc
    except ZigbeeTimeoutError as exc:
        raise ApiError(
            status=504, title="Zigbee2MQTT Timeout", detail=str(exc), type_uri="urn:problem-type:zigbee-timeout"
        ) from exc
    except ZigbeeRequestError as exc:
        raise ApiError(
            status=502, title="Zigbee2MQTT Refused", detail=str(exc), type_uri="urn:problem-type:zigbee-refused"
        ) from exc


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str | None:
    """A string, trimmed: Zigbee2MQTT's ``commit`` ends in a newline."""
    return value.strip() if isinstance(value, str) else None


def _when(value: Any) -> datetime | None:
    """A Zigbee2MQTT time: epoch milliseconds, or ISO 8601."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    if isinstance(value, str):
        try:
            when = datetime.fromisoformat(value)
        except ValueError:
            return None
        return when if when.tzinfo is not None else when.replace(tzinfo=UTC)
    return None


def _device(bridge: ZigbeeBridge, raw: dict[str, Any]) -> ZigbeeDevice:
    name = str(raw.get("friendly_name") or raw.get("ieee_address"))
    definition = _obj(raw.get("definition"))
    state = bridge.device_state(name) or {}
    link_quality = _number(state.get("linkquality"))
    return ZigbeeDevice(
        ieee_address=str(raw.get("ieee_address")),
        friendly_name=name,
        type=_text(raw.get("type")),
        model=_text(definition.get("model")) or _text(raw.get("model_id")),
        vendor=_text(definition.get("vendor")) or _text(raw.get("manufacturer")),
        description=_text(definition.get("description")),
        supported=bool(raw.get("supported", bool(definition))),
        power_source=_text(raw.get("power_source")),
        battery=_number(state.get("battery")),
        link_quality=None if link_quality is None else int(link_quality),
        last_seen=_when(state.get("last_seen")) or bridge.heard_at(name),
        availability=bridge.availability(name),
        interview_state=_text(raw.get("interview_state")) or ("SUCCESSFUL" if raw.get("interview_completed") else None),
        disabled=bool(raw.get("disabled", False)),
    )


def _members(devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The devices other than the coordinator."""
    return [d for d in devices if d.get("type") != "Coordinator"]


async def _find(bridge: ZigbeeBridge, ieee: str) -> dict[str, Any]:
    for raw in _members(await bridge.devices()):
        if str(raw.get("ieee_address", "")).lower() == ieee.lower():
            return raw
    raise ApiError(
        status=404,
        title="Zigbee Device Not Found",
        detail=f"No paired Zigbee device has the address {ieee}.",
        type_uri="urn:problem-type:zigbee-device-not-found",
    )


def network_view(info: dict[str, Any] | None, bridge_state: str | None) -> ZigbeeNetwork:
    """The network's fields, picked one by one from ``bridge/info``: its configuration never passes."""
    info = info or {}
    coordinator = _obj(info.get("coordinator"))
    meta = _obj(coordinator.get("meta"))
    network = _obj(info.get("network"))
    channel, pan_id = network.get("channel"), network.get("pan_id")
    extended = network.get("extended_pan_id")
    permit_join = bool(info.get("permit_join", False))
    return ZigbeeNetwork(
        online=bridge_state == "online",
        version=_text(info.get("version")),
        commit=_text(info.get("commit")),
        coordinator_type=_text(coordinator.get("type")),
        coordinator_ieee_address=_text(coordinator.get("ieee_address")),
        coordinator_firmware=_text(meta.get("revision")),
        coordinator_meta=scrub(meta),
        channel=channel if isinstance(channel, int) else None,
        pan_id=pan_id if isinstance(pan_id, int) else None,
        extended_pan_id=None if extended is None else str(extended),
        permit_join=permit_join,
        permit_join_ends_at=_when(info.get("permit_join_end")) if permit_join else None,
    )


def build_router(bridge: ZigbeeBridge) -> APIRouter:
    """The ``/api/v1/zigbee`` routes over ``bridge``."""
    router = APIRouter(prefix="/api/v1/zigbee", tags=["Zigbee"])

    @router.get("/devices", dependencies=[min_role(Role.VIEWER)], response_model=ApiResponse[ZigbeeDeviceList])
    async def list_zigbee_devices() -> ApiResponse[ZigbeeDeviceList]:
        """Every paired device, with its latest battery, link quality, last seen and availability."""
        async with _answering():
            devices = _members(await bridge.devices())
        return envelope(ZigbeeDeviceList(devices=[_device(bridge, d) for d in devices]))

    @router.get("/devices/{ieee}", dependencies=[min_role(Role.VIEWER)], response_model=ApiResponse[ZigbeeDeviceDetail])
    async def get_zigbee_device(ieee: str = _IEEE) -> ApiResponse[ZigbeeDeviceDetail]:
        """One device: its latest state as Zigbee2MQTT published it, and its exposes."""
        async with _answering():
            raw = await _find(bridge, ieee)
        device = _device(bridge, raw)
        definition = _obj(raw.get("definition"))
        exposes = definition.get("exposes")
        return envelope(
            ZigbeeDeviceDetail(
                **device.model_dump(),
                state=bridge.device_state(device.friendly_name),
                exposes=exposes if isinstance(exposes, list) else [],
            )
        )

    @router.get("/network", response_model=ApiResponse[ZigbeeNetwork])
    async def get_zigbee_network(
        user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
    ) -> ApiResponse[ZigbeeNetwork]:
        """The channel, PAN ID, coordinator and Zigbee2MQTT. Never the network key.

        A viewer is not given the coordinator's IEEE address: it is the
        gateway's own radio, a hardware address of the host.
        """
        async with _answering():
            info, bridge_state = await bridge.info()
        network = network_view(info, bridge_state)
        if should_redact(user):
            network = redact_fields(network, strings=("coordinator_ieee_address",))
        return envelope(network)

    @router.post("/permit-join", response_model=ApiResponse[PermitJoinResponse])
    async def permit_zigbee_join(
        _operator: dict[str, Any] = Depends(require_role(Role.OPERATOR)),
    ) -> ApiResponse[PermitJoinResponse]:
        """Open the network for joining for 120 s."""
        async with _answering():
            await bridge.request("permit_join", {"time": PERMIT_JOIN_S})
        ends_at = datetime.now(UTC) + timedelta(seconds=PERMIT_JOIN_S)
        return envelope(PermitJoinResponse(seconds=PERMIT_JOIN_S, ends_at=ends_at))

    @router.post("/devices/{ieee}/rename", response_model=ApiResponse[ZigbeeActionResult])
    async def rename_zigbee_device(
        body: RenameRequest, ieee: str = _IEEE, _operator: dict[str, Any] = Depends(require_role(Role.OPERATOR))
    ) -> ApiResponse[ZigbeeActionResult]:
        """Give the device a new friendly name (and so a new MQTT topic)."""
        problem = friendly_name_problem(body.name)
        if problem is not None:
            raise ApiError(
                status=422,
                title="Not a Zigbee Device Name",
                detail=f"{body.name!r} cannot be a device's name: {problem}.",
                type_uri="urn:problem-type:zigbee-bad-name",
            )
        async with _answering():
            raw = await _find(bridge, ieee)
            if body.name == raw.get("friendly_name"):
                return envelope(ZigbeeActionResult(message=f"Already named {body.name}."))
            if body.name.lower() == str(raw.get("ieee_address", "")).lower():
                raise ApiError(
                    status=422,
                    title="Not a Zigbee Device Name",
                    detail=(
                        f"Zigbee2MQTT does not take a device's own address, {body.name}, as its new name: "
                        "it reads the address as the device already holding that name."
                    ),
                    type_uri="urn:problem-type:zigbee-bad-name",
                )
            for other in await bridge.devices():
                if other.get("ieee_address") == raw.get("ieee_address"):
                    continue
                if body.name == other.get("friendly_name") or body.name.lower() == str(other.get("ieee_address")).lower():
                    raise ApiError(
                        status=409,
                        title="Zigbee Device Name In Use",
                        detail=f"{body.name} is already the name of the device {other.get('ieee_address')}.",
                        type_uri="urn:problem-type:zigbee-name-in-use",
                    )
            await bridge.request(
                "device/rename", {"from": raw.get("friendly_name"), "to": body.name, "homeassistant_rename": False}
            )
        return envelope(ZigbeeActionResult(message=f"Renamed to {body.name}."))

    @router.post("/devices/{ieee}/remove", response_model=ApiResponse[ZigbeeActionResult])
    async def remove_zigbee_device(
        body: RemoveRequest, ieee: str = _IEEE, _operator: dict[str, Any] = Depends(require_role(Role.OPERATOR))
    ) -> ApiResponse[ZigbeeActionResult]:
        """Remove the device; ``force`` for one that is dead or gone."""
        async with _answering():
            await _find(bridge, ieee)
            await bridge.request("device/remove", {"id": ieee, "force": body.force, "block": False})
        return envelope(ZigbeeActionResult(message="Force removed." if body.force else "Removed."))

    @router.post("/devices/{ieee}/interview", response_model=ApiResponse[ZigbeeActionResult])
    async def interview_zigbee_device(
        ieee: str = _IEEE, _operator: dict[str, Any] = Depends(require_role(Role.OPERATOR))
    ) -> ApiResponse[ZigbeeActionResult]:
        """Interview the device again: what it is and what it offers."""
        async with _answering():
            await _find(bridge, ieee)
            await bridge.request("device/interview", {"id": ieee})
        return envelope(ZigbeeActionResult(message="Interviewed."))

    @router.post("/devices/{ieee}/reconfigure", response_model=ApiResponse[ZigbeeActionResult])
    async def reconfigure_zigbee_device(
        ieee: str = _IEEE, _operator: dict[str, Any] = Depends(require_role(Role.OPERATOR))
    ) -> ApiResponse[ZigbeeActionResult]:
        """Run the device's configuration again: its bindings and reporting."""
        async with _answering():
            await _find(bridge, ieee)
            await bridge.request("device/configure", {"id": ieee})
        return envelope(ZigbeeActionResult(message="Reconfigured."))

    return router
