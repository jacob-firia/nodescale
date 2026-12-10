# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Wires the generic summary read model to the gateway's real inputs.

``SummaryReadModel`` is deliberately ignorant of where a summary comes from.
This is the layer that knows: it reads the same store, node registry, alarm
counts and sync manager the list endpoint reads today, and calls the same
``build_device_summary``. What changes is how often — once per device per
change, instead of once per device per request.

## Keyed by MAC, not node id

Triggers arrive from the poll path, which speaks MAC addresses. Alarms speak
node ids. Keying on the MAC makes the common, high-frequency path a direct
set insert and pushes the translation onto the rarer one, where
``mark_dirty_by_node`` resolves it through the config store.

## Trigger inventory

``build_device_summary`` reads seven inputs. Each needs something to invalidate
it, and an input with nothing pointing at it is a row that goes quietly wrong:

| input | what changes it | trigger |
|---|---|---|
| ``config`` (name, detached) | commissioning, rename | ``mark_dirty`` on config write |
| ``node`` feature data | a CoAP poll landing | ``refresh`` from the poll path |
| ``node`` connectivity | a poll failing, a node going offline | same path, same trigger |
| alarm counts | an alarm firing, clearing, being acked | ``mark_dirty_by_node`` |
| ``nv`` view | an NV write settling | ``mark_dirty`` from the write path |
| ``sync_summary`` | a write starting or converging | **none — see below** |
| ``commissioned`` | commissioning completing | ``mark_dirty`` on config write |
| ``setup_incomplete`` | a rename, a commission setting syncing, the service stamp | ``config_written``; the poll path |

Live write-sync state is read straight from the commands manager, which emits
nothing to subscribe to. Rather than assert a complete trigger set and serve
quietly stale rows where it is not, the model takes ``max_stale_seconds``: any
input nothing marks is wrong for at most that long. A write's sync state
settles on the device's polls, and the poll path rebuilds its row, so in
practice the bound only ever catches a device that has stopped answering.

``setup_incomplete`` is asked only of a product that turns on the setup status
option. Its inputs are the node's name and service stamp, which live on its
config, and its commission settings' sync state, which converges on a poll.
The service subscribes ``config_written`` to config writes when it is given the
question, so the read after a rename or after putting a node in service already
shows the new status; the poll that confirms a setting rebuilds the row anyway.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.devices.aggregate.summary_read_model import SummaryReadModel
from src.core.devices.node_queries import (
    configs_by_device_id,
    get_all_configs,
    get_commissioned,
    get_position_nv_view,
)
from src.core.devices.records import NodeConfig
from src.core.devices.rules.summarize_sync import summarize_sync_states
from src.core.devices.use_cases.queries.build_device_summary import build_device_summary

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import StorePort
    from src.core.devices.schemas.node import NodeSummaryFlat
    from src.core.devices.use_cases.property_sync_manager import CommandsManager
    from src.core.devices.use_cases.queries.list_devices import AlarmCountsFn

#: How long an input with no trigger may stay wrong. Well inside the cadence at
#: which an operator would notice a row disagreeing with a device page, and far
#: enough above the poll interval that the sweep is not the dominant cost.
DEFAULT_MAX_STALE_SECONDS = 30.0


