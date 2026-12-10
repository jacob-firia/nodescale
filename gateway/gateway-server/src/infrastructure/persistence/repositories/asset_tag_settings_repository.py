# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Repository for asset-tag settings persistence.

A singleton row with sparse updates, like the gateway's other settings
repositories.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Optional

from src.core.shared.clock import now
from src.infrastructure.persistence.models.asset_tag_settings_model import AssetTagSettingsModel

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

log = logging.getLogger(__name__)


class AssetTagSettingsRepository:
    """CRUD for the singleton ``asset_tag_settings`` row."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_or_create_default(self) -> AssetTagSettingsModel:
        settings = self._db.query(AssetTagSettingsModel).first()
        if settings is None:
            settings = AssetTagSettingsModel()
            self._db.add(settings)
            self._db.commit()
            self._db.refresh(settings)
            log.info("Created default asset-tag settings")
        return settings

    def get(self) -> Optional[AssetTagSettingsModel]:
        return self._db.query(AssetTagSettingsModel).first()

    def update(
        self,
        *,
        gw_rssi_threshold_dbm: Optional[float] = None,
        tag_control_enabled: Optional[bool] = None,
        activation_dwell_sec: Optional[int] = None,
        clearout_grace_sec: Optional[int] = None,
        identify_lamp_enabled: Optional[bool] = None,
    ) -> AssetTagSettingsModel:
        settings = self.get_or_create_default()
        if gw_rssi_threshold_dbm is not None:
            settings.gw_rssi_threshold_dbm = gw_rssi_threshold_dbm
        if tag_control_enabled is not None:
            settings.tag_control_enabled = tag_control_enabled
        if activation_dwell_sec is not None:
            settings.activation_dwell_sec = activation_dwell_sec
        if clearout_grace_sec is not None:
            settings.clearout_grace_sec = clearout_grace_sec
        if identify_lamp_enabled is not None:
            settings.identify_lamp_enabled = identify_lamp_enabled
        settings.updated_at = now()
        self._db.commit()
        self._db.refresh(settings)
        log.info(
            "Updated asset-tag settings: gw_rssi_threshold_dbm=%s "
            "tag_control_enabled=%s activation_dwell_sec=%s "
            "clearout_grace_sec=%s identify_lamp_enabled=%s",
            settings.gw_rssi_threshold_dbm,
            settings.tag_control_enabled,
            settings.activation_dwell_sec,
            settings.clearout_grace_sec,
            settings.identify_lamp_enabled,
        )
        return settings
