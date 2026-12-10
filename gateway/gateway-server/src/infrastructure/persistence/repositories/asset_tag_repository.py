# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Repository for commissioned asset-tag persistence.

Satisfies AssetTagRepoPort structurally (no inheritance required).
All SQLAlchemy operations on the asset_tags table are owned here.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.infrastructure.persistence.models.asset_tag_model import AssetTagModel

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

log = logging.getLogger(__name__)


class AssetTagRepository:
    """SQLAlchemy-backed adapter for commissioned asset-tag persistence."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get(self, mac: str) -> AssetTagModel | None:
        """Return the commissioning row for *mac*, or None."""
        return self._db.query(AssetTagModel).filter_by(mac=mac).first()

    def list_all(self) -> list[AssetTagModel]:
        """Return every commissioned tag row."""
        return self._db.query(AssetTagModel).all()

    def upsert(self, mac: str, *, type: str, label: str | None) -> AssetTagModel:
        """Insert or update the commissioning row for *mac*.

        On insert: ``created_at`` and ``updated_at`` are set to now.
        On update: ``type``, ``label``, and ``updated_at`` are set.

        Args:
            mac: Asset-tag MAC in the same colon-separated lowercase-hex
                 form used by the tag-list endpoint.
            type: ``AssetTagType`` value string.
            label: Optional human-readable label; None clears the column.

        Returns:
            The persisted/updated ``AssetTagModel`` row.
        """
        now = datetime.now(UTC)
        row = self._db.query(AssetTagModel).filter_by(mac=mac).first()
        if row is None:
            row = AssetTagModel(
                mac=mac,
                type=type,
                label=label,
                created_at=now,
                updated_at=now,
            )
            self._db.add(row)
            log.info("Commissioned asset tag %s as %s", mac, type)
        else:
            row.type = type
            row.label = label
            row.updated_at = now
            log.info("Re-typed asset tag %s to %s", mac, type)
        self._db.commit()
        self._db.refresh(row)
        return row

    def delete(self, mac: str) -> None:
        """Remove the commissioning row for *mac*.

        Raises:
            LookupError: If no commissioned row exists for *mac*.
        """
        row = self._db.query(AssetTagModel).filter_by(mac=mac).first()
        if row is None:
            raise LookupError(f"No commissioned asset tag found for MAC {mac!r}")
        self._db.delete(row)
        self._db.commit()
        log.info("Decommissioned asset tag %s", mac)
