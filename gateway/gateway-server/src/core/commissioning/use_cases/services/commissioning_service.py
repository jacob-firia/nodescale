# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commissioning service - handles node commissioning database operations."""

import logging
from datetime import timedelta

from sqlalchemy.orm import Session

# ORM models imported directly from service/models/ to avoid circular deps
# (adding NodeModel to the nodes barrel triggers import chains)
from src.core.shared.clock import now
from src.infrastructure.persistence.models.node_models import NodeModel

log = logging.getLogger(__name__)


class CommissioningService:
    """Service for commissioning operations.

    Handles database checks and creation for node commissioning workflow.
    The in-memory registration is handled by NodeManager separately.
    """

    def __init__(self, db: Session):
        """Initialize service with database session.

        Args:
            db: SQLAlchemy database session
        """
        self._db = db

    def get_recently_commissioned(self, days: int = 7, limit: int = 10) -> list[NodeModel]:
        """Get recently commissioned nodes.

        Args:
            days: Number of days to look back
            limit: Maximum number of results

        Returns:
            List of recently commissioned nodes
        """
        # Filtered on the stamp alone. Whether a node is *still* in
        # service is the device's own ``node.commissioned``, which the SQL
        # layer cannot see; callers that need that gate apply
        # ``get_commissioned`` to the rows this returns.
        cutoff = now() - timedelta(days=days)
        return (
            self._db.query(NodeModel)
            .filter(NodeModel.commissioned_at >= cutoff)
            .order_by(NodeModel.commissioned_at.desc())
            .limit(limit)
            .all()
        )
