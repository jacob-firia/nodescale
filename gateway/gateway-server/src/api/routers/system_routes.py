# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""System version and update API endpoints."""

import asyncio
import logging
from importlib import metadata
from typing import Any

from fastapi import APIRouter, Depends, Request

from src.api.authz.redact import redact_fields, redact_str, should_redact
from src.api.authz.require import min_role, require_role
from src.api.dependencies import (
    get_host_network_client,
    get_host_time_client,
    get_registry_client,
)
from src.api.schemas.system import (
    AvailableVersion,
    InstalledPack,
    SystemUpdatesResponse,
    SystemVersionResponse,
)
from src.composition.contract import PACK_API_VERSION
from src.core.auth.roles import Role
from src.core.system.schemas.host_network import HostNetworkInfo, NetworkInterface
from src.core.system.use_cases.queries.get_updates import get_available_updates
from src.infrastructure.config import get_settings
from src.infrastructure.providers.system import (
    HostNetworkClient,
    HostTimeClient,
    RegistryClient,
)
from src.infrastructure.response import ApiResponse, envelope

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/system", tags=["System"])


FRAMEWORK_DISTRIBUTION = "nodescale-gateway"
"""The framework's own Python distribution. The release check holds its version at the
framework's one version, so its installed metadata is the core version."""


def core_version() -> str:
    """The installed framework version, or ``"unknown"`` from a bare source copy."""
    try:
        return metadata.version(FRAMEWORK_DISTRIBUTION)
    except metadata.PackageNotFoundError:
        return "unknown"


@router.get("/version", response_model=ApiResponse[SystemVersionResponse], dependencies=[min_role(Role.VIEWER)])
async def get_version(request: Request) -> ApiResponse[SystemVersionResponse]:
    """The running software version, the framework version, the pack contract and the installed packs.

    A client reads this once to know what the gateway can do before calling it.
    """
    settings = get_settings()
    packs = getattr(request.app.state, "product_packs", ())
    return envelope(
        SystemVersionResponse(
            version=settings.SW_VERSION,
            core_version=core_version(),
            pack_contract=PACK_API_VERSION,
            packs=[InstalledPack(id=pack.id, version=settings.SW_VERSION) for pack in packs],
        )
    )


def redact_host_network(info: HostNetworkInfo) -> HostNetworkInfo:
    """*info* as a viewer sees it: nothing that names or locates the host or its time servers.

    Hidden (the shared field list): the hostname; each interface's name, MAC,
    MTU and addresses; the default route; the DNS servers and search domains;
    the time servers, timezone and RTC device, and the time-sync numbers and
    RTC time. Kept: the booleans (link up, carries the default route, NTP
    running, synchronized, RTC present), so the panel still says whether the
    host is connected and on time.
    """
    interfaces: list[NetworkInterface] = [
        redact_fields(iface, strings=("name", "mac"), lists=("ipv4_addresses", "ipv6_addresses"), nulls=("mtu",))
        for iface in info.interfaces
    ]
    return info.model_copy(
        update={
            "hostname": redact_str(info.hostname),
            "interfaces": interfaces,
            "default_gateway": redact_str(info.default_gateway),
            "dns": redact_fields(info.dns, lists=("nameservers", "search_domains")),
            "time_sync": redact_fields(
                info.time_sync,
                strings=("server_name", "server_address", "timezone", "rtc_device"),
                lists=("configured_servers", "fallback_servers"),
                nulls=(
                    "stratum",
                    "offset_seconds",
                    "root_distance_seconds",
                    "poll_interval_seconds",
                    "packet_count",
                    "rtc_time",
                    "rtc_offset_seconds",
                ),
            ),
        }
    )


@router.get("/network", response_model=ApiResponse[HostNetworkInfo])
async def get_network(
    user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
    network: HostNetworkClient = Depends(get_host_network_client),
    time_sync: HostTimeClient = Depends(get_host_time_client),
) -> ApiResponse[HostNetworkInfo]:
    """Get host networking and clock-sync state for the Networking panel.

    Read-only, and every field degrades to null/empty rather than failing the
    request — a panel that renders "unknown" is more useful than one that errors.
    A viewer gets the panel without the host's names, addresses, MACs, routes,
    resolvers and time servers (``redact_host_network``).
    """
    config = network.read()
    info = HostNetworkInfo(
        hostname=config.hostname,
        interfaces=config.interfaces,
        default_gateway=config.default_gateway,
        dns=config.dns,
        time_sync=await time_sync.read(),
    )
    return envelope(redact_host_network(info) if should_redact(user) else info)


@router.get("/updates", response_model=ApiResponse[SystemUpdatesResponse], dependencies=[min_role(Role.VIEWER)])
async def get_updates(
    registry: RegistryClient = Depends(get_registry_client),
) -> ApiResponse[SystemUpdatesResponse]:
    """Check for available software updates."""
    current = get_settings().SW_VERSION
    # The tag list is an HTTP read of the updater sidecar: it runs in a worker thread.
    tags = await asyncio.to_thread(registry.list_tags)
    available, update_available = get_available_updates(current, tags, AvailableVersion)
    return envelope(
        SystemUpdatesResponse(current_version=current, available_versions=available, update_available=update_available)
    )
