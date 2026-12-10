# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Devices context composition — service construction wired at app startup.

The composition root in ``src/app.py`` calls each ``build_*()`` /
``wire_*()`` factory below to bring up the devices context. All factories
take their dependencies as parameters; no infrastructure adapter is
constructed here. Adapter construction (Repositories, Providers) lives in
``src/app.py``.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.devices.records import NodeConfig
from src.core.shared.bulk_jobs.event_log import EventLog

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger(__name__)


def _make_node_persisted_observer(
    event_log: EventLog,
) -> Callable[[str, Any, str | None], None]:
    """Build observer that records NodeConfig writes to the audit event log.

    Hydration writes (``source="hydration"``) are skipped to avoid replaying every
    node into the audit log on startup.
    """

    def _observer(node_id: str, config: Any, source: str | None) -> None:
        if source == "hydration":
            return
        if config is None:
            event_log.record(
                job_id="",
                event_type="node_deleted",
                details={"node_id": node_id, "source": source or "unknown"},
            )
            return
        event_log.record(
            job_id="",
            event_type="node_persisted",
            details={
                "node_id": node_id,
                "device_id": getattr(config, "device_id", None),
                "source": source or "unknown",
            },
        )

    return _observer


def wire_node_index_to_store(store: Any, node_index: Any) -> None:
    """Keep the MAC ↔ node_id index in step with NodeConfig writes.

    The startup hydration loop fills the index only once, so without this
    every device commissioned while the gateway runs would stay absent from it
    until the next restart, silently breaking each consumer that bridges a
    node_id back to live device state (``DeviceRegistry.get_by_node``,
    ``Device.node_id``, the alarm status-change observer's
    ``node_for_mac``, and the pack routes that look a device up by
    ``device_for_node``).

    One store observer covers every commissioning path — auto-commission, the
    wizard, bulk commissioning, re-link, delete — instead of a ``link()`` call
    per call site that the next path would forget to add.
    """

    def _observer(node_id: str, config: Any, _source: str | None) -> None:
        if config is None:
            node_index.unlink_node(node_id)
            return
        device_id = getattr(config, "device_id", None)
        if device_id:
            node_index.link(device_id, node_id)
        else:
            # Decommissioned: the node outlives the link to its hardware.
            node_index.unlink_node(node_id)

    store.register_observer(NodeConfig, _observer)
    log.info("Registered NodeConfig observer for NodeIndex")


def build_bulk_event_log(store: Any) -> EventLog:
    """Create the bulk audit event log and register the NodeConfig observer.

    The bulk EventLog is a separate ring-buffer audit log used by Store
    observers and bulk-job orchestrators; it is distinct from the firmware
    rollout event log and the per-device DeviceEventLog. The composition root
    (the lifespan in ``src/app.py``) publishes it on ``app.state``.
    """
    bulk_event_log = EventLog(max_events=500)
    store.register_observer(NodeConfig, _make_node_persisted_observer(bulk_event_log))
    log.info("Registered NodeConfig observer for bulk_event_log")
    return bulk_event_log


def build_device_event_log(mesh_service: Any) -> Any:
    """Create the per-device + global event log ring buffers.

    Caller registers the returned event log with the service registry on success
    or marks ``device-event-log`` failed.
    """
    from src.core.observability.use_cases.event_log import DeviceEventLog

    device_event_log = DeviceEventLog(per_feature_set_capacity=100, global_capacity=2000)
    mesh_service.register_write_observer(device_event_log.record_command)
    log.info("DeviceEventLog initialized")
    return device_event_log
