# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Repository for firmware rollout persistence.

Extracts all SQLAlchemy operations on FirmwareRollout into a single
adapter class, satisfying FirmwareRolloutRepoPort structurally.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Optional

from src.core.firmware.firmware_state import OPEN_ROLLOUT_STATUSES
from src.infrastructure.persistence.models.firmware_models import FirmwareRollout

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.orm import Session

log = logging.getLogger(__name__)


class FirmwareRolloutRepository:
    """SQLAlchemy-backed adapter for firmware rollout persistence.

    Satisfies FirmwareRolloutRepoPort structurally (no inheritance required).
    All DB operations on FirmwareRollout are owned here; RolloutCoordinator
    and rollout_api_methods remain as orchestration-only callers.

    Returns are typed `Any` rather than `FirmwareRollout` so the port's
    `list[Any]` / `Optional[Any]` annotations are assignable. The ORM
    class lives in infrastructure (not reachable from core); a core-owned
    RolloutRecord domain type would let them tighten.
    """

    def __init__(self, db: Session) -> None:
        """Initialize repository with a SQLAlchemy session.

        Args:
            db: SQLAlchemy database session
        """
        self._db = db

    def get_active_rollouts(self) -> list[Any]:
        """Return all rollout records with status in pending/active/paused.

        Returns:
            List of FirmwareRollout ORM objects.
        """
        open_values = [status.value for status in OPEN_ROLLOUT_STATUSES]
        return self._db.query(FirmwareRollout).filter(FirmwareRollout.status.in_(open_values)).all()

    def get_by_id(self, rollout_id: str) -> Optional[Any]:
        """Return the rollout record for *rollout_id*, or None.

        Args:
            rollout_id: Rollout identifier string.

        Returns:
            FirmwareRollout ORM object or None.
        """
        return self._db.query(FirmwareRollout).filter_by(rollout_id=rollout_id).first()

    def create_rollout(self, rollout_id: str, **kwargs: Any) -> Any:
        """Persist a new rollout record and return it.

        Args:
            rollout_id: Unique rollout identifier.
            **kwargs: Column values forwarded to FirmwareRollout constructor.

        Returns:
            Persisted FirmwareRollout ORM object.

        Raises:
            Exception: If the DB commit fails; caller is responsible for rollback.
        """
        db_rollout = FirmwareRollout(rollout_id=rollout_id, **kwargs)
        self._db.add(db_rollout)
        self._db.commit()
        log.debug("Created rollout record %s", rollout_id)
        return db_rollout

    def remove_node_from_active_rollouts(self, node_id: str) -> None:
        """Scrub *node_id* from the ``node_ids`` JSON array of every
        active rollout (status in pending/active/paused).

        Terminal rollouts are left unchanged. Idempotent — no-op when the
        node is not a member of any active rollout.
        """
        active_rollouts = self.get_active_rollouts()
        changed = False
        for rollout in active_rollouts:
            if node_id in rollout.node_ids:
                # SQLAlchemy JSON columns require reassignment (not in-place mutation)
                # to mark the row dirty.
                rollout.node_ids = [wid for wid in rollout.node_ids if wid != node_id]
                changed = True
        if changed:
            self._db.commit()
            log.debug(
                "remove_node_from_active_rollouts: scrubbed %s from active rollouts",
                node_id,
            )

    def finalize_rollout(self, rollout_id: str, *, status: str, finalized_at: datetime) -> None:
        """Update *rollout_id* with terminal *status* and *finalized_at*.

        Args:
            rollout_id: Rollout identifier string.
            status: Terminal status string (completed/failed/cancelled).
            finalized_at: UTC datetime when the rollout was finalized.

        Raises:
            LookupError: If no rollout with *rollout_id* exists. Finalization
                is the rollout's terminal transition; a missing row indicates
                lost state and must surface as a fatal error rather than be
                silently swallowed.
            Exception: If the DB commit fails; caller is responsible for rollback.
        """
        db_rollout = self._db.query(FirmwareRollout).filter_by(rollout_id=rollout_id).first()
        if db_rollout is None:
            raise LookupError(f"Cannot finalize rollout {rollout_id!r}: not found in database")
        db_rollout.status = status
        db_rollout.finalized_at = finalized_at
        self._db.commit()
        log.debug("Finalized rollout %s with status %s", rollout_id, status)
