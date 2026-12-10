# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build per-device rollout status response from raw rollout data."""

from __future__ import annotations

from typing import Any

from src.core.firmware.use_cases.schemas.firmware_responses import (
    DeviceRolloutResponse,
    ProcessorRolloutDetail,
)


def build_rollout_device_responses(devices: list[dict[str, Any]]) -> list[DeviceRolloutResponse]:
    """Transform raw rollout device dicts into DeviceRolloutResponse objects.

    Args:
        devices: List of raw device dicts from the rollout coordinator.

    Returns:
        List of DeviceRolloutResponse with per-processor detail.
    """
    result = []
    for device in devices:
        processors_list = [
            ProcessorRolloutDetail(
                processor=proc_name,
                status=proc_data["status"],
                target_version=proc_data["target_version"],
                current_version=proc_data.get("current_version"),
                from_version=proc_data.get("from_version"),
                progress_percent=proc_data["progress_percent"],
                error_code=proc_data.get("error_code"),
                error_message=proc_data.get("error_message"),
                is_rebooting=proc_data.get("is_rebooting", False),
                next_retry_at=proc_data.get("next_retry_at"),
                target_acked=proc_data.get("target_acked", False),
                retry_count=proc_data.get("retry_count", 0),
                main_phase=proc_data.get("main_phase"),
                commit_sent_at=proc_data.get("commit_sent_at"),
            )
            for proc_name, proc_data in device["processors"].items()
        ]
        result.append(
            DeviceRolloutResponse(
                node_id=device["node_id"],
                name=device.get("name", device["node_id"]),
                stage_number=device["stage_number"],
                overall_status=device["overall_status"],
                overall_progress=device["overall_progress"],
                current_processor=device.get("current_processor"),
                processors=processors_list,
            )
        )
    return result
