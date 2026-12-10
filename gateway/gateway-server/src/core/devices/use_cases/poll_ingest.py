# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The one path a poll's answer takes into the devices context.

The mesh transport hands every poll here (``PollIngestPort``), answered or
not, and acknowledges a node's report only once ``ingest`` returns. A call
that raises leaves the report unacknowledged, so the node keeps its retained
changes for the next poll.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers.poll_orchestration import on_device_update

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


class PollIngest:
    """Ingest one poll: the device registry, the polled rows and the handler chain.

    Args:
        store: The record store the handler chain writes through.
        handlers: The post-ingest handler chain, in order.
        device_registry: The device aggregates; None ingests into none.
        polled_rows: The maintained per-device read models a poll must
            reach: each is marked before the chain and rebuilt after it.
    """

    def __init__(
        self,
        *,
        store: Any,
        handlers: Sequence[Callable[..., Any]],
        device_registry: Any = None,
        polled_rows: Sequence[Any] = (),
    ) -> None:
        self._store = store
        self._handlers = list(handlers)
        self._device_registry = device_registry
        self._polled_rows = tuple(polled_rows)
        # The NV property names, read once on the first poll that carries data.
        self._nv_names: dict[str, set[Any]] | None = None

    def ingest(
        self,
        twin: Any,
        update_data: dict[str, Any],
        *,
        full: bool,
        forced_targets: dict[str, list[str]] | None = None,
        forced_latency_ms: float | None = None,
    ) -> None:
        """Ingest one poll of ``twin``: ``update_data`` is its per-poll differential.

        An empty ``update_data`` is a poll that brought nothing (unanswered,
        refused, or answered with no change); it still moves the device's
        connectivity. ``full`` says the poll was a full read; the forced pair
        names the on-demand targets the poll drained and their latency.
        Raises when the poll did not land.
        """
        raw_data = update_data or None
        connectivity = ConnectivityInfo(
            status=twin.status.value,
            poll_count=twin.poll_count,
            response_count=twin.response_count,
            failed_polls=twin.failed_polls,
            last_seen=twin.last_response_time,
            uri=twin.uri,
            registered_at=twin.initial_registration_time,
            max_failed_polls=twin.max_failed_polls,
            next_poll_at=twin.next_poll_at,
            poll_interval_sec=twin.effective_poll_interval_sec or None,
            mesh=twin.mesh_id,
            link_mac=twin.link_mac,
            registrations_received=twin.registrations_received,
            registrations_repeated=twin.registrations_repeated,
            last_registration_at=twin.last_registration_at,
        )
        self._ingest_into_registry(twin, raw_data, connectivity)

        # This device's summary row is now wrong: its connectivity moved,
        # and if the poll carried data its feature state did too. Marked
        # here, before the handler chain, so a chain that raises leaves the
        # row for the next read to rebuild; rebuilt below once the chain
        # has run. Done here rather than in a handler because every ingest
        # passes through here, including on a gateway running with the
        # view-model cache switched off.
        for rows in self._polled_rows:
            rows.mark_dirty(twin.mac)

        result = PollResult(
            device_id=twin.mac,
            success=bool(update_data),
            raw_data=raw_data,
            reason=None if update_data else "no_data",
            connectivity=connectivity,
            is_full=full,
            forced_targets=forced_targets,
            forced_latency_ms=forced_latency_ms,
        )
        on_device_update(self._store, result, self._handlers)

        # Every device is polled between any two reads of a list, so a
        # row left for the read to rebuild puts one build per device on
        # every read. Rebuilding the polled row here, on the write path,
        # leaves the read nothing to do. After the chain, so the row sees
        # the alarm and sync state the chain just wrote.
        for rows in self._polled_rows:
            rows.refresh(twin.mac)

    def _ingest_into_registry(self, twin: Any, raw_data: dict[str, Any] | None, connectivity: ConnectivityInfo) -> None:
        """Merge the poll into the device's aggregates, then check its writes against them.

        A poll that came back empty may not *create* a device. ``ingest``
        upserts, so an unknown device with no payload would re-add a row the
        operator had just deleted, and re-add it as ONLINE, because the twin
        has not yet spent its missed-poll budget. Deleting a device that is
        still on the air is meant to let it re-commission from a confirmed
        full read; silence is not that. Known devices still take the
        connectivity update, which is how a missed poll moves the miss count
        the freshness display colors on.
        """
        device_registry = self._device_registry
        if device_registry is None:
            return
        if raw_data is None and device_registry.get_node(twin.mac) is None:
            return
        device_registry.ingest(
            twin.mac,
            raw_data,
            status=connectivity.status,
            poll_count=connectivity.poll_count,
            response_count=connectivity.response_count,
            failed_polls=connectivity.failed_polls,
            last_seen=connectivity.last_seen,
            uri=connectivity.uri,
            registered_at=connectivity.registered_at,
            max_failed_polls=connectivity.max_failed_polls,
            next_poll_at=connectivity.next_poll_at,
            poll_interval_sec=connectivity.poll_interval_sec,
            mesh=connectivity.mesh,
            link_mac=connectivity.link_mac,
            registrations_received=connectivity.registrations_received,
            registrations_repeated=connectivity.registrations_repeated,
            last_registration_at=connectivity.last_registration_at,
        )
        if not raw_data:
            return
        # Sync verification and NV capture run against the device's merged
        # state. The twin skips both while the device is detached.
        node = device_registry.get_node(twin.mac)
        if node is None:
            return
        if self._nv_names is None:
            from src.core.devices.use_cases.commands.commands_domain import get_nv_property_names

            self._nv_names = get_nv_property_names()
        twin.apply_reported_state(node.get_all_feature_data(), self._nv_names)
