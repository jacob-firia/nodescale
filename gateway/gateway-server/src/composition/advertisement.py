# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Compose what the mesh advertisement carries, and when its recurring sends begin.

**The word.** A pack that gives the advertisement's word
(``PackRegistration.broadcast_status_provider``) builds its provider from the
word last broadcast before the restart, so the first advertisement after a
reboot replays what the nodes last heard instead of a blank word. The last
broadcast is read from the product's broadcast store
(``PackRegistration.broadcast_state``, the first pack's that keeps one;
``composed_broadcast_state``), which never raises and answers None when it
holds no record, as with no pack keeping one; either way the seed is 0. With no pack giving a
provider, every advertisement carries 0. ``check_composition`` refuses two
packs giving one, so the first is the only.

**The gate.** The gateway sends one advertisement at once, so nodes register,
and holds the recurring ones until its advertise gate opens, so they carry a
word someone has decided. A pack that decides the word at startup holds the
gate (``PackServices.advertise_gate``): once every late start has run, the
core hands it the mesh service, and the pack opens the gate when its word is
decided. With no pack holding it, the core opens it at once, so discovery
never waits out the gate's timeout. A holder that raises gets the gate opened
for it, for the same reason.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.composition.errors import PackConflictError
from src.mesh.broadcast_status import NullBroadcastStatusProvider

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from src.composition.contract import PackRegistration, PackServices
    from src.mesh.broadcast_status import BroadcastStatusProvider

__all__ = ["composed_broadcast_state", "composed_broadcast_status", "hand_over_advertise_gate", "open_advertise_gate"]

log = logging.getLogger(__name__)


class _NoBroadcastRecord:
    """The broadcast-state store of a product whose packs keep none.

    Nothing in such a product broadcasts a fleet word, so there is never a
    record to read, and a write has nowhere to go.
    """

    def set_last_broadcast(
        self,
        *,
        word: int,
        source_kind: str,
        source_subsystem: str | None = None,
        source_actor: str | None = None,
    ) -> None:
        del word, source_kind, source_subsystem, source_actor

    def get_last_broadcast(self) -> dict[str, Any] | None:
        return None


def composed_broadcast_state(packs: Iterable[PackRegistration], session_factory: Callable[[], Any]) -> Any:
    """The last-broadcast store: the first pack's that keeps one, else none."""
    for pack in packs:
        if pack.broadcast_state is not None:
            return pack.broadcast_state(session_factory)
    return _NoBroadcastRecord()


def _seed_word(broadcast_state_repo: Any) -> int:
    record = broadcast_state_repo.get_last_broadcast()
    return int(record["word"]) if record and record.get("word") is not None else 0


def composed_broadcast_status(packs: Iterable[PackRegistration], broadcast_state_repo: Any) -> BroadcastStatusProvider:
    """The composed packs' broadcast provider, seeded with the last word broadcast; Null when none gives one."""
    for pack in packs:
        if pack.broadcast_status_provider is not None:
            return pack.broadcast_status_provider(_seed_word(broadcast_state_repo))
    return NullBroadcastStatusProvider()


def open_advertise_gate(mesh_service: Any) -> None:
    """Release the mesh's recurring advertisements now.

    Never raises: it runs where a failure has already happened, so it does
    nothing when there is no gateway to open.
    """
    signal_ready = getattr(getattr(mesh_service, "gateway", None), "signal_advertise_ready", None)
    if signal_ready is not None:
        signal_ready()


def hand_over_advertise_gate(built: Iterable[tuple[str, PackServices]], mesh_service: Any) -> None:
    """Hand the advertise gate to the one pack that holds it, or open it now when none does.

    ``built`` pairs each pack's id with what one of its lifespan builders
    returned. Raises ``PackConflictError`` when more than one pack holds it:
    each would open it when its own word was decided, and the first to do so
    would send the other's undecided.
    """
    holders = [(pack_id, served.advertise_gate) for pack_id, served in built if served.advertise_gate is not None]
    owners = list(dict.fromkeys(pack_id for pack_id, _ in holders))
    if len(owners) > 1:
        raise PackConflictError([f"advertise_gate is held by {' and '.join(owners)}; one pack at most may hold it"])
    if not holders:
        open_advertise_gate(mesh_service)
        return
    owner, hold = holders[0]
    try:
        hold(mesh_service)
    except Exception:
        log.exception("The advertise gate's holder (%s) failed; opening the gate", owner)
        open_advertise_gate(mesh_service)
