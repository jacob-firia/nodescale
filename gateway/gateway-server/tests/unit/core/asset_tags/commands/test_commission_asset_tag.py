# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for commission_asset_tag."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from src.core.asset_tags.constants import AssetTagType
from src.core.asset_tags.use_cases.commands.commission_asset_tag import commission_asset_tag
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import (
    AssetTagCommissioningRecord,
    CommissionAssetTagRequest,
)

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("declared_tag_types")]

MAC = "00:11:22:33:44:55"
NOW = datetime(2026, 5, 16, tzinfo=UTC)


def _fake_row(mac: str, type_: str, label: str | None) -> MagicMock:
    row = MagicMock()
    row.mac = mac
    row.type = type_
    row.label = label
    row.created_at = NOW
    row.updated_at = NOW
    return row


def test_commission_new_tag() -> None:
    repo = MagicMock()
    repo.upsert.return_value = _fake_row(MAC, "survey", None)
    body = CommissionAssetTagRequest(type=AssetTagType("survey"))

    result = commission_asset_tag(mac=MAC, request=body, repo=repo)

    repo.upsert.assert_called_once_with(MAC, type="survey", label=None)
    assert isinstance(result, AssetTagCommissioningRecord)
    assert result.mac == MAC
    assert result.type == "survey"
    assert result.label is None


def test_commission_with_label() -> None:
    repo = MagicMock()
    repo.upsert.return_value = _fake_row(MAC, "locate", "Crew A")
    body = CommissionAssetTagRequest(type=AssetTagType("locate"), label="Crew A")

    result = commission_asset_tag(mac=MAC, request=body, repo=repo)

    repo.upsert.assert_called_once_with(MAC, type="locate", label="Crew A")
    assert result.label == "Crew A"


def test_empty_string_label_normalised_to_none() -> None:
    repo = MagicMock()
    repo.upsert.return_value = _fake_row(MAC, "survey", None)
    body = CommissionAssetTagRequest(type=AssetTagType("survey"), label="")

    commission_asset_tag(mac=MAC, request=body, repo=repo)

    repo.upsert.assert_called_once_with(MAC, type="survey", label=None)


def test_retype_existing_tag() -> None:
    """Commissioning an already-commissioned tag is the same call — idempotent upsert."""
    repo = MagicMock()
    repo.upsert.return_value = _fake_row(MAC, "locate", None)
    body = CommissionAssetTagRequest(type=AssetTagType("locate"))

    result = commission_asset_tag(mac=MAC, request=body, repo=repo)

    assert result.type == "locate"
