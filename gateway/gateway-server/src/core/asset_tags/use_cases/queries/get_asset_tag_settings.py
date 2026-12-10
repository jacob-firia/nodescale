# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/asset-tags/settings query module."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import AssetTagSettingsResponse

if TYPE_CHECKING:
    from src.core.asset_tags.ports import AssetTagSettingsRepoPort


def get_asset_tag_settings_query(*, repo: AssetTagSettingsRepoPort) -> AssetTagSettingsResponse:
    """Read the singleton settings row and shape it as an API response."""
    settings = repo.get_or_create_default()
    return AssetTagSettingsResponse(
        gw_rssi_threshold_dbm=settings.gw_rssi_threshold_dbm,
        tag_control_enabled=settings.tag_control_enabled,
        activation_dwell_sec=settings.activation_dwell_sec,
        clearout_grace_sec=settings.clearout_grace_sec,
        identify_lamp_enabled=settings.identify_lamp_enabled,
        updated_at=settings.updated_at,
    )
