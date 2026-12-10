# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The multicast FOTA datagram path: per mesh, one reused UDP socket to ``[ff03::1]:2114``.

Separate from ``udp6_rpc`` on purpose: the payload is the campaign's binary
fragment format, not a CBOR RPC, and a campaign sends hundreds of packets per
pass, so each socket is opened once rather than per send. A datagram leaves by
its mesh's interface (``IPV6_MULTICAST_IF``), as that mesh's advertisement does,
so it reaches only the mesh the campaign is on: wsbrd MPL-wraps it into the
Wi-SUN PAN, and OpenThread forwards a realm-local multicast across the Thread
partition the same way.

In local development and the e2e suite (in-memory transports installed) there is
no mesh to reach, so datagrams are counted and dropped.
"""

from __future__ import annotations

import errno
import logging
import socket
from typing import TYPE_CHECKING

from src.core.shared.clock import monotonic
from src.mesh.transport_factory import get_transport_overrides
from src.mesh.wire import ALL_NODES, MFOTA_PORT

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from src.core.mfota.entities import MulticastMesh

log = logging.getLogger(__name__)

MFOTA_HOP_LIMIT = 64

# What a send on a socket pinned to an interface that has since gone returns.
# Recreating the mesh's container (openthread's wpan0, wsbrd's tun0) gives the
# interface a new index, and the old one is unreachable from then on.
_INTERFACE_GONE = frozenset({errno.ENETUNREACH, errno.ENODEV, errno.ENXIO, errno.EADDRNOTAVAIL})


class MfotaSender:
    """One mesh's datagram path.

    Args:
        last_advertisement_at: returns the monotonic time of the last
            advertisement on the mesh it sends on, or None before the first.
        interface: the host interface of that mesh, or None to leave it to the
            route table (an in-memory mesh, which has none).
    """

    def __init__(self, last_advertisement_at: Callable[[], float | None], interface: str | None = None) -> None:
        self._last_advertisement_at = last_advertisement_at
        self._interface = interface
        self._sock: socket.socket | None = None
        self.dropped = 0
        """Datagrams discarded because the in-memory transports are installed."""

    async def send(self, datagram: bytes) -> None:
        """Send one datagram; raises OSError when the interface refuses it.

        A plain non-blocking ``sendto``, not ``loop.sock_sendto``: uvloop, the
        production loop, does not implement the latter. At a campaign's rate the
        send buffer never fills, and if it did the BlockingIOError is an OSError,
        which the campaign already counts as a lost packet.
        """
        if get_transport_overrides()[1] is not None:
            self.dropped += 1
            return
        try:
            self._socket().sendto(datagram, (ALL_NODES, MFOTA_PORT))
        except OSError as exc:
            if exc.errno not in _INTERFACE_GONE or self._interface is None:
                raise
            # The socket is pinned to the interface's index as it was when it
            # opened. Pin it again to whatever the name is now, and try once.
            log.warning("Multicast send on %s failed (%s); reopening on its current index", self._interface, exc)
            self.close()
            self._socket().sendto(datagram, (ALL_NODES, MFOTA_PORT))

    def seconds_since_advertisement(self) -> float | None:
        t = self._last_advertisement_at()
        return None if t is None else monotonic() - t

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    def _socket(self) -> socket.socket:
        if self._sock is None:
            sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_HOPS, MFOTA_HOP_LIMIT)
            if self._interface is not None:
                sock.setsockopt(
                    socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_IF, socket.if_nametoindex(self._interface)
                )
            sock.setblocking(False)
            sock.bind(("::", 0))
            self._sock = sock
        return self._sock


class MfotaSenders:
    """Satisfies ``MfotaTransportPort``: a sender per mesh, by mesh id.

    Args:
        senders: Each mesh and its sender, the gateway's first mesh first.
    """

    def __init__(self, senders: Sequence[tuple[MulticastMesh, MfotaSender]]) -> None:
        self._meshes = [mesh for mesh, _sender in senders]
        self._senders = {mesh.id: sender for mesh, sender in senders}

    def meshes(self) -> list[MulticastMesh]:
        return list(self._meshes)

    async def send(self, mesh_id: str, datagram: bytes) -> None:
        """Send one datagram on ``mesh_id``; raises OSError when its interface refuses it or it has gone."""
        sender = self._senders.get(mesh_id)
        if sender is None:
            raise OSError(f"no {mesh_id} mesh to send on")
        await sender.send(datagram)

    def seconds_since_advertisement(self, mesh_id: str) -> float | None:
        sender = self._senders.get(mesh_id)
        return sender.seconds_since_advertisement() if sender is not None else None

    @property
    def dropped(self) -> int:
        """Datagrams discarded on every mesh because the in-memory transports are installed."""
        return sum(sender.dropped for sender in self._senders.values())

    def close(self) -> None:
        for sender in self._senders.values():
            sender.close()
