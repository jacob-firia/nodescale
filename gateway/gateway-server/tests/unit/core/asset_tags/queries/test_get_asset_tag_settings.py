# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for get_asset_tag_settings_query."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from src.core.asset_tags.use_cases.queries.get_asset_tag_settings import (
    get_asset_tag_settings_query,
)
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import AssetTagSettingsResponse

pytestmark = pytest.mark.unit


def test_returns_response_with_threshold_and_timestamp() -> None:
    repo = MagicMock()
    fake_row = MagicMock()
    fake_row.gw_rssi_threshold_dbm = -55.0
    fake_row.updated_at = datetime(2026, 4, 29, tzinfo=UTC)
    repo.get_or_create_default.return_value = fake_row

    response = get_asset_tag_settings_query(repo=repo)

    assert isinstance(response, AssetTagSettingsResponse)
    assert response.gw_rssi_threshold_dbm == -55.0
    assert response.updated_at == datetime(2026, 4, 29, tzinfo=UTC)
