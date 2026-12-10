# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The environmental sensor's device view model.

Pure: reads the node's ``envsns`` twin (the demo temp/humidity board) and, for a
Thread node, its ``thrdnet`` report, and returns what the sensor screen shows.
Readings the node has not produced (the data model's NaN init) and the
``thrdnet`` sentinels become ``None``, so the screen never renders a sentinel
as a value.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, get_args

from src.mesh.features_desc import ENVSNS_ALARM_ENUM
from src.packs.demo.view_model_types import (
    EnvSensorCondition,
    EnvSensorNodeViewModel,
    EnvSensorViewModel,
    ThreadUplinkViewModel,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.devices.rules.pack_view_builders import PackViewInputs

#: envsns alarm bit -> the condition id the screen keys by (ENVSNS_ALARM_ENUM order).
_CONDITION_IDS = get_args(EnvSensorCondition.model_fields["id"].annotation)
_CONDITION_BY_BIT: dict[int, str] = {
    ev.value: _CONDITION_IDS[i] for i, ev in enumerate(sorted(ENVSNS_ALARM_ENUM.values, key=lambda v: v.value))
}

#: thrdnet.role values (otDeviceRole).
_THREAD_ROLES = ("disabled", "detached", "child", "router", "leader")
# The node's sentinels for readings it does not have (features_core.THRDNET_*).
_RLOC16_NONE = 0xFFFE
_UNKNOWN = 255
_RSSI_NONE = -255


def _reading(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or math.isnan(value):
        return None
    return float(value)


def _short(value: Any) -> str | None:
    return f"0x{value:04x}" if isinstance(value, int) and 0 <= value < _RLOC16_NONE else None


def _ext(value: Any) -> str | None:
    return f"{value:016x}" if isinstance(value, int) and 0 < value < 1 << 64 else None


def _byte(value: Any) -> int | None:
    return value if isinstance(value, int) and 0 <= value < _UNKNOWN else None


def build_thread_uplink(thrdnet: Mapping[str, Any]) -> ThreadUplinkViewModel:
    """The node's own report of its place in the Thread mesh."""
    role = thrdnet.get("role")
    rssi = thrdnet.get("upRssi")
    return ThreadUplinkViewModel(
        role=_THREAD_ROLES[role] if isinstance(role, int) and 0 <= role < len(_THREAD_ROLES) else None,
        rloc16=_short(thrdnet.get("rloc16")),
        ext_addr=_ext(thrdnet.get("extAddr")),
        parent_rloc16=_short(thrdnet.get("upRloc16")),
        parent_ext_addr=_ext(thrdnet.get("upExtAddr")),
        border_router_rloc16=_short(thrdnet.get("brRloc16")),
        path_cost=_byte(thrdnet.get("pathCost")),
        rssi_dbm=rssi if isinstance(rssi, int) and _RSSI_NONE < rssi <= 0 else None,
        link_margin_db=_byte(thrdnet.get("upMargin")),
    )


def build_env_sensor_view_model(
    envsns: Mapping[str, Any],
    thrdnet: Mapping[str, Any] | None,
) -> EnvSensorViewModel:
    """The sensor screen's state, from the node's envsns twin and thrdnet report."""
    active = envsns.get("alarms_active") or 0
    rtn = envsns.get("alarms_rtn") or 0
    conditions = [
        EnvSensorCondition(
            id=_CONDITION_BY_BIT[ev.value],
            label=ev.description,
            active=bool(active >> ev.value & 1),
            returned_to_normal=bool(rtn >> ev.value & 1),
        )
        for ev in sorted(ENVSNS_ALARM_ENUM.values, key=lambda v: v.value)
    ]
    sensor_ok = envsns.get("sensor_ok")
    return EnvSensorViewModel(
        air_temp=_reading(envsns.get("air_temp")),
        humidity=_reading(envsns.get("humidity")),
        sensor_ok=sensor_ok if isinstance(sensor_ok, bool) else None,
        temp_high=_reading(envsns.get("temp_high")),
        temp_low=_reading(envsns.get("temp_low")),
        hum_high=_reading(envsns.get("hum_high")),
        hum_low=_reading(envsns.get("hum_low")),
        alarm_hyst=_reading(envsns.get("alarm_hyst")),
        conditions=conditions,
        uplink=build_thread_uplink(thrdnet) if thrdnet else None,
    )


def build_env_sensor_variant(node: Any, base: dict[str, Any], _inputs: PackViewInputs) -> EnvSensorNodeViewModel:
    """The ``env_sensor`` variant (``PackRegistration.view_model_builders``): the shared fields and the sensor block."""
    return EnvSensorNodeViewModel(
        **base,
        env_sensor=build_env_sensor_view_model(node.get_feature_data("envsns") or {}, node.get_feature_data("thrdnet")),
    )
