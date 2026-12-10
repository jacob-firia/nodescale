# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh adapters behind multicast FOTA: the guardrail reads and the sender's advertisement clock."""

from __future__ import annotations

import asyncio
import errno
import socket
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest

from src.core.mfota.entities import MulticastMesh
from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.mesh import mfota_sender
from src.mesh.link_health import LinkHealth
from src.mesh.mfota_sender import MfotaSender, MfotaSenders
from src.mesh.stats_window import StatsWindow
from src.mesh.transport_factory import clear_transport_overrides, set_transport_overrides

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit

T0 = datetime(2026, 9, 24, 12, tzinfo=UTC)


class _Monitor:
    def __init__(self, windows: list[StatsWindow]) -> None:
        self._windows = windows

    def windows_since(self, since: datetime | None) -> list[StatsWindow]:
        return [w for w in self._windows if since is None or w.timestamp > since]


def _window(minute: int, nodes: dict[str, tuple[int, float | None]]) -> StatsWindow:
    return StatsWindow(
        timestamp=T0 + timedelta(minutes=minute),
        window_seconds=60,
        nodes={uri: {"requests": r, "success_rate": s} for uri, (r, s) in nodes.items()},
        totals={},
    )


ON = {"a": "subghz", "b": "subghz", "t": "2p4ghz"}


def _health(monitor: Any, read: Any = None) -> LinkHealth:
    return LinkHealth(monitor, {"subghz": read} if read is not None else {}, lambda: ON)


class TestPollSuccess:
    def test_weights_each_node_by_its_polls(self) -> None:
        health = _health(_Monitor([_window(1, {"a": (10, 100.0), "b": (30, 50.0)})]))
        assert health.poll_success("subghz", T0) == pytest.approx(25 / 40)

    def test_counts_only_the_meshes_own_nodes(self) -> None:
        """A Thread node's polls say nothing about what a Wi-SUN campaign costs, and back."""
        health = _health(_Monitor([_window(1, {"a": (10, 100.0), "t": (10, 0.0)})]))
        assert health.poll_success("subghz", T0) == 1.0
        assert health.poll_success("2p4ghz", T0) == 0.0

    def test_honours_the_window_bounds(self) -> None:
        windows = [_window(1, {"a": (10, 100.0)}), _window(5, {"a": (10, 0.0)})]
        health = _health(_Monitor(windows))
        assert health.poll_success("subghz", T0, T0 + timedelta(minutes=2)) == 1.0
        assert health.poll_success("subghz", T0 + timedelta(minutes=2)) == 0.0

    def test_no_polls_is_unknown(self) -> None:
        assert _health(_Monitor([])).poll_success("subghz", T0) is None
        assert _health(None).poll_success("subghz", T0) is None


class TestTxDuration:
    async def test_reads_through(self) -> None:
        async def read() -> int | None:
            return 42

        assert await _health(None, read).tx_duration("subghz") == 42

    async def test_a_mesh_with_no_transmit_time_is_unknown(self) -> None:
        async def read() -> int | None:
            return 42

        assert await _health(None, read).tx_duration("2p4ghz") is None

    async def test_a_failed_read_is_unknown(self) -> None:
        async def read() -> int | None:
            raise RuntimeError("no D-Bus")

        assert await _health(None, read).tx_duration("subghz") is None


