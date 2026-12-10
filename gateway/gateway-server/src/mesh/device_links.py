# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A device's links: which radio, on which mesh, it is reached through.

A node has two identities (see ``firmware/docs/TheoryOfOps.md``):

- **Device id**: the unit, for its life. Everything above the transport keys on
  it (the registry, the node id, the twin, history, commissioning, the
  cloud's ``device_id``). On current firmware it is the main processor's EUI-64 whichever radio is
  in use, so a board that moves from Wi-SUN to Thread stays one device.
- **Link**: one radio's presence on one mesh, named by (mesh, link MAC). The
  link MAC is what the border router's routing graph and topology know the
  node by; the address is where CoAP goes.

The firmware sends ``register`` as ``[link_mac, device_id]``. Older firmware
sends ``[mac]``, which is both. Such a node's and every Wi-SUN node's link MAC is its
device id, so every record keyed before links existed keeps its key.

Only a registration moves a device to a new link (``DeviceLinks.activate``);
the routing-graph seed resolves the link MACs it sees through this map and
never moves anything. The map is persisted (``LinkStore``) so that after a
restart a departed link still in a routing graph resolves to its device. A
device deleted while it is not answering loses its links (``DeviceLinks.drop``).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

log = logging.getLogger(__name__)

EUI64_RE = re.compile(r"^[0-9A-F]{2}(?::[0-9A-F]{2}){7}$")

# A move this soon after the device's last one is refused. A node re-sends
# ``register`` on every advertisement until it is polled on its new link, so a
# genuine move refused here is taken on a later one. A node that changes
# network reboots, and joining takes longer than this on either mesh.
MOVE_HOLDOFF_SEC = 30.0
# A move back to the link the device left this recently is a flap: firmware
# answering on both meshes, or two units claiming one id. It is logged (and,
# by the holdoff, rate-limited), not followed blindly. Such a device would
# re-register every advertisement, so its moves come a holdoff apart; a node
# moved on purpose takes minutes to change network (a reboot, and a Wi-SUN
# join), so a deliberate round trip comes back minutes later.
FLAP_WINDOW_SEC = 120.0


@dataclass(frozen=True)
class MeshLink:
    """One radio's presence on one mesh, and the device it belongs to.

    Attributes:
        mesh_id: The mesh (its radio's id).
        link_mac: The radio's MAC, as the mesh knows it.
        device_id: The unit this link belongs to.
        address: The IPv6 address the link last registered from.
        last_heard: Epoch seconds the link was last heard: its registration,
            or for a link left behind its last answer before the move. The
            active link's freshest value is its twin's last response.
        active: Whether this is the device's link now. Exactly one per device.
    """

    mesh_id: str
    link_mac: str
    device_id: str
    address: str
    last_heard: float | None
    active: bool


class LinkStore(Protocol):
    """Where links persist. Adapter: ``src/infrastructure/persistence/repositories/device_links.py``."""

    def load(self) -> list[MeshLink]: ...

    def save(self, links: Sequence[MeshLink]) -> None:
        """Insert or replace each link (keyed by mesh and link MAC)."""
        ...

    def delete(self, device_id: str) -> None:
        """Remove every link of ``device_id``."""
        ...


def registration_ids(args: Sequence[Any], *, strict: bool) -> tuple[str, str] | None:
    """``(link_mac, device_id)`` from a registration's args, or ``None`` to drop it.

    ``[link_mac, device_id]`` from current firmware, ``[mac]`` from older
    firmware (both ids). With ``strict``, each must be an EUI-64 in the colon
    form the firmware writes (``00:00:5E:EF:10:00:00:0B``); a gateway on real
    radios is strict, so a malformed id (an empty MAC from a firmware bug once
    made a phantom node) is dropped rather than polled. The mock fleet's ids
    (``tst_node-1``) are not EUI-64s, so a mock mesh is not strict, but an id
    must still be a non-empty string.
    """
    if not args or not isinstance(args[0], str):
        return None
    link_mac = args[0]
    device_id = args[1] if len(args) > 1 and args[1] is not None else link_mac
    if not isinstance(device_id, str):
        return None
    for value in (link_mac, device_id):
        if strict and not EUI64_RE.match(value):
            return None
        if not value or value != value.strip():
            return None
    return link_mac, device_id


class DeviceLinks:
    """Every link the gateway has seen, by (mesh, link MAC), and each device's active one."""

    def __init__(self, store: LinkStore | None = None) -> None:
        self._store = store
        self._links: dict[tuple[str, str], MeshLink] = {}
        # Monotonic time of each device's last move, for the holdoff, and the
        # link it left, for flap detection. In memory only: a restart forgets
        # them, which costs at most one unlimited move.
        self._last_move: dict[str, tuple[float, tuple[str, str]]] = {}
        if store is not None:
            try:
                for link in store.load():
                    self._links[(link.mesh_id, link.link_mac)] = link
            except Exception:
                log.exception("Could not load device links; starting with none")

    def device_of(self, mesh_id: str, link_mac: str) -> str | None:
        """The device a link belongs to, or ``None`` when the link is unknown."""
        link = self._links.get((mesh_id, link_mac))
        return link.device_id if link is not None else None

    def links_of(self, device_id: str) -> list[MeshLink]:
        """A device's links, the active one first, then the most recently heard."""
        links = [link for link in self._links.values() if link.device_id == device_id]
        return sorted(links, key=lambda link: (not link.active, -(link.last_heard or 0.0)))

    def active(self, device_id: str) -> MeshLink | None:
        """The device's active link, or ``None`` when it has none on record."""
        return next((link for link in self.links_of(device_id) if link.active), None)

    def refuse_move(self, device_id: str, now: float) -> str | None:
        """Why a move of ``device_id`` is refused now, or ``None`` to allow it.

        A move within ``MOVE_HOLDOFF_SEC`` of the device's last is refused. A
        move back to the link it left within ``FLAP_WINDOW_SEC`` is allowed
        (after the holdoff) but logged as a flap by the caller (``is_flap``).
        ``now`` is monotonic.
        """
        last = self._last_move.get(device_id)
        if last is not None and now - last[0] < MOVE_HOLDOFF_SEC:
            return f"it moved {now - last[0]:.0f} s ago (holdoff {MOVE_HOLDOFF_SEC:.0f} s)"
        return None

    def is_flap(self, device_id: str, mesh_id: str, link_mac: str, now: float) -> bool:
        """Whether moving to (mesh, link) returns to the link the device left within ``FLAP_WINDOW_SEC``."""
        last = self._last_move.get(device_id)
        return last is not None and last[1] == (mesh_id, link_mac) and now - last[0] < FLAP_WINDOW_SEC

    def activate(
        self,
        device_id: str,
        mesh_id: str,
        link_mac: str,
        address: str,
        *,
        heard_at: float,
        left_heard_at: float | None = None,
        now_monotonic: float | None = None,
    ) -> bool:
        """Make (mesh, link) the device's active link, from a registration. Returns whether it moved.

        Persists only what changed: a new link, a move, an address. A repeat
        registration on the active link keeps its stored last-heard time.

        Any other active link of the device's becomes inactive, keeping
        ``left_heard_at`` (its last answer) as its last-heard time when given.
        A link that belonged to another device is taken over: the
        registration is self-reported, and the latest one wins.
        """
        key = (mesh_id, link_mac)
        changed: list[MeshLink] = []
        moved_from: tuple[str, str] | None = None
        for other_key, link in list(self._links.items()):
            if link.device_id == device_id and link.active and other_key != key:
                left = replace(link, active=False, last_heard=left_heard_at or link.last_heard)
                self._links[other_key] = left
                changed.append(left)
                moved_from = other_key
        previous = self._links.get(key)
        if previous is not None and previous.device_id != device_id:
            log.warning(
                f"🔗 Link {link_mac} on {mesh_id} now registers as device {device_id} (was {previous.device_id})"
            )
        current = MeshLink(
            mesh_id=mesh_id,
            link_mac=link_mac,
            device_id=device_id,
            address=address,
            last_heard=heard_at,
            active=True,
        )
        # The active link's freshness is its twin's last answer, so a
        # registration that changes nothing but the time is not written.
        if previous is None or replace(previous, last_heard=heard_at) != current:
            self._links[key] = current
            changed.append(current)
        if moved_from is not None and now_monotonic is not None:
            self._last_move[device_id] = (now_monotonic, moved_from)
        self._save(changed)
        return moved_from is not None

    def forget(self, device_id: str) -> None:
        """Drop the in-memory move history of a device the gateway no longer polls.

        Its links stay on record, so a stale routing-graph entry for one still
        resolves to it.
        """
        self._last_move.pop(device_id, None)

    def drop(self, device_id: str) -> None:
        """Forget a deleted device's links, on record too. If it comes back, it registers anew."""
        self._last_move.pop(device_id, None)
        keys = [key for key, link in self._links.items() if link.device_id == device_id]
        for key in keys:
            del self._links[key]
        if not keys or self._store is None:
            return
        try:
            self._store.delete(device_id)
        except Exception:
            log.exception("Could not delete the links of %s", device_id)

    def all(self) -> Iterable[MeshLink]:
        return list(self._links.values())

    def _save(self, links: list[MeshLink]) -> None:
        if not links or self._store is None:
            return
        try:
            self._store.save(links)
        except Exception:
            log.exception("Could not save device links %s", [(link.mesh_id, link.link_mac) for link in links])
