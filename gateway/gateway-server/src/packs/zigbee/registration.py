# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Zigbee pack (id ``zigbee``): Zigbee on the 2.4 GHz radio, its console page's API and its session.

Zigbee is a radio protocol with no platform mesh: Zigbee devices are never
nodes, twins or CoAP peers. They live in Zigbee2MQTT, which this pack reaches
only through its MQTT bridge API (``bridge.py``). ``src.composition.demo``
composes the pack into the reference application; its manifest
(``packs/zigbee/pack.yaml``) names ``zigbee_registration``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.composition.contract import PackRegistration, StateInit
from src.mesh.border_router.radios import RadioProtocol

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from src.packs.zigbee.bridge import ZigbeeBridge

#: The compose service that runs Zigbee2MQTT.
CONTAINER = "zigbee2mqtt"
#: The channel a radio switched to Zigbee gets when its file names none.
DEFAULT_CHANNEL = "25"


def zigbee_protocol(firmware_image: str | None = None) -> RadioProtocol:
    """Zigbee on the 2.4 GHz radio, run by the ``zigbee2mqtt`` container.

    Switching to it from the mesh settings writes ``PROTOCOL=zigbee``, adds
    ``CHANNEL`` when the file names none, and restarts the container. It owns
    no keys and keeps no settings: ``CHANNEL`` and ``TX_POWER`` are set by hand
    or at setup and kept on every write, because a rewritten channel would make
    every device rejoin.

    Args:
        firmware_image: The coprocessor image the radio needs to run Zigbee,
            for a host that flashes its radios; None for a coordinator the host
            does not flash (one on its own USB port, say).
    """
    return RadioProtocol(
        radio="2p4ghz",
        id="zigbee",
        label="Zigbee",
        container=CONTAINER,
        border_router=None,
        defaults={"CHANNEL": DEFAULT_CHANNEL},
        firmware_image=firmware_image,
    )


def zigbee_registration(bridge: ZigbeeBridge | None = None, *, firmware_image: str | None = None) -> PackRegistration:
    """The Zigbee pack over ``bridge`` (one listening to ``ZIGBEE_MQTT_URL`` by default).

    Args:
        bridge: The session with Zigbee2MQTT; a new ``ZigbeeBridge`` when None.
        firmware_image: Passed to ``zigbee_protocol``.
    """
    from src.packs.zigbee.bridge import ZigbeeBridge
    from src.packs.zigbee.router import build_router

    session = bridge if bridge is not None else ZigbeeBridge()

    def _listen(_app: Any) -> Callable[[], Awaitable[None]]:
        # Listens from the start: Zigbee2MQTT resends no device's last report.
        session.listen()
        return session.close

    return PackRegistration(
        id="zigbee",
        routers=(build_router(session),),
        radio_protocols=(zigbee_protocol(firmware_image),),
        state_inits=(StateInit(name="zigbee", init=_listen),),
    )
