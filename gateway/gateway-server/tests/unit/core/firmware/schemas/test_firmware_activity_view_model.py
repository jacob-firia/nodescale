# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the external firmware-activity view-model schemas."""

from datetime import UTC, datetime

import pytest


@pytest.mark.unit
def test_firmware_activity_item_serializes_camel_case() -> None:
    from src.core.firmware.use_cases.schemas.firmware_activity_view_model import (
        FirmwareActivityItem,
    )

    item = FirmwareActivityItem(
        node_id="wp1",
        device_name="Row 12",
        mac_address="AA:BB:CC:DD:EE:01",
        is_online=True,
        processor="main",
        current_version=1.4,
        target_version=1.5,
        progress_percent=42,
        activity_kind="in_progress",
    )
    dumped = item.model_dump(by_alias=True)
    assert dumped["nodeId"] == "wp1"
    assert dumped["deviceName"] == "Row 12"
    assert dumped["macAddress"] == "AA:BB:CC:DD:EE:01"
    assert dumped["isOnline"] is True
    assert dumped["progressPercent"] == 42
    assert dumped["activityKind"] == "in_progress"


@pytest.mark.unit
def test_external_activity_response_holds_items_and_total() -> None:
    from src.core.firmware.use_cases.schemas.firmware_activity_view_model import (
        ExternalFirmwareActivityResponse,
        FirmwareActivityItem,
    )

    item = FirmwareActivityItem(
        node_id="wp1",
        device_name="Row 12",
        mac_address="AA:BB:CC:DD:EE:01",
        is_online=False,
        processor="coproc",
        current_version=2.0,
        target_version=2.1,
        progress_percent=None,
        activity_kind="version_drift",
    )
    resp = ExternalFirmwareActivityResponse(
        items=[item],
        total=1,
        generated_at=datetime(2026, 5, 22, 12, 0, 0, tzinfo=UTC),
    )
    dumped = resp.model_dump(by_alias=True)
    assert dumped["total"] == 1
    assert len(dumped["items"]) == 1
    assert "generatedAt" in dumped
