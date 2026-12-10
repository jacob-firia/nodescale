# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Reads host clock-sync state from systemd over D-Bus, plus the RTC from sysfs.

The system bus socket is already bind-mounted into this container (read-only, for
wsbrd topology queries) and property reads on these interfaces are unprivileged,
so this needs no new access. Both /sys and the host network namespace come free
from `network_mode: host`.
"""

import asyncio
import ipaddress
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Optional

from src.core.system.schemas.host_network import TimeSyncStatus

log = logging.getLogger(__name__)

_TIMEDATE_SERVICE = "org.freedesktop.timedate1"
_TIMEDATE_PATH = "/org/freedesktop/timedate1"
_TIMESYNC_SERVICE = "org.freedesktop.timesync1"
_TIMESYNC_PATH = "/org/freedesktop/timesync1"
_TIMESYNC_IFACE = "org.freedesktop.timesync1.Manager"

_RTC_SYSFS = Path("/sys/class/rtc/rtc0")

_USEC = 1_000_000.0

# Field offsets into the timesync1 NTPMessage struct, signature (uuuuittayttttbtt):
# leap, version, mode, stratum, precision, root_delay, root_dispersion,
# reference_id, originate, receive, transmit, destination, ignored, packet_count,
# jitter.
_MSG_STRATUM = 3
_MSG_ROOT_DELAY = 5
_MSG_ROOT_DISPERSION = 6
_MSG_ORIGINATE = 8
_MSG_RECEIVE = 9
_MSG_TRANSMIT = 10
_MSG_DESTINATION = 11
_MSG_PACKET_COUNT = 13
_MSG_MIN_FIELDS = 14


def _read_rtc_device() -> tuple[bool, Optional[str]]:
    """Read the RTC driver name from sysfs."""
    name_path = _RTC_SYSFS / "name"
    try:
        return True, name_path.read_text().strip()
    except OSError:
        return False, None


def _decode_server_address(value: Any) -> Optional[str]:
    """Decode timesync1's ServerAddress, an (address-family, raw-bytes) pair."""
    try:
        family, raw = value[0], bytes(value[1])
        if family == 2:  # AF_INET
            return str(ipaddress.IPv4Address(raw))
        if family == 10:  # AF_INET6
            return str(ipaddress.IPv6Address(raw))
    except (TypeError, ValueError, IndexError):
        pass
    return None


def _offset_and_root_distance(message: Any) -> tuple[Optional[float], Optional[float]]:
    """Compute clock offset and root distance from an NTPMessage.

    Neither is a D-Bus property; timedatectl derives both from the packet, and
    these are the same formulas. Offset is the standard NTP round-trip estimate
    ((t2-t1) + (t3-t4)) / 2 over the origin/receive/transmit/destination stamps.
    """
    try:
        if len(message) < _MSG_MIN_FIELDS:
            return None, None
        t1 = message[_MSG_ORIGINATE]
        t2 = message[_MSG_RECEIVE]
        t3 = message[_MSG_TRANSMIT]
        t4 = message[_MSG_DESTINATION]
        offset = ((t2 - t1) + (t3 - t4)) / 2.0 / _USEC
        root_distance = (message[_MSG_ROOT_DELAY] / 2.0 + message[_MSG_ROOT_DISPERSION]) / _USEC
    except (TypeError, IndexError):
        return None, None
    return offset, root_distance


class HostTimeClient:
    """Host NTP and hardware-clock state.

    Caches the bus connection across requests, and degrades to whatever it can
    read rather than raising — this feeds a status panel, and "unknown" is a more
    useful answer than a 500. A host running chrony instead of timesyncd still
    yields the timedate1 half.
    """

    def __init__(self) -> None:
        self._bus: Any = None
        self._connect_lock = asyncio.Lock()

    async def _connect(self) -> Any:
        from dbus_fast import BusType
        from dbus_fast.aio import MessageBus

        # Locked because two concurrent requests (two open dashboards) would both
        # see a null bus and each open one, leaking a connection per race.
        async with self._connect_lock:
            if self._bus is None:
                self._bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        return self._bus

    async def _properties(self, service: str, path: str, interface: str) -> dict[str, Any]:
        """Read every property on an interface via org.freedesktop.DBus.Properties."""
        bus = await self._connect()
        try:
            introspection = await bus.introspect(service, path)
            proxy = bus.get_proxy_object(service, path, introspection)
            props = proxy.get_interface("org.freedesktop.DBus.Properties")
            raw = await props.call_get_all(interface)
        except Exception:
            # Drop the cached bus so the next poll reconnects. Without this, a
            # dbus-daemon restart would leave a dead socket cached and every later
            # read would fail until gateway-server itself restarted — the panel
            # would read "unknown" for the rest of the process's life.
            await self.close()
            raise
        return {key: variant.value for key, variant in raw.items()}

    async def read(self) -> TimeSyncStatus:
        """Read the current clock-sync state."""
        rtc_present, rtc_device = _read_rtc_device()
        fields: dict[str, Any] = {
            "ntp_service_active": False,
            "synchronized": False,
            "rtc_present": rtc_present,
            "rtc_device": rtc_device,
        }

        try:
            timedate = await self._properties(_TIMEDATE_SERVICE, _TIMEDATE_PATH, _TIMEDATE_SERVICE)
        except Exception as e:  # noqa: BLE001
            log.warning("timedate1 unavailable: %s", e)
        else:
            fields["ntp_service_active"] = bool(timedate.get("NTP", False))
            fields["synchronized"] = bool(timedate.get("NTPSynchronized", False))
            fields["timezone"] = timedate.get("Timezone")
            rtc_usec = timedate.get("RTCTimeUSec")
            system_usec = timedate.get("TimeUSec")
            if rtc_usec:
                fields["rtc_time"] = datetime.fromtimestamp(rtc_usec / _USEC, tz=UTC)
                if system_usec:
                    fields["rtc_offset_seconds"] = (rtc_usec - system_usec) / _USEC

        try:
            timesync = await self._properties(_TIMESYNC_SERVICE, _TIMESYNC_PATH, _TIMESYNC_IFACE)
        except Exception as e:  # noqa: BLE001
            log.warning("timesync1 unavailable: %s", e)
            return TimeSyncStatus(**fields)

        fields["server_name"] = timesync.get("ServerName") or None
        fields["server_address"] = _decode_server_address(timesync.get("ServerAddress"))
        fields["configured_servers"] = list(timesync.get("SystemNTPServers") or [])
        fields["fallback_servers"] = list(timesync.get("FallbackNTPServers") or [])
        poll_usec = timesync.get("PollIntervalUSec")
        if poll_usec:
            fields["poll_interval_seconds"] = poll_usec / _USEC

        message = timesync.get("NTPMessage")
        if message is not None:
            try:
                fields["stratum"] = int(message[_MSG_STRATUM])
                fields["packet_count"] = int(message[_MSG_PACKET_COUNT])
            except (TypeError, IndexError, ValueError):
                log.warning("Unexpected NTPMessage shape: %r", message)
            offset, root_distance = _offset_and_root_distance(message)
            fields["offset_seconds"] = offset
            fields["root_distance_seconds"] = root_distance

        return TimeSyncStatus(**fields)

    async def close(self) -> None:
        """Disconnect from D-Bus. Safe to call on an already-broken connection."""
        bus, self._bus = self._bus, None
        if bus:
            try:
                bus.disconnect()
            except Exception as e:  # noqa: BLE001
                log.debug("Ignoring D-Bus disconnect error: %s", e)
