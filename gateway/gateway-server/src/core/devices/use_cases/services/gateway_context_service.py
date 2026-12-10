# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GatewayContextService — the gateway-side context a pack's view-model builder reads.

The core assembles one context per device for the view-model builders: a
fleet-wide base, built once per rebuild, and per-device fields merged onto
it. The core fills only what it owns (when the device was last heard, and the
sync state of each property written to it). Everything else comes from the
product's ``ViewContextSource`` (``PackServices.view_context``), which knows
what its device kinds need. A product whose packs give none builds no base
context at all, so a view-model builder sees only the per-device fields.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol, cast

from src.core.devices.rules.extract_snapshot import GatewayContext
from src.core.shared.clock import now as clock_now

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.devices.node_domain import Node


class ViewContextSource(Protocol):
    """What a pack adds to the gateway context its view-model builders read.

    ``base`` is the fleet-wide part at ``now`` (the gateway clock), or None
    while the pack has nothing to say yet, for instance before a service it
    reads has started. ``for_node`` returns the fields one device adds on top
    of the merged context it is handed, or None for none.
    """

    def base(self, now: datetime) -> Mapping[str, Any] | None: ...

    def for_node(self, node: Node, base: Mapping[str, Any]) -> Mapping[str, Any] | None: ...


class GatewayContextService:
    def __init__(
        self,
        source: ViewContextSource | None = None,
        commands_manager: Any | None = None,
    ) -> None:
        self._source = source
        # Source of per-device property sync state. Needed because the
        # ``node.commands`` attribute exists only on the device aggregate,
        # never on the plain Node this service is given --
        # so without it sync_states is silently always empty here.
        self._commands_manager = commands_manager

    def build_base(self) -> GatewayContext | None:
        """Build the fleet-wide context (no per-device merging).

        Returns:
            The source's base context, or None when there is no source or it
            has nothing yet.
        """
        if self._source is None:
            return None
        # The gateway clock, not the wall clock, so a context built in a test
        # under a frozen clock reads that clock.
        return cast("GatewayContext | None", self._source.base(clock_now()))

    def build_for_node(
        self,
        node: Node,
        last_seen: datetime | None = None,
        base: GatewayContext | None = None,
    ) -> GatewayContext:
        """Build one device's context: the fleet-wide base plus its own fields.

        Args:
            node: Domain Node aggregate to read per-device state from.
            last_seen: Pre-computed last_seen datetime (timezone-aware). When
                provided, overrides the node-attribute lookup for last_seen_iso.
            base: Pre-built fleet-wide context from a prior build_base() call.
                When provided, build_base() is not called again, avoiding
                redundant source calls inside fleet iteration loops. When
                None, build_base() is called to construct the base context.

        Returns:
            The context with fleet-wide and per-device fields merged.
        """
        resolved_base = base if base is not None else (self.build_base() or GatewayContext())
        result = self._merge_per_device_ctx(resolved_base, node, last_seen=last_seen)
        if self._source is not None:
            extra = self._source.for_node(node, result)
            if extra:
                result.update(cast("GatewayContext", extra))
        return result

    def _merge_per_device_ctx(
        self,
        base: Mapping[str, Any],
        node: Node,
        last_seen: datetime | None = None,
    ) -> GatewayContext:
        """Extend the fleet-wide context with the core's per-device fields."""
        result = cast("GatewayContext", dict(base))

        # last_seen_iso — prefer the caller-supplied datetime; otherwise read
        # when the device was last heard from its connectivity, where the domain
        # Node keeps it as an epoch. The Node has no ``last_seen`` attribute of
        # its own, so reading only that left every caller that passed nothing
        # (ingest, boot priming, the fleet rebuilds) without it, and an offline
        # device's chain read "last seen unknown". The attribute stays as the
        # last resort for the device aggregates that do carry one.
        if last_seen is None:
            last_seen = _connectivity_last_seen(node) or getattr(node, "last_seen", None)
        if last_seen is not None:
            result["last_seen_iso"] = last_seen.isoformat()

        # Per-device property sync state. Read from ``node.commands`` when the
        # caller passed a device aggregate, and otherwise from the commands
        # manager by device id: the plain ``Node`` this service is usually
        # handed has no ``commands`` attribute at all, so the getattr below
        # returned None every time and this context field was dead. Anything
        # downstream that reads it -- drift alarms, and the pre-poll
        # in-service decision -- saw nothing on those paths.
        #
        # Fetch, never create. Constructing a manager here would be
        # destructive: a manager seeds itself from the durable sync table
        # exactly once, on construction, and the write path for a device this
        # gateway has not registered records the operator's target in that
        # table and nowhere else. Build the manager before the device
        # registers -- which boot priming would do for every known device --
        # and it seeds from the pre-reboot table, the operator's newer write
        # never reaches it, and the gateway pushes the stale value back to the
        # device and calls it synced. A device with no manager yet simply has
        # no sync state to report here.
        commands = getattr(node, "commands", None)
        if commands is None and self._commands_manager is not None:
            commands = self._commands_manager.get_existing_sync_manager(node.device_id)
        if commands is not None and hasattr(commands, "get_all_property_sync_states"):
            sync_states = commands.get_all_property_sync_states()
            if sync_states:
                result["sync_states"] = sync_states

        return result


def _connectivity_last_seen(node: Any) -> datetime | None:
    """When *node* was last heard, from its connectivity epoch, or None."""
    epoch = getattr(getattr(node, "connectivity", None), "last_seen", None)
    if isinstance(epoch, bool) or not isinstance(epoch, int | float):
        return None
    return datetime.fromtimestamp(float(epoch), tz=UTC)
