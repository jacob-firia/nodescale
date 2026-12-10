# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build AlarmDetail DTO from primitives and alarm dictionary.

The core fills the fields it owns from the alarm's record. A field the
pack's threshold source recorded on the alarm (``AlarmState.detail``) and
the product's alarm detail model declares (the ``alarm_detail`` response
model slot) is carried over as recorded, and the source adds the fields it
computes when the detail is built (``AlarmThresholdRules.alarm_detail``).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from src.core.alarms.boards import uses_threshold_rules
from src.core.alarms.use_cases.alarm_domain import (
    calculate_duration_seconds,
    classify_alarm_severity_from_state,
)
from src.core.shared import read_path_meter

if TYPE_CHECKING:
    from src.core.alarms.use_cases.schemas.alarm_responses import AlarmDetail

log = logging.getLogger(__name__)


def build_alarm_detail(
    node_id: str,
    # Optional: an uncommissioned device has no name, and the body falls back to
    # the node_id for exactly that case. The annotation said `str` while a
    # caller and a test both passed None.
    node_name: str | None,
    alarm_dict: dict[str, Any],
    temperatures: list[float] | None = None,
    threshold_cache: Any = None,
    mac_address: str = "",
    device_type: str | None = None,
) -> AlarmDetail:
    """Build AlarmDetail DTO from primitives and alarm dictionary.

    The core fills the fields it owns from the alarm's record. A field the
    pack's threshold source recorded on the alarm (``AlarmState.detail``) and
    the alarm detail model declares is carried over as recorded, and the source
    adds the fields it computes when the detail is built
    (``AlarmThresholdRules.alarm_detail``).
    """
    read_path_meter.count(read_path_meter.ALARM_DETAIL_BUILD)
    from src.core.alarms.use_cases.schemas.alarm_detail_model import alarm_detail_model
    from src.core.devices.enums import AlarmType
    from src.core.devices.schemas.base import NodeLocation

    alarm_id = alarm_dict.get("alarm_id", 0)
    is_rtn = alarm_dict.get("returned_to_normal", False)
    is_ack = alarm_dict.get("acknowledged", False)
    started_at = alarm_dict.get("started_at")

    if not started_at:
        log.warning(
            "Alarm missing started_at for node %s, alarm_id %s. Using current time as fallback.",
            node_id,
            alarm_id,
        )
        started_at = datetime.now(UTC)

    alarm_uuid = alarm_dict.get("id")
    if not alarm_uuid:
        timestamp_key = int(started_at.timestamp()) if started_at else 0
        alarm_uuid = f"{node_id}-{alarm_id}-{timestamp_key}"
        log.warning(
            "Alarm missing UUID for node %s, alarm_id %s. Generated fallback: %s",
            node_id,
            alarm_id,
            alarm_uuid,
        )

    # Same feature_set discrimination as alarm_manager.process_alarm_events:
    # only the profile's threshold board has threshold configs to consult. The
    # threshold cache is keyed by (node_id, alarm_id) without feature_set,
    # so without this guard every detail render would fabricate a description
    # and the source's threshold fields for another board's alarm whose id
    # collides with a threshold rule.
    threshold_config = None
    if threshold_cache and uses_threshold_rules(alarm_dict.get("feature_set")):
        threshold_config = threshold_cache.get_threshold(node_id, alarm_id)

    alarm_description = threshold_config.get("description") if threshold_config else None

    duration = calculate_duration_seconds(started_at, is_rtn=is_rtn)

    alarm_type = alarm_dict.get("alarm_type", "high_temperature")
    severity = classify_alarm_severity_from_state(
        alarm_type=alarm_type,
        threshold_trip=alarm_dict.get("threshold_trip"),
        current_value=alarm_dict.get("current_value"),
        # Callers pass the device id as mac_address; a learned bit's tier is keyed by it.
        alarm=SimpleNamespace(device_id=mac_address, feature_set=alarm_dict.get("feature_set"), alarm_id=alarm_id),
    )

    fields: dict[str, Any] = {
        "id": alarm_uuid,
        "alarm_id": alarm_id,
        "node_id": node_id,
        "node_name": node_name or node_id,
        "mac_address": mac_address,
        "type": AlarmType(alarm_type),
        "severity": severity,
        "message": alarm_dict.get("message", f"Alarm {alarm_id}"),
        "timestamp": started_at,
        "acknowledged": is_ack,
        "active": not is_rtn,
        "device_type": device_type,
        "sensor_id": alarm_dict.get("sensor_channel"),
        "sensor_value": alarm_dict.get("current_value"),
        "threshold": alarm_dict.get("threshold_trip"),
        "location": NodeLocation(),
        "duration": duration,
        "rtn_at": alarm_dict.get("rtn_at"),
        "acknowledged_at": alarm_dict.get("acknowledged_at"),
        "acknowledged_by": alarm_dict.get("acknowledged_by"),
        "sensor_name": alarm_dict.get("sensor_name"),
        "description": alarm_description,
        "threshold_rtn": alarm_dict.get("threshold_rtn"),
        "threshold_unit": alarm_dict.get("threshold_unit"),
        "causality": alarm_dict.get("causality", "unknown"),
        "has_sensor_error": alarm_dict.get("has_sensor_error", False),
        "sensor_errors": alarm_dict.get("sensor_errors", []),
        "trip_value": alarm_dict.get("trip_value"),
        "trip_at": alarm_dict.get("trip_at"),
        "occurrence_count": alarm_dict.get("occurrence_count", 1),
        "previous_rtn_at": alarm_dict.get("previous_rtn_at"),
    }

    # What the pack recorded on the alarm, then what its source computes now,
    # for the fields the product's model declares; neither replaces a core field.
    model = alarm_detail_model()
    pack = dict(alarm_dict)
    if threshold_cache:
        pack.update(threshold_cache.alarm_detail(threshold_config, alarm_dict, temperatures))
    declared = set(model.model_fields) - set(fields)
    fields.update((key, value) for key, value in pack.items() if key in declared)
    return model(**fields)
