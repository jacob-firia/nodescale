# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for update_asset_tag_settings_command."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from src.core.asset_tags.use_cases.commands.update_asset_tag_settings import (
    update_asset_tag_settings_command,
)
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import (
    AssetTagSettingsResponse,
    UpdateAssetTagSettingsRequest,
)

pytestmark = pytest.mark.unit


def _fake_row(
    threshold: float = -60.0,
    tag_control_enabled: bool = True,
    activation_dwell_sec: int = 45,
    clearout_grace_sec: int = 90,
    identify_lamp_enabled: bool = True,
) -> MagicMock:
    row = MagicMock()
    row.gw_rssi_threshold_dbm = threshold
    row.tag_control_enabled = tag_control_enabled
    row.activation_dwell_sec = activation_dwell_sec
    row.clearout_grace_sec = clearout_grace_sec
    row.identify_lamp_enabled = identify_lamp_enabled
    row.updated_at = datetime(2026, 4, 29, tzinfo=UTC)
    return row


def test_writes_threshold_when_present() -> None:
    repo = MagicMock()
    repo.update.return_value = _fake_row(threshold=-55.0)
    body = UpdateAssetTagSettingsRequest(gw_rssi_threshold_dbm=-55.0)

    response = update_asset_tag_settings_command(request_body=body, repo=repo)

    repo.update.assert_called_once_with(
        gw_rssi_threshold_dbm=-55.0,
        tag_control_enabled=None,
        activation_dwell_sec=None,
        clearout_grace_sec=None,
        identify_lamp_enabled=None,
    )
    assert isinstance(response, AssetTagSettingsResponse)
    assert response.gw_rssi_threshold_dbm == -55.0


def test_passes_none_when_field_absent() -> None:
    repo = MagicMock()
    repo.update.return_value = _fake_row()
    body = UpdateAssetTagSettingsRequest()

    update_asset_tag_settings_command(request_body=body, repo=repo)

    repo.update.assert_called_once_with(
        gw_rssi_threshold_dbm=None,
        tag_control_enabled=None,
        activation_dwell_sec=None,
        clearout_grace_sec=None,
        identify_lamp_enabled=None,
    )


def test_returns_response_built_from_repo_row() -> None:
    repo = MagicMock()
    repo.update.return_value = _fake_row(threshold=-50.0)
    body = UpdateAssetTagSettingsRequest(gw_rssi_threshold_dbm=-50.0)

    response = update_asset_tag_settings_command(request_body=body, repo=repo)

    assert response.gw_rssi_threshold_dbm == -50.0
    assert response.updated_at == datetime(2026, 4, 29, tzinfo=UTC)


def test_writes_tag_control_enabled_when_present() -> None:
    repo = MagicMock()
    repo.update.return_value = _fake_row(tag_control_enabled=False)
    body = UpdateAssetTagSettingsRequest(tag_control_enabled=False)

    response = update_asset_tag_settings_command(request_body=body, repo=repo)

    repo.update.assert_called_once_with(
        gw_rssi_threshold_dbm=None,
        tag_control_enabled=False,
        activation_dwell_sec=None,
        clearout_grace_sec=None,
        identify_lamp_enabled=None,
    )
    assert response.tag_control_enabled is False


def test_writes_activation_dwell_sec_when_present() -> None:
    repo = MagicMock()
    repo.update.return_value = _fake_row(activation_dwell_sec=60)
    body = UpdateAssetTagSettingsRequest(activation_dwell_sec=60)

    response = update_asset_tag_settings_command(request_body=body, repo=repo)

    repo.update.assert_called_once_with(
        gw_rssi_threshold_dbm=None,
        tag_control_enabled=None,
        activation_dwell_sec=60,
        clearout_grace_sec=None,
        identify_lamp_enabled=None,
    )
    assert response.activation_dwell_sec == 60


def test_writes_clearout_grace_sec_when_present() -> None:
    repo = MagicMock()
    repo.update.return_value = _fake_row(clearout_grace_sec=120)
    body = UpdateAssetTagSettingsRequest(clearout_grace_sec=120)

    response = update_asset_tag_settings_command(request_body=body, repo=repo)

    repo.update.assert_called_once_with(
        gw_rssi_threshold_dbm=None,
        tag_control_enabled=None,
        activation_dwell_sec=None,
        clearout_grace_sec=120,
        identify_lamp_enabled=None,
    )
    assert response.clearout_grace_sec == 120


def test_writes_identify_lamp_enabled_when_present() -> None:
    repo = MagicMock()
    repo.update.return_value = _fake_row(identify_lamp_enabled=False)
    body = UpdateAssetTagSettingsRequest(identify_lamp_enabled=False)

    response = update_asset_tag_settings_command(request_body=body, repo=repo)

    repo.update.assert_called_once_with(
        gw_rssi_threshold_dbm=None,
        tag_control_enabled=None,
        activation_dwell_sec=None,
        clearout_grace_sec=None,
        identify_lamp_enabled=False,
    )
    assert response.identify_lamp_enabled is False


def test_writes_all_fields_when_all_present() -> None:
    repo = MagicMock()
    repo.update.return_value = _fake_row(
        threshold=-55.0,
        tag_control_enabled=False,
        activation_dwell_sec=30,
        clearout_grace_sec=180,
        identify_lamp_enabled=False,
    )
    body = UpdateAssetTagSettingsRequest(
        gw_rssi_threshold_dbm=-55.0,
        tag_control_enabled=False,
        activation_dwell_sec=30,
        clearout_grace_sec=180,
        identify_lamp_enabled=False,
    )

    response = update_asset_tag_settings_command(request_body=body, repo=repo)

    repo.update.assert_called_once_with(
        gw_rssi_threshold_dbm=-55.0,
        tag_control_enabled=False,
        activation_dwell_sec=30,
        clearout_grace_sec=180,
        identify_lamp_enabled=False,
    )
    assert response.gw_rssi_threshold_dbm == -55.0
    assert response.tag_control_enabled is False
    assert response.activation_dwell_sec == 30
    assert response.clearout_grace_sec == 180
    assert response.identify_lamp_enabled is False


def test_rejects_out_of_range_activation_dwell_sec() -> None:
    with pytest.raises(ValidationError, match="activation_dwell_sec"):
        UpdateAssetTagSettingsRequest(activation_dwell_sec=601)


def test_rejects_out_of_range_clearout_grace_sec() -> None:
    with pytest.raises(ValidationError, match="clearout_grace_sec"):
        UpdateAssetTagSettingsRequest(clearout_grace_sec=3601)
