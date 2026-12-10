# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a pack adds to the gateway's cloud telemetry lines.

``create_app`` installs here what the composed packs declare
(``PackRegistration``):

- The activity feed (``telemetry.device_event``) ships an allowlist of event
  kinds. A pack adds its own kinds (``feed_events``), each with what its line
  adds from the event, and names the commands whose ``command_issued`` stays
  off the feed (``feed_quiet_commands``) because an event the command records
  later describes the same act and says more.
- The counted alarm set (``telemetry.alarm_counted_set``) is recomputed when a
  poll reports a property that can move a device into or out of the alarms the
  site counts. Which properties those are is the pack's to say
  (``alarm_scope_properties``).

Pure module: no imports beyond the standard library.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    #: What a feed event's line adds: called with the event, returns fields by name.
    FeedFields = Callable[[Any], Mapping[str, Any]]

__all__ = ["PACK_TELEMETRY", "PackTelemetry"]


class PackTelemetry:
    """The telemetry the composed packs add, installed once per composed app."""

    def __init__(self) -> None:
        self._feed_events: Mapping[str, FeedFields | None] = MappingProxyType({})
        self._quiet_commands: frozenset[str] = frozenset()
        self._scope_properties: frozenset[tuple[str, str]] = frozenset()

    def install(
        self,
        *,
        feed_events: Iterable[tuple[str, FeedFields | None]] = (),
        quiet_commands: Iterable[str] = (),
        scope_properties: Iterable[tuple[str, str]] = (),
    ) -> None:
        """Make these the packs' telemetry, replacing any installed before.

        Raises ``ValueError`` naming each event kind two packs ship on the
        feed, and then leaves the installed telemetry as it was: two packs
        would each say what the kind's line carries.
        """
        events: dict[str, FeedFields | None] = {}
        twice: list[str] = []
        for kind, fields in feed_events:
            if kind in events:
                twice.append(kind)
            events[kind] = fields
        if twice:
            raise ValueError(f"more than one pack ships event kind(s) {sorted(set(twice))} on the activity feed")
        self._feed_events = MappingProxyType(events)
        self._quiet_commands = frozenset(quiet_commands)
        self._scope_properties = frozenset(scope_properties)

    def reset(self) -> None:
        self.install()

    def feed_events(self) -> Mapping[str, FeedFields | None]:
        """The event kinds the packs ship on the activity feed, each with what its line adds, or None."""
        return self._feed_events

    def quiet_commands(self) -> frozenset[str]:
        """The command kinds whose ``command_issued`` stays off the activity feed."""
        return self._quiet_commands

    def scope_properties(self) -> frozenset[tuple[str, str]]:
        """The ``(feature set, property)`` pairs whose reported change marks the counted alarm set dirty."""
        return self._scope_properties


#: The telemetry of the product the process composed.
PACK_TELEMETRY = PackTelemetry()
