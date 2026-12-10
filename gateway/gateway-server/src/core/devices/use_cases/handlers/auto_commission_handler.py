# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Handler: auto-commission unknown devices on first poll."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.commissioning.use_cases.commands.auto_commission import auto_commission_node
from src.core.devices.node_queries import get_config_by_device_id
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.orm import Session

    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import MeshServicePort, StorePort


def make_auto_commission_handler(
    db: Session,
    alarm_registry: AlarmRegistry,
    mesh_service: MeshServicePort | None = None,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that auto-commissions unknown devices.

    Args:
        db: SQLAlchemy database session.
        alarm_registry: AlarmRegistry for creating per-node AlarmManagers.
        mesh_service: Mesh write port, used to send the newly allocated
            position to the device. Omitted in tests that only assert the
            record was created; the position is then stored but not pushed.

    Returns:
        A handler callable with signature ``(store, result) -> None``.
    """

    def handler(store: StorePort, result: PollResult) -> None:
        config = get_config_by_device_id(store, result.device_id)
        if config is not None:
            return  # Already commissioned

        if not (result.success and result.is_full):
            return  # commit only from a confirmed full read

        auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=result.device_id,
            mesh_service=mesh_service,
            position_source=(SourceKind.SYNC, SourceSubsystem.NV_AUTO_CAPTURE),
        )

    return handler
