# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Zigbee routes' request and response shapes."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class ZigbeeDevice(CamelModel):
    """One paired device, as Zigbee2MQTT lists it, with what its latest report says."""

    ieee_address: str = Field(description="The device's IEEE address, 0x followed by 16 hex digits")
    friendly_name: str = Field(description="Its name in Zigbee2MQTT, and its MQTT topic")
    type: str | None = Field(None, description="Router or EndDevice")
    model: str | None = Field(None, description="The model Zigbee2MQTT recognised it as")
    vendor: str | None = Field(None, description="Its vendor, as Zigbee2MQTT names it")
    description: str | None = Field(None, description="Zigbee2MQTT's description of the model")
    supported: bool = Field(description="Whether Zigbee2MQTT has a definition for the model")
    power_source: str | None = Field(None, description="Battery, Mains (single phase), ...")
    battery: float | None = Field(None, description="Battery percentage from its latest report")
    link_quality: int | None = Field(None, description="Link quality (0 to 255) from its latest report")
    last_seen: datetime | None = Field(
        None,
        description=(
            "When it was last heard: Zigbee2MQTT's last_seen when it reports one, else when the gateway last "
            "had a report from it; null when neither is known"
        ),
    )
    availability: str | None = Field(
        None, description="online or offline, when Zigbee2MQTT's availability check is on; null otherwise"
    )
    interview_state: str | None = Field(None, description="Zigbee2MQTT's interview state, such as SUCCESSFUL")
    disabled: bool = Field(False, description="Whether it is disabled in Zigbee2MQTT")


class ZigbeeDeviceList(CamelModel):
    """Every paired device; the coordinator is the network's, not listed."""

    devices: list[ZigbeeDevice]


class ZigbeeDeviceDetail(ZigbeeDevice):
    """One device, with its latest state and its features as Zigbee2MQTT gives them."""

    state: dict[str, Any] | None = Field(
        None, description="Its latest state message, raw; null until it reports while the gateway listens"
    )
    exposes: list[Any] = Field(default_factory=list, description="Its features, as Zigbee2MQTT exposes them")


class ZigbeeNetwork(CamelModel):
    """The Zigbee network and the Zigbee2MQTT running it. Never the network key."""

    online: bool = Field(description="Whether Zigbee2MQTT says it is online (bridge/state)")
    version: str | None = Field(None, description="Zigbee2MQTT's version")
    commit: str | None = Field(None, description="Zigbee2MQTT's commit")
    coordinator_type: str | None = Field(None, description="The coordinator's stack, as Zigbee2MQTT names it")
    coordinator_ieee_address: str | None = Field(
        None, description="The coordinator's IEEE address; hidden from a viewer"
    )
    coordinator_firmware: str | None = Field(None, description="The coordinator's firmware revision")
    coordinator_meta: dict[str, Any] = Field(
        default_factory=dict, description="Everything Zigbee2MQTT reports of the coordinator's firmware"
    )
    channel: int | None = None
    pan_id: int | None = None
    extended_pan_id: str | None = None
    permit_join: bool = Field(False, description="Whether the network is open for joining")
    permit_join_ends_at: datetime | None = Field(None, description="When joining closes, while it is open")


class PermitJoinResponse(CamelModel):
    """The network is open for joining until ``ends_at``."""

    seconds: int
    ends_at: datetime


#: Characters a friendly name may not hold, as Zigbee2MQTT refuses them: the C0 and C1 controls
#: (NUL among them), and the Unicode noncharacters U+FDD0 to U+FDEF and those ending FFFE or FFFF.
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\ufdd0-\ufdef\ufffe\uffff]")
#: Names that are Zigbee2MQTT's own topics under the base topic, never a device's.
RESERVED_NAMES = frozenset({"bridge"})


def friendly_name_problem(name: str) -> str | None:
    """Why ``name`` cannot be a friendly name, or None when it can.

    A friendly name is the device's MQTT topic under the base topic, so it may
    not hold a topic separator (``/``) or an MQTT wildcard (``+``, ``#``),
    nor be a topic of Zigbee2MQTT's own (``bridge``). Without ``/`` it can
    never end in a command (``/set``, ``/get``), ``/availability`` or an
    endpoint number, which the bridge and Zigbee2MQTT read as part of the
    topic. Zigbee2MQTT refuses control characters, so those are refused here
    first. The rename route answers any of these with 422, before Zigbee2MQTT
    is asked.
    """
    if name != name.strip():
        return "a name may not start or end with a space"
    if "/" in name:
        return "a name may not contain /: it is the device's MQTT topic, and / separates topic levels"
    if "+" in name or "#" in name:
        return "a name may not contain + or #, MQTT's wildcards"
    if _CONTROL.search(name) or any(ord(c) & 0xFFFF in (0xFFFE, 0xFFFF) for c in name):
        return "a name may not contain control characters"
    if name in RESERVED_NAMES:
        return f"{name} is Zigbee2MQTT's own topic"
    return None


class RenameRequest(CamelModel):
    """A device's new name, which is also its MQTT topic."""

    name: str = Field(
        min_length=1,
        max_length=64,
        description=(
            "Its new friendly name: no /, + or #, no control characters, no leading or trailing space, and not "
            "bridge"
        ),
    )


class RemoveRequest(CamelModel):
    """How to remove a device."""

    force: bool = Field(
        False,
        description=(
            "Remove it from Zigbee2MQTT without asking it to leave: for a device that is dead or gone. It stays "
            "joined to the network until it is reset"
        ),
    )


class ZigbeeActionResult(CamelModel):
    """What a device action did."""

    message: str
