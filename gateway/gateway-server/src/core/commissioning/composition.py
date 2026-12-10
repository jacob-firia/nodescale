# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commissioning context composition — service construction wired at app startup.

Wires ``BulkCommissioningService``. Construction lives in core because the
service itself lives in core; the composition root in ``src/app.py`` calls
``build_bulk_commissioning_service`` after firmware is up, in the lifespan's
feature-services stage.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.commissioning.use_cases.services.bulk_commissioning_service import BulkCommissioningService

if TYPE_CHECKING:
    from collections.abc import Sequence

    from src.core.shared.ports import TaskSpawnerPort

log = logging.getLogger(__name__)


def build_bulk_commissioning_service(
    *,
    store: Any,
    mesh_service: Any,
    spawner: TaskSpawnerPort,
    audit_log_repo: Any = None,
    on_commissioned: Sequence[Any] = (),
    install_feature_set: str | None = None,
) -> BulkCommissioningService:
    """Construct and start ``BulkCommissioningService``.

    Returns the started service; the caller registers the stop callback in
    its service registry.

    ``audit_log_repo`` is what makes a bulk commissioning traceable — without
    it the job still commissions devices but names nobody. ``on_commissioned``
    is what the packs start when a device is commissioned, and
    ``install_feature_set`` the feature set an install job writes to.
    """
    bulk_commissioning_service = BulkCommissioningService(
        store=store,
        mesh_service=mesh_service,
        spawner=spawner,
        audit_log_repo=audit_log_repo,
        on_commissioned=on_commissioned,
        install_feature_set=install_feature_set,
    )
    bulk_commissioning_service.start()
    log.info("BulkCommissioningService started")
    return bulk_commissioning_service
