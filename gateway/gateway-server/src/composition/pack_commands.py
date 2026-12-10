# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Join the command handlers the packs register to the core's own.

A pack puts the engine behind a command kind in ``PackServices.command_handlers``,
from its lifespan builder or its late start. The core reads them once every
late start has run, when it builds its ``CommandService``. Each kind has one
handler: a kind the core already handles, or one two packs both handle, stops
startup with a ``PackConflictError`` naming every clash, as any other clash
between packs does. A key that names no command kind stops it too, since no
command could ever reach that handler.

Once the ``CommandService`` is built, the core hands it to each of the packs'
``PackServices.on_command_service`` callbacks, for a pack service that issues
commands of its own.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.composition.errors import PackConflictError
from src.core.observability.use_cases.event_kind import CommandKind

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = ["hand_over_command_service", "merge_command_handlers"]

log = logging.getLogger(__name__)


def merge_command_handlers(
    core_handlers: Mapping[CommandKind, Any],
    by_pack: Iterable[tuple[str, Mapping[str, Any]]],
) -> dict[CommandKind, Any]:
    """The core's handlers with every pack's added, keyed by command kind.

    ``by_pack`` pairs each pack's id with the handlers it registered, in
    composition order. Raises ``PackConflictError`` naming each kind handled
    twice and each key that is no command kind.
    """
    merged: dict[CommandKind, Any] = dict(core_handlers)
    owners: dict[CommandKind, list[str]] = {kind: ["the core"] for kind in merged}
    unknown: list[str] = []
    for pack_id, handlers in by_pack:
        for key, handler in handlers.items():
            try:
                kind = CommandKind(key)
            except ValueError:
                unknown.append(f"pack {pack_id!r} registers a handler for {key!r}, which is no command kind")
                continue
            owners.setdefault(kind, []).append(pack_id)
            merged.setdefault(kind, handler)
    clashes = [
        f"command kind {kind.value!r} is handled by {' and '.join(who)}" for kind, who in owners.items() if len(who) > 1
    ]
    if clashes or unknown:
        raise PackConflictError([*clashes, *unknown])
    return merged


def hand_over_command_service(built: Iterable[tuple[str, Any]], command_service: Any) -> None:
    """Hand *command_service* to every pack's ``on_command_service`` callbacks, in pack order.

    ``built`` pairs each pack's id with the ``PackServices`` its lifespan
    builder returned. A callback that raises is logged, naming its pack, and
    the rest still run: one pack's service that cannot take the command
    service must not leave another's without it.
    """
    for pack_id, served in built:
        for callback in served.on_command_service:
            try:
                callback(command_service)
            except Exception:
                log.exception("pack %r could not take the command service", pack_id)
