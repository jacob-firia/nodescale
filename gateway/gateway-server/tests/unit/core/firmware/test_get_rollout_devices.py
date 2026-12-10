# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""build_rollout_device_responses surfaces the new reboot/retry fields."""

from datetime import UTC, datetime

import pytest

from src.core.firmware.use_cases.queries.get_rollout_devices import (
    build_rollout_device_responses,
)


@pytest.mark.unit
def test_maps_reboot_and_retry_fields() -> None:
    ts = datetime(2026, 5, 22, 12, 0, 0, tzinfo=UTC)
    devices = [
        {
            "node_id": "wp1",
            "name": "wp1",
            "stage_number": 0,
            "overall_status": "in_progress",
            "overall_progress": 85.0,
            "processors": {
                "main": {
                    "status": "in_progress",
                    "target_version": "1.5",
                    "current_version": "1.0",
                    "from_version": "1.0",
                    "progress_percent": 85,
                    "error_code": None,
                    "error_message": None,
                    "is_rebooting": True,
                    "next_retry_at": ts,
                    "target_acked": True,
                    "retry_count": 2,
                }
            },
        }
    ]
    [resp] = build_rollout_device_responses(devices)
    proc = resp.processors[0]
    assert proc.is_rebooting is True
    assert proc.next_retry_at == ts
    assert proc.target_acked is True
    assert proc.retry_count == 2


@pytest.mark.unit
def test_defaults_when_keys_absent() -> None:
    devices = [
        {
            "node_id": "wp1",
            "name": "wp1",
            "stage_number": 0,
            "overall_status": "pending",
            "overall_progress": 0.0,
            "processors": {
                "main": {
                    "status": "pending",
                    "target_version": "1.5",
                    "current_version": None,
                    "from_version": None,
                    "progress_percent": 0,
                }
            },
        }
    ]
    [resp] = build_rollout_device_responses(devices)
    proc = resp.processors[0]
    assert proc.is_rebooting is False
    assert proc.next_retry_at is None
    assert proc.target_acked is False
    assert proc.retry_count == 0
