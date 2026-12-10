# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the host clock-sync reader."""

from typing import Any

import pytest

from src.infrastructure.providers.system import host_time_client
from src.infrastructure.providers.system.host_time_client import (
    HostTimeClient,
    _decode_server_address,
    _offset_and_root_distance,
)

# A real NTPMessage as read from timesync1 on a development gateway, signature
# (uuuuittayttttbtt): leap, version, mode, stratum, precision, root_delay_usec,
# root_dispersion_usec, reference_id, then the four packet timestamps in usec,
# ignored, packet_count, jitter_usec.
_REAL_MESSAGE: tuple[Any, ...] = (
    0,  # leap
    4,  # version
    4,  # mode
    3,  # stratum
    -25,  # precision
    34_011,  # root delay
    808,  # root dispersion
    b"\x0as\x08\x08",  # reference id
    1_784_927_600_000_000,  # t1 originate
    1_784_927_600_010_000,  # t2 receive
    1_784_927_600_011_000,  # t3 transmit
    1_784_927_600_027_000,  # t4 destination
    False,  # ignored
    635,  # packet count
    8_218,  # jitter
)


def test_offset_matches_the_standard_ntp_formula() -> None:
    offset, root_distance = _offset_and_root_distance(_REAL_MESSAGE)

    # ((t2-t1) + (t3-t4)) / 2 = (10000 + -16000) / 2 = -3000 usec
    assert offset == pytest.approx(-0.003)
    # root_delay/2 + root_dispersion = 34011/2 + 808 = 17813.5 usec.
    # Cross-checked against timedatectl on a live gateway: root delay 34.347ms
    # and dispersion 473us printed as "Root distance: 17.646ms", which is
    # 34347/2 + 473 = 17646.5us — the same formula.
    assert root_distance == pytest.approx(0.0178135)


def test_offset_tolerates_a_short_message() -> None:
    assert _offset_and_root_distance((0, 4, 4, 3)) == (None, None)


def test_offset_tolerates_a_non_sequence() -> None:
    assert _offset_and_root_distance(None) == (None, None)


def test_decode_server_address_ipv4() -> None:
    assert _decode_server_address((2, b"\xc0\xa8\x01\xfe")) == "192.168.1.254"


def test_decode_server_address_ipv6() -> None:
    raw = bytes.fromhex("26064700f1000000000000000000012b")
    assert _decode_server_address((10, raw)) == "2606:4700:f100::12b"


def test_decode_server_address_rejects_garbage() -> None:
    assert _decode_server_address((2, b"\x01\x02")) is None
    assert _decode_server_address(None) is None
    assert _decode_server_address((99, b"\x01\x02\x03\x04")) is None


async def test_read_populates_from_both_dbus_interfaces(monkeypatch: pytest.MonkeyPatch) -> None:
    timedate = {
        "NTP": True,
        "NTPSynchronized": True,
        "Timezone": "America/Chicago",
        "RTCTimeUSec": 1_784_927_609_000_000,
        "TimeUSec": 1_784_927_608_631_356,
    }
    timesync = {
        "ServerName": "time.cloudflare.com",
        "ServerAddress": (2, b"\xc0\xa8\x01\xfe"),
        "SystemNTPServers": ["time.cloudflare.com", "time.google.com"],
        "FallbackNTPServers": ["0.debian.pool.ntp.org"],
        "PollIntervalUSec": 128_000_000,
        "NTPMessage": _REAL_MESSAGE,
    }

    client = HostTimeClient()

    async def _properties(service: str, path: str, interface: str) -> dict[str, Any]:
        return timedate if service == host_time_client._TIMEDATE_SERVICE else timesync

    monkeypatch.setattr(client, "_properties", _properties)
    monkeypatch.setattr(host_time_client, "_read_rtc_device", lambda: (True, "rtc-abx80x 0-0069"))

    status = await client.read()

    assert status.ntp_service_active is True
    assert status.synchronized is True
    assert status.timezone == "America/Chicago"
    assert status.server_name == "time.cloudflare.com"
    assert status.server_address == "192.168.1.254"
    assert status.stratum == 3
    assert status.packet_count == 635
    assert status.poll_interval_seconds == pytest.approx(128.0)
    assert status.configured_servers == ["time.cloudflare.com", "time.google.com"]
    assert status.offset_seconds == pytest.approx(-0.003)
    assert status.rtc_present is True
    assert status.rtc_device == "rtc-abx80x 0-0069"
    assert status.rtc_time is not None
    assert status.rtc_offset_seconds == pytest.approx(0.368644)


async def test_read_degrades_when_dbus_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """No D-Bus (dev laptop, or a broken bus) must not fail the request."""
    client = HostTimeClient()

    async def _properties(service: str, path: str, interface: str) -> dict[str, Any]:
        raise OSError("no bus")

    monkeypatch.setattr(client, "_properties", _properties)
    monkeypatch.setattr(host_time_client, "_read_rtc_device", lambda: (False, None))

    status = await client.read()

    assert status.ntp_service_active is False
    assert status.synchronized is False
    assert status.server_name is None
    assert status.rtc_present is False


async def test_failed_read_drops_the_cached_bus_so_the_next_poll_reconnects() -> None:
    """A dbus-daemon restart must not wedge the panel for the process's lifetime."""
    client = HostTimeClient()
    connects = 0

    class _DeadBus:
        async def introspect(self, service: str, path: str) -> Any:
            raise OSError("bus went away")

        def disconnect(self) -> None:
            return None

    async def _connect() -> Any:
        nonlocal connects
        connects += 1
        client._bus = _DeadBus()
        return client._bus

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(client, "_connect", _connect)
    try:
        with pytest.raises(OSError, match="bus went away"):
            await client._properties("svc", "/svc", "iface")
        # Cache cleared, so the second attempt reconnects rather than reusing it.
        assert client._bus is None
        with pytest.raises(OSError, match="bus went away"):
            await client._properties("svc", "/svc", "iface")
        assert connects == 2
    finally:
        monkeypatch.undo()


async def test_read_keeps_timedate_half_when_timesync_is_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """A host running chrony instead of timesyncd still reports sync state."""
    client = HostTimeClient()

    async def _properties(service: str, path: str, interface: str) -> dict[str, Any]:
        if service == host_time_client._TIMEDATE_SERVICE:
            return {"NTP": True, "NTPSynchronized": True, "Timezone": "UTC"}
        raise OSError("timesync1 not running")

    monkeypatch.setattr(client, "_properties", _properties)
    monkeypatch.setattr(host_time_client, "_read_rtc_device", lambda: (True, "rtc-abx80x 0-0069"))

    status = await client.read()

    assert status.synchronized is True
    assert status.timezone == "UTC"
    assert status.rtc_device == "rtc-abx80x 0-0069"
    assert status.server_name is None
    assert status.stratum is None
