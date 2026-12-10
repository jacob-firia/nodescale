# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""PUT /api/v1/asset-tags/settings command module."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import (
    AssetTagSettingsResponse,
    UpdateAssetTagSettingsRequest,
)

if TYPE_CHECKING:
    from src.core.asset_tags.ports import AssetTagSettingsRepoPort


def update_asset_tag_settings_command(
    *,
    request_body: UpdateAssetTagSettingsRequest,
    repo: AssetTagSettingsRepoPort,
) -> AssetTagSettingsResponse:
    """Sparse-update the singleton settings row and return the new state."""
    settings = repo.update(
        gw_rssi_threshold_dbm=request_body.gw_rssi_threshold_dbm,
        tag_control_enabled=request_body.tag_control_enabled,
        activation_dwell_sec=request_body.activation_dwell_sec,
        clearout_grace_sec=request_body.clearout_grace_sec,
        identify_lamp_enabled=request_body.identify_lamp_enabled,
    )
    return AssetTagSettingsResponse(
        gw_rssi_threshold_dbm=settings.gw_rssi_threshold_dbm,
        tag_control_enabled=settings.tag_control_enabled,
        activation_dwell_sec=settings.activation_dwell_sec,
        clearout_grace_sec=settings.clearout_grace_sec,
        identify_lamp_enabled=settings.identify_lamp_enabled,
        updated_at=settings.updated_at,
    )
