# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Host networking and clock-sync facts, as shown on the Settings → Networking panel.

These live in core rather than in `src/api/schemas/` so the infrastructure adapters
that read them off the host can return them directly, instead of every field being
declared twice and mapped in the router.
"""

from datetime import datetime
from typing import Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class NetworkInterface(CamelModel):
    """One host network interface."""

    name: str = Field(description="Interface name (e.g. 'eth0', 'tailscale0')")
    is_up: bool = Field(description="Whether the link is up")
    mac: Optional[str] = Field(default=None, description="Hardware address, absent for virtual links")
    mtu: Optional[int] = Field(default=None, description="Link MTU in bytes")
    ipv4_addresses: list[str] = Field(default_factory=list, description="IPv4 addresses in CIDR form")
    ipv6_addresses: list[str] = Field(default_factory=list, description="IPv6 addresses in CIDR form")
    carries_default_route: bool = Field(
        default=False, description="Whether the IPv4 default route leaves via this interface"
    )


class DnsConfig(CamelModel):
    """Resolver configuration the host is using."""

    nameservers: list[str] = Field(default_factory=list, description="Resolver addresses, in order")
    search_domains: list[str] = Field(default_factory=list, description="DNS search suffixes")


class TimeSyncStatus(CamelModel):
    """NTP and hardware-clock state.

    `/sys/class/rtc/rtc0/hctosys` is deliberately not exposed: on this kernel it
    reads 0 even when the RTC is being used correctly (a boot service, not the
    kernel, sets the system clock from the RTC), so surfacing it would mislead.
    `rtc_offset_seconds` is the meaningful health signal — it is how far the
    hardware clock has drifted from the NTP-corrected system clock.
    """

    ntp_service_active: bool = Field(description="Whether the time-sync service is running")
    synchronized: bool = Field(description="Whether the system clock is currently NTP-synchronized")
    server_name: Optional[str] = Field(default=None, description="NTP server in use, as configured")
    server_address: Optional[str] = Field(default=None, description="Resolved address of the server in use")
    stratum: Optional[int] = Field(default=None, description="Stratum reported by the server")
    offset_seconds: Optional[float] = Field(default=None, description="Last measured clock offset")
    root_distance_seconds: Optional[float] = Field(default=None, description="Total distance to the root clock")
    poll_interval_seconds: Optional[float] = Field(
        default=None, description="Current poll interval; grows toward the max as the clock stabilizes"
    )
    packet_count: Optional[int] = Field(default=None, description="NTP packets exchanged since service start")
    configured_servers: list[str] = Field(default_factory=list, description="Servers from NTP=")
    fallback_servers: list[str] = Field(default_factory=list, description="Servers from FallbackNTP=")
    timezone: Optional[str] = Field(default=None, description="Host timezone name")
    rtc_present: bool = Field(default=False, description="Whether a hardware RTC is present")
    rtc_device: Optional[str] = Field(default=None, description="RTC driver and address (e.g. 'rtc-abx80x 0-0069')")
    rtc_time: Optional[datetime] = Field(default=None, description="Current hardware-clock reading, UTC")
    rtc_offset_seconds: Optional[float] = Field(
        default=None, description="Hardware clock minus system clock; near zero when healthy"
    )


class HostNetworkConfig(CamelModel):
    """Host interfaces, routing, and resolver configuration."""

    hostname: str = Field(description="Host's configured hostname")
    interfaces: list[NetworkInterface] = Field(default_factory=list)
    default_gateway: Optional[str] = Field(default=None, description="IPv4 default-route next hop")
    dns: DnsConfig


class HostNetworkInfo(CamelModel):
    """Everything the Networking panel shows about the Linux host."""

    hostname: str = Field(description="Host's configured hostname")
    interfaces: list[NetworkInterface] = Field(default_factory=list)
    default_gateway: Optional[str] = Field(default=None, description="IPv4 default-route next hop")
    dns: DnsConfig
    time_sync: TimeSyncStatus