class TestSender:
    def test_seconds_since_advertisement(self) -> None:
        clock = TestClock(start=1000.0)
        set_clock(clock)
        try:
            stamp: dict[str, Any] = {"t": None}
            sender = MfotaSender(lambda: stamp["t"])
            assert sender.seconds_since_advertisement() is None
            stamp["t"] = 998.5
            assert sender.seconds_since_advertisement() == pytest.approx(1.5)
        finally:
            reset_clock()

    async def test_drops_datagrams_under_in_memory_transports(self) -> None:
        set_transport_overrides(udp6=object)
        try:
            sender = MfotaSender(lambda: None)
            await sender.send(b"F\x10")
            assert sender.dropped == 1
        finally:
            clear_transport_overrides()

    @pytest.mark.parametrize("loop_kind", ["asyncio", "uvloop"])
    def test_sends_on_either_event_loop(self, loop_kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
        """uvloop, the production loop, has no ``sock_sendto``; the sender must not need it."""
        uvloop = pytest.importorskip("uvloop")
        rx = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        rx.bind(("::1", 0))
        rx.settimeout(2)
        monkeypatch.setattr(mfota_sender, "ALL_NODES", "::1")
        monkeypatch.setattr(mfota_sender, "MFOTA_PORT", rx.getsockname()[1])
        sender = MfotaSender(lambda: None)
        try:
            run = uvloop.run if loop_kind == "uvloop" else asyncio.run
            run(sender.send(b"F\x10frag"))
            assert rx.recv(64) == b"F\x10frag"
        finally:
            sender.close()
            rx.close()


def _loopback() -> str:
    """The host's loopback interface, a real one to pin: ``lo`` on Linux, ``lo0`` on macOS."""
    return next(name for _, name in socket.if_nameindex() if name.startswith("lo"))


class TestTheMeshItSendsOn:
    """On a gateway with two meshes the fragments must leave by the Wi-SUN mesh's interface."""

    def test_a_named_interface_is_pinned(self) -> None:
        loopback = _loopback()
        sender = MfotaSender(lambda: None, interface=loopback)
        try:
            pinned = sender._socket().getsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_IF)
            assert pinned == socket.if_nametoindex(loopback)
        finally:
            sender.close()

    async def test_an_interface_recreated_since_the_socket_opened_is_pinned_again(self) -> None:
        """openthread's restart gives wpan0 a new index; the next send must not stay unreachable."""
        sent: list[bytes] = []

        class _Gone:
            def sendto(self, datagram: bytes, addr: object) -> None:
                raise OSError(errno.ENETUNREACH, "Network is unreachable")

            def close(self) -> None:
                pass

        class _Fresh(_Gone):
            def sendto(self, datagram: bytes, addr: object) -> None:
                sent.append(datagram)

        sender = MfotaSender(lambda: None, interface="lo")
        sockets: Iterator[Any] = iter([_Gone(), _Fresh()])

        def _open() -> Any:
            if sender._sock is None:
                sender._sock = next(sockets)
            return sender._sock

        sender._socket = _open  # type: ignore[method-assign]
        await sender.send(b"F\x10")
        assert sent == [b"F\x10"]
        await sender.send(b"F\x11")
        assert sent == [b"F\x10", b"F\x11"]

    async def test_other_send_errors_are_raised(self) -> None:
        class _Full:
            def sendto(self, datagram: bytes, addr: object) -> None:
                raise BlockingIOError(errno.EAGAIN, "full")

            def close(self) -> None:
                pass

        sender = MfotaSender(lambda: None, interface="lo")
        sender._sock = _Full()  # type: ignore[assignment]
        with pytest.raises(BlockingIOError):
            await sender.send(b"F\x10")

    def test_no_interface_leaves_it_to_the_route_table(self) -> None:
        sender = MfotaSender(lambda: None)
        try:
            assert sender._socket().getsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_IF) == 0
        finally:
            sender.close()


class TestSenders:
    """A sender per mesh: each datagram goes out on its campaign's mesh only."""

    def _senders(self) -> tuple[MfotaSenders, dict[str, list[bytes]]]:
        sent: dict[str, list[bytes]] = {"subghz": [], "2p4ghz": []}
        pairs = []
        for mesh_id, technology, since in (("subghz", "wisun", 5.0), ("2p4ghz", "thread", None)):
            sender = MfotaSender(lambda: None)

            async def _send(datagram: bytes, mesh_id: str = mesh_id) -> None:
                sent[mesh_id].append(datagram)

            def _since(since: float | None = since) -> float | None:
                return since

            sender.send = _send  # type: ignore[method-assign]
            sender.seconds_since_advertisement = _since  # type: ignore[method-assign]
            pairs.append((MulticastMesh(id=mesh_id, technology=technology), sender))
        return MfotaSenders(pairs), sent

    async def test_a_datagram_goes_out_on_its_mesh_only(self) -> None:
        senders, sent = self._senders()
        await senders.send("2p4ghz", b"F\x10")
        assert sent == {"subghz": [], "2p4ghz": [b"F\x10"]}
        assert [m.id for m in senders.meshes()] == ["subghz", "2p4ghz"]

    async def test_a_mesh_it_has_no_sender_for_is_an_os_error(self) -> None:
        """The campaign counts an OSError as a lost packet and keeps pacing."""
        senders, _sent = self._senders()
        with pytest.raises(OSError, match="no lo mesh"):
            await senders.send("lo", b"F")

    def test_each_mesh_has_its_own_advertisement_clock(self) -> None:
        senders, _sent = self._senders()
        assert senders.seconds_since_advertisement("subghz") == 5.0
        assert senders.seconds_since_advertisement("2p4ghz") is None
        assert senders.seconds_since_advertisement("lo") is None
