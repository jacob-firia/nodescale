# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the gateway knows about one node, read from its twin, for campaign decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from src.core.firmware.rules.image_targets import IMAGE_TARGETS

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime


@dataclass(frozen=True)
class NodeFacts:
    """One node, seen from a campaign for ``processor``.

    ``goal`` through ``armed`` are that image target's OTA properties, or for an
    ``app`` campaign the node's ``app`` set (``set``, ``pct``, ``sta``, ``err``;
    a bundle has no armed version). ``versions`` holds each image target's
    running version; :attr:`core_cur` is the self-applied one's, the main
    processor's: the receiver runs there whichever target the image is for.
    """

    node_id: str
    name: str
    device_type: str | None
    online: bool
    last_seen: datetime | None
    goal: float | str | None
    """The target's goal as last reported; ``-v`` once the enrollment write has landed.
    For an ``app`` campaign ``app.set``, ``"-<app>@<version>"`` once enrolled."""
    pct: int | None
    state: int | None
    error: int | None
    armed: float | None
    """The target's armed property. A fed target has none: its ARMED speaks for ``|goal|``."""
    processor: str = ""
    versions: Mapping[str, float | None] = field(default_factory=dict)
    """Each image target's running version, by id."""
    depth: int | None = None
    mesh_id: str | None = None
    """The mesh the node was last polled on; None before its first poll."""
    app_cur: str | None = None
    """The running bundle, ``"<app>@<version>"``; None for none, or a node with no ``app`` set."""
    runs_apps: bool | None = None
    """Whether the node reports the ``app`` feature set (it runs applications); None before its first poll."""

    @property
    def cur(self) -> float | str | None:
        """The running version of the campaign's processor (an ``app`` campaign's: the bundle)."""
        if self.processor == "app":
            return self.app_cur
        return self.versions.get(self.processor)

    @property
    def core_cur(self) -> float | None:
        """The main SoC's version: the self-applied target's."""
        target = IMAGE_TARGETS.self_target()
        return self.versions.get(target.id) if target is not None else None
