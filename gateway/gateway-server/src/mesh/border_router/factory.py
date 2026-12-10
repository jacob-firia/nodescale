# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The border-router factory — the only module that names a concrete adapter.

The composition root asks one question here: which meshes does this gateway
run (``create_meshes``)? Each is a radio and the border router of the protocol
it runs (``radios.Mesh``). Everything else holds a ``BorderRouterAdapter`` and
never learns which one; import-linter enforces that no other module imports
``wsbrd``, ``openthread`` or ``mock``.

Which meshes is a fact about one box's hardware and configuration, not about
the product running on it. A gateway with radio files (two radios) runs one mesh
per radio whose file names a protocol. A gateway without them (a single-radio
gateway, a laptop) runs one mesh: each product declares a default border router and the
gateway's own ``BORDER_ROUTER`` setting overrides it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from src.mesh.border_router.contract import (
    BORDER_ROUTER_KINDS,
    BorderRouterAdapter,
    BorderRouterKind,
    MeshTechnology,
)
from src.mesh.border_router.mock import MockBorderRouterAdapter
from src.mesh.border_router.openthread import (
    DEFAULT_CONTAINER,
    DEFAULT_GATEWAY_ADDRESS,
    DEFAULT_RCP_RESET_COMMAND,
    OpenThreadBorderRouterAdapter,
)
from src.mesh.border_router.ot_ctl import DEFAULT_OT_CTL_SOCKET
from src.mesh.border_router.radios import (
    PROTOCOL_OFF,
    RADIO_OF_TECHNOLOGY,
    RADIOS,
    Mesh,
    read_radio_config,
)
from src.mesh.border_router.wsbrd import WsbrdBorderRouterAdapter

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from src.mesh.border_router.node_reports import NodeUplinkReport
    from src.mesh.border_router.radios import RadioProtocols

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class OpenThreadOptions:
    """Where the OpenThread radio service is, as the gateway's settings say.

    Attributes:
        ctl_socket: ``ot-daemon``'s control socket, as mounted into this process.
        container_name: The radio service's container, for its restart and log.
        rcp_reset_command: The host command that pulses the RCP reset line,
            used when the gateway does not run as a container.
        gateway_address: The fixed address the radio service pins on the
            Thread interface, which the advertisement is sent from.
    """

    ctl_socket: str = DEFAULT_OT_CTL_SOCKET
    container_name: str = DEFAULT_CONTAINER
    rcp_reset_command: tuple[str, ...] = DEFAULT_RCP_RESET_COMMAND
    gateway_address: str = DEFAULT_GATEWAY_ADDRESS


def _checked(kind: str, source: str) -> BorderRouterKind:
    if kind not in BORDER_ROUTER_KINDS:
        raise ValueError(f"{source}={kind!r} is not a border router; expected one of {', '.join(BORDER_ROUTER_KINDS)}")
    return kind


def resolve_border_router_kind(
    *,
    configured: BorderRouterKind | None,
    product_default: BorderRouterKind,
    mock_mesh_implied: bool,
) -> BorderRouterKind:
    """Decide which border router this gateway runs.

    Args:
        configured: The ``BORDER_ROUTER`` setting, or ``None`` when unset. Wins
            outright when set.
        product_default: The running product's declared default.
        mock_mesh_implied: Whether the gateway was started the way that has
            always meant a mock mesh (dev endpoints on, or a mock transport
            patched in). Such a start keeps its mock mesh without having to
            name it, so local dev entry points and every test harness are unchanged.
    """
    if configured is not None:
        return _checked(configured, "BORDER_ROUTER")
    if mock_mesh_implied:
        return "mock"
    return _checked(product_default, "product default border router")