class DeviceSummaryService:
    """The gateway's maintained device summaries.

    Args:
        store: Where configs, NV views and commissioning state live.
        node_registry: Connectivity and feature data.
        get_alarm_counts_fn: ``(node_id) -> AlarmCounts``.
        commands_manager: Live per-property sync state. Read live, not from the
            durable table, for the same reason the list endpoint does: that
            table only refreshes on a *successful* poll, so a device that just
            went dark would report its last pre-outage status — exactly when an
            operator most wants to know a write did not land.
        max_stale_seconds: The backstop above. None disables it.
        setup_incomplete_fn: ``(node_id) -> bool``, whether that node's
            commissioning checklist is incomplete. Given only when the product
            turns on the setup status option; None derives every status as
            before.
    """

    def __init__(
        self,
        *,
        store: StorePort,
        node_registry: NodeRegistry,
        get_alarm_counts_fn: AlarmCountsFn,
        commands_manager: CommandsManager | None = None,
        max_stale_seconds: float | None = DEFAULT_MAX_STALE_SECONDS,
        setup_incomplete_fn: Callable[[str], bool] | None = None,
    ) -> None:
        self._store = store
        self._node_registry = node_registry
        self._get_alarm_counts = get_alarm_counts_fn
        self._commands_manager = commands_manager
        self._setup_incomplete = setup_incomplete_fn
        # Each device's config, from the listing that started the current
        # drain; see _config_for.
        self._configs: dict[str, NodeConfig] = {}
        self._model: SummaryReadModel[NodeSummaryFlat] = SummaryReadModel(
            list_device_ids=self._device_ids,
            build_one=self._build_one,
            max_stale_seconds=max_stale_seconds,
        )

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def all_summaries(self) -> list[NodeSummaryFlat]:
        """Every device's summary, in the order the store yields its configs.

        Same list, same order, same objects a from-scratch build produces —
        that equivalence is what the parity test pins down, and it is what lets
        the list endpoint swap its data source without touching its filtering,
        sorting or faceting.
        """
        return self._model.all_summaries()

    @property
    def fleet_version(self) -> int:
        return self._model.fleet_version

    def stats(self) -> dict[str, int]:
        return self._model.stats()

    # ------------------------------------------------------------------
    # Invalidation
    # ------------------------------------------------------------------

    def mark_dirty(self, device_id: str) -> None:
        """Invalidate one device by MAC. The poll and write paths call this."""
        self._model.mark_dirty(device_id)

    def refresh(self, device_id: str) -> None:
        """Rebuild one device's row now, by MAC. The poll path calls this once
        the poll has landed, so the next list read has nothing to rebuild."""
        self._model.refresh(device_id)

    def mark_dirty_by_node(self, node_id: str) -> None:
        """Invalidate one device by node id. The alarm path calls this.

        A node id with no config resolves to nothing, which is the right
        answer: an alarm against a device the gateway does not know about has
        no summary row to invalidate.
        """
        for config in get_all_configs(self._store):
            if config.node_id == node_id:
                self._model.mark_dirty(config.device_id)
                return

    def config_written(self, _key: str, record: Any, _source: str | None) -> None:
        """Store observer for node configs: invalidate the written device's row.

        Subscribed only when the setup status option is on, where a node's name
        and service stamp decide its status.
        """
        if record is not None:
            self._model.mark_dirty(record.device_id)

    def mark_all_dirty(self) -> None:
        """Invalidate the fleet, for a change to the context rather than a device."""
        self._model.mark_all_dirty()

    def evict(self, device_id: str) -> None:
        self._model.evict(device_id)

    # ------------------------------------------------------------------
    # Internals — the same reads the request path does, one device at a time
    # ------------------------------------------------------------------

    def _device_ids(self) -> list[str]:
        configs = get_all_configs(self._store)
        self._configs = configs_by_device_id(self._store)
        return [config.device_id for config in configs]

    def _config_for(self, device_id: str) -> NodeConfig | None:
        """The device's config, answered as a scan of every config would.

        Every drain lists the devices first, and that listing indexes their
        configs, so rebuilding N rows costs one pass rather than N. An indexed
        config is used only while the store still holds that very record under
        its node id (one keyed get); a config written since, or a device
        the listing never saw, falls back to the scan.
        """
        config = self._configs.get(device_id)
        if config is not None and self._store.get(NodeConfig, config.node_id) is config:
            return config
        for config in get_all_configs(self._store):
            if config.device_id == device_id:
                return config
        return None

    def _build_one(self, device_id: str) -> NodeSummaryFlat | None:
        config = self._config_for(device_id)
        if config is None:
            return None
        node = self._node_registry.get(config.device_id)
        feature_sets = node.get_all_feature_data() if node else {}
        counts = self._get_alarm_counts(config.node_id)
        return build_device_summary(
            config,
            node,
            feature_sets,
            active_unacknowledged=counts.active_unacknowledged,
            active_acknowledged=counts.active_acknowledged,
            rtn_count=counts.rtn,
            annunciated=counts.annunciated,
            position_nv=get_position_nv_view(self._store, config.node_id),
            sync_summary=self._sync_summary_for(config.device_id),
            commissioned=get_commissioned(self._store, config.node_id),
            setup_incomplete=self._setup_incomplete(config.node_id) if self._setup_incomplete else False,
        )

    def _sync_summary_for(self, device_id: str):  # type: ignore[no-untyped-def]
        if self._commands_manager is None:
            return None
        manager = self._commands_manager.get_existing_sync_manager(device_id)
        if manager is None:
            return None
        return summarize_sync_states(manager.get_all_property_sync_states())
