# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the packs record for a node the gateway has just discovered.

When a node the gateway has never seen answers its first full poll, the
gateway auto-commissions it: it names and places the node and stores its
``NodeConfig``. A pack may record defaults of its own for every such node
(``PackRegistration.discovered_device_defaults``), say the settings a node of
its kind starts with. Each is called once the node's record is stored, with
the Store, the database session the commissioning uses and the new
node's id, and writes what it records through the Store. One that raises
is logged, and the node is commissioned all the same.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

__all__ = [
    "discovered_device_defaults",
    "record_discovered_device_defaults",
    "register_discovered_device_defaults",
    "reset_discovered_device_defaults",
]

log = logging.getLogger(__name__)

#: Each called with (the Store, the commissioning's database session, the new node's id).
_defaults: tuple[Callable[[Any, Any, str], None], ...] = ()


def register_discovered_device_defaults(defaults: Iterable[Callable[[Any, Any, str], None]]) -> None:
    """Make these the defaults recorded for a discovered node, in pack order."""
    global _defaults
    _defaults = tuple(defaults)


def reset_discovered_device_defaults() -> None:
    """Record none, as a fresh process does."""
    global _defaults
    _defaults = ()


def discovered_device_defaults() -> tuple[Callable[[Any, Any, str], None], ...]:
    """The registered defaults, in pack order."""
    return _defaults


def record_discovered_device_defaults(store: Any, db: Any, node_id: str) -> None:
    """Record every pack's defaults for a node just discovered and stored as ``node_id``."""
    for record in _defaults:
        try:
            record(store, db, node_id)
        except Exception:
            log.exception("Recording %r for the discovered node %s failed", record, node_id)
