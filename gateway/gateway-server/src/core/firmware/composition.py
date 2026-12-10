# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Firmware context composition — service construction wired at app startup.

The composition root in ``src/app.py`` selects the FirmwareProvider adapter
(filesystem or mock) and constructs the NodeAdapter, then calls
``build_firmware`` to bring up ``RolloutCoordinator``. The companion
``build_bulk_commissioning_service`` lives under
``src/core/commissioning/composition.py`` because BulkCommissioningService
is a commissioning-context service — it just happens to be wired in the
same startup step.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.firmware.use_cases.rollout_coordinator import RolloutCoordinator
from src.core.firmware.use_cases.rollout_history_ring import RolloutHistoryRing
from src.core.shared.bulk_jobs.event_log import EventLog

if TYPE_CHECKING:
    from pathlib import Path

    from src.core.shared.ports import TaskSpawnerPort

log = logging.getLogger(__name__)


async def build_firmware(
    *,
    db: Any,
    store: Any,
    mesh_service: Any,
    node_adapter: Any,
    settings_path: Path,
    spawner: TaskSpawnerPort,
    node_registry: Any = None,
    firmware_provider: Any = None,
) -> tuple[Any, EventLog, RolloutHistoryRing]:
    """Construct firmware services and start the coordinator.

    Returns ``(rollout_coordinator, firmware_event_log, rollout_history_ring)``.
    """
    # Sized for one fleet-scale rollout's real events: a few per device per
    # processor across hundreds of devices. The ring is shared by every rollout,
    # so undersizing it means a large rollout evicts the history — including the
    # failures — of the rollouts before it.
    firmware_event_log = EventLog(max_events=2500)
    rollout_history_ring = RolloutHistoryRing(max_entries=200)
    rollout_coordinator = RolloutCoordinator(
        db=db,
        node_adapter=node_adapter,
        event_log=firmware_event_log,
        history_ring=rollout_history_ring,
        settings_path=settings_path,
        spawner=spawner,
        store=store,
        mesh_service=mesh_service,
        node_registry=node_registry,
        firmware_provider=firmware_provider,
    )
    await rollout_coordinator.start()
    log.info("RolloutCoordinator started")
    return rollout_coordinator, firmware_event_log, rollout_history_ring