def create_border_router_adapter(
    kind: BorderRouterKind,
    *,
    registered_node_ids: Callable[[], list[str]] = list,
    openthread: OpenThreadOptions | None = None,
    node_uplink_reports: Callable[[], Iterable[NodeUplinkReport]] = tuple,
    mock_technology: MeshTechnology = "wisun",
) -> BorderRouterAdapter:
    """Build the adapter for ``kind``.

    Args:
        kind: A resolved ``BORDER_ROUTER`` value.
        registered_node_ids: The ids of the nodes registered with the gateway,
            read afresh at every poll. Only the mock uses it — its mesh is drawn
            over the fleet — and it may be bound before the registry exists.
        openthread: Where the OpenThread radio service is; the defaults match
            its deployment. Only ``openthread`` uses it.
        node_uplink_reports: The uplinks the nodes last reported themselves,
            read afresh for every graph; like ``registered_node_ids`` it may be
            bound before the registry exists. Only ``openthread`` uses it.
        mock_technology: The shape the mock mesh draws — a Wi-SUN tree or a
            Thread partition. Only ``mock`` uses it.

    Raises:
        ValueError: For a value that is not a border router at all.
    """
    match _checked(kind, "BORDER_ROUTER"):
        case "wsbrd":
            return WsbrdBorderRouterAdapter()
        case "mock":
            return MockBorderRouterAdapter(registered_node_ids=registered_node_ids, technology=mock_technology)
        case "openthread":
            options = openthread if openthread is not None else OpenThreadOptions()
            return OpenThreadBorderRouterAdapter(
                ctl_socket=options.ctl_socket,
                container_name=options.container_name,
                rcp_reset_command=options.rcp_reset_command,
                gateway_address=options.gateway_address,
                node_reports=node_uplink_reports,
            )


def create_meshes(
    *,
    radio_dir: str | None,
    protocols: RadioProtocols,
    configured: BorderRouterKind | None,
    product_default: BorderRouterKind,
    mock_mesh_implied: bool,
    registered_node_ids: Callable[[], list[str]] = list,
    openthread: OpenThreadOptions | None = None,
    node_uplink_reports: Callable[[], Iterable[NodeUplinkReport]] = tuple,
    mock_technology: MeshTechnology = "wisun",
) -> tuple[Mesh, ...]:
    """The meshes this gateway runs, each with its border router built.

    With ``radio_dir``, one per radio whose file names a protocol of
    ``protocols`` that has a border router, in radio order; none when every
    radio is off. A radio running a protocol with no platform mesh has none. A
    file naming a protocol its radio cannot run is logged and that radio left
    off: its radio service idles on it too, and one bad file must not stop the
    gateway serving the other mesh. Without ``radio_dir``, the one mesh
    ``resolve_border_router_kind`` picks, on the radio its technology is
    carried by.

    The keyword arguments are ``create_border_router_adapter``'s and
    ``resolve_border_router_kind``'s.
    """

    def build(kind: BorderRouterKind) -> BorderRouterAdapter:
        return create_border_router_adapter(
            kind,
            registered_node_ids=registered_node_ids,
            openthread=openthread,
            node_uplink_reports=node_uplink_reports,
            mock_technology=mock_technology,
        )

    if radio_dir is None:
        kind = resolve_border_router_kind(
            configured=configured, product_default=product_default, mock_mesh_implied=mock_mesh_implied
        )
        adapter = build(kind)
        return (Mesh(radio=RADIO_OF_TECHNOLOGY[adapter.capabilities.technology], adapter=adapter),)

    meshes = []
    for radio in RADIOS:
        config = read_radio_config(Path(radio_dir), radio)
        if config.protocol == PROTOCOL_OFF:
            continue
        protocol = protocols.get(radio, config.protocol)
        if protocol is None:
            log.error(
                "Radio %s cannot run %r (it runs %s); leaving it off",
                radio,
                config.protocol,
                ", ".join(p.id for p in protocols.on(radio)) or "nothing",
            )
            continue
        if protocol.border_router is None:
            log.info("Radio %s runs %s, which has no platform mesh", radio, protocol.label)
            continue
        meshes.append(Mesh(radio=radio, adapter=build(protocol.border_router)))
    return tuple(meshes)
