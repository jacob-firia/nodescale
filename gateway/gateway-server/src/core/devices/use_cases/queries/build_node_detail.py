# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build node detail response for a single device.

Replaces the 165-line inline assembly in node_routes_list.py's
get_node_detail handler.  All inputs are domain objects or simple
values — no HTTP types, no framework objects, no DB access.

The fields a pack fills from its own feature sets (and its own tables) come
in as ``extra_fields``, which the caller gathers from
``FEATURE_SET_FIELDS.detail``, so the query owns the DB access and this module
stays pure.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Optional

from src.core.alarms.boards import sensors_all_offline, uses_threshold_rules
from src.core.alarms.use_cases.alarm_domain import (
    compute_alarm_status_from_dict as compute_alarm_status,
)
from src.core.alarms.use_cases.alarm_domain import (
    compute_node_status as compute_status_from_counts,
)
from src.core.alarms.use_cases.alarm_domain import (
    get_merged_alarm_history,
)
from src.core.devices.connectivity import DEFAULT_MAX_FAILED_POLLS
from src.core.devices.constants import DEFAULT_TEMP_THRESHOLD
from src.core.devices.entities.node_entity import normalize_rssi, rssi_to_percent
from src.core.devices.entities.power_entity import (
    PowerEntity,
    compute_effective_bat_soc,
    reported_battery_temp_c,
)
from src.core.devices.enums import AlarmType, NodeStatusEnum
from src.core.devices.rules.device_classification import kind_flags, roles_from_features
from src.core.devices.rules.device_type_helpers import derive_device_type
from src.core.devices.rules.feature_set_fields import FEATURE_SET_FIELDS
from src.core.devices.rules.geo import resolve_node_latlng
from src.core.devices.rules.power_status_fields import POWER_STATUS_FIELDS
from src.core.devices.schemas.base import (
    NodeAlarm,
    NodeLocation,
    PowerStatus,
    TemperatureSensor,
)
from src.core.devices.schemas.node import NodeDetail
from src.core.firmware.rules.image_targets import firmware_versions
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from src.core.alarms.use_cases.alarm_manager import AlarmManager
    from src.core.devices.schemas.device_note_schemas import DeviceNote


# ── public API ──────────────────────────────────────────────────────


def build_node_detail(
    *,
    config: Any,
    node: Any | None,
    alarm_manager: AlarmManager | None,
    alarm_counts_dict: dict[str, int],
    extra_fields: Mapping[str, Any] | None = None,
    position_nv: dict[str, dict[str, Any]] | None = None,
    notes: list[DeviceNote] | None = None,
    commissioned: bool | None = None,
    setup_incomplete: bool = False,
) -> NodeDetail:
    """Assemble a full NodeDetail response from domain objects.

    Parameters
    ----------
    config:
        NodeConfig from the StorePort.
    position_nv:
        Where the operator put this device, from
        ``node_queries.get_position_nv_view``. Carries only
        ``node.lat``/``lon``, resolved target-first -- a map marker is a
        placement someone made, not a measurement. Omitting it leaves the
        device unplaced.
    node:
        Node from NodeRegistry (connectivity + feature data), or None.
    alarm_manager:
        AlarmManager for this node, or None.
    alarm_counts_dict:
        Alarm counts dict from ``alarm_registry.get_alarm_counts()``.
    extra_fields:
        The fields the product's packs fill from their feature sets
        (``FEATURE_SET_FIELDS.detail``), laid over the ones built here. The
        response is the product's detail model, which declares them.
    notes:
        Operator notes from the DB, newest first (queried by the caller, so
        this module stays pure).
    setup_incomplete:
        The node's commissioning checklist is incomplete, for a product that
        turns on the setup status option; the status then reads ``pending``
        below every alarm rung.
    """
    node_id = config.node_id

    # Connectivity from node
    conn = node.connectivity if node else None
    online = conn.status == "online" if conn else False

    # Feature set dicts
    fs = node.get_all_feature_data() if node else {}
    node_fs = fs.get(NODE_SET, {})
    pwr = fs.get("pwr", {})

    # Device capabilities — the role map flows from a single in-memory derivation
    # so the detail endpoint and the list endpoint never disagree on what roles a
    # device has. ``roles_from_features`` reports every role the feature sets
    # support, including ones a single label cannot carry together.
    # ``is_tag_node`` remains its own positive-ID flag because asset-tag
    # scanning is an orthogonal capability that any device type may opt into.
    #
    # Each flagged kind's boolean (``kind_flags``) answers the other question —
    # which ONE kind this is — off the same single ``derive_device_type`` pick
    # the list endpoint uses, so detail and list agree field for field. For a
    # hybrid device the booleans and the role map deliberately differ; see the
    # schema's ``roles`` description. The booleans are fields of the product's
    # detail model, which its packs declare.
    roles = roles_from_features(fs.keys())
    kind = derive_device_type(fs.keys())
    is_tag_node = "tagctl" in fs

    # Last seen
    last_seen = datetime.fromtimestamp(conn.last_seen, tz=UTC) if conn and conn.last_seen else None

    # Poll / response counts
    poll_count = conn.poll_count if conn else 0
    response_count = conn.response_count if conn else 0

    # Registration time
    registration_time = datetime.fromtimestamp(conn.registered_at, tz=UTC) if conn and conn.registered_at else None
    last_registration_at = (
        datetime.fromtimestamp(conn.last_registration_at, tz=UTC) if conn and conn.last_registration_at else None
    )

    # IP address from CoAP URI
    ip_address = extract_ip_from_coap_uri(conn.uri if conn else None)

    # Battery (voltage-corrected SoC)
    bat_soc_raw = pwr.get("batSoc")
    bat_v_raw = pwr.get("vBat")
    raw_soc = int(bat_soc_raw) if bat_soc_raw is not None else None
    raw_voltage = float(bat_v_raw) if bat_v_raw is not None else None
    battery_soc = compute_effective_bat_soc(raw_soc, raw_voltage)
    battery_level = float(bat_v_raw) if bat_v_raw is not None else None

    # Extended power status
    power_status = build_power_status(pwr)

    # System telemetry
    pcb_temperature = node_fs.get("sysTmp")
    mesh_rssi = normalize_rssi(node_fs.get("meshRssi"))
    rssi_pct = rssi_to_percent(mesh_rssi)
    uptime = node_fs.get("uptime")

    # Alarm data. A device whose board reports every sensor it watches as
    # failed is demoted here even when its firmware raised no alarm bit: a
    # board's sensors can lose power without raising one.
    node_status_val = (
        compute_status_from_counts(
            alarm_counts_dict,
            sensors_all_offline=sensors_all_offline(fs.get),
            setup_incomplete=setup_incomplete,
        )
        if online
        else "offline"
    )
    # Feature properties (identify mode, firmware versions)
    props = extract_feature_properties(fs)

    # Position comes from the per-property sync table's node.lat/lon
    # (decimicrodegrees), resolved to decimal degrees. Target-first, unlike
    # every other property: the operator's placement outranks the device's own
    # GPS reading.
    lat, lng = resolve_node_latlng(position_nv)

    fields: dict[str, Any] = {
        "id": node_id,
        "name": config.name or node_id,
        "mac_address": config.device_id,
        "ip_address": ip_address,
        "poll_count": poll_count,
        "response_count": response_count,
        "registration_time": registration_time,
        "registrations_received": conn.registrations_received if conn else 0,
        "registrations_repeated": conn.registrations_repeated if conn else 0,
        "last_registration_at": last_registration_at,
        "location": NodeLocation(building=None, floor=None, room=None, zone=None),
        # A mapping, not a NodeStatusVariant: the product's detail model validates
        # it into the status model it declares, whose power status is the
        # product's (POWER_STATUS_FIELDS).
        "status": {
            "online": online,
            "last_seen": last_seen,
            "failed_polls": conn.failed_polls if conn else 0,
            "max_failed_polls": conn.max_failed_polls if conn else DEFAULT_MAX_FAILED_POLLS,
            "next_poll_at": (datetime.fromtimestamp(conn.next_poll_at, tz=UTC) if conn and conn.next_poll_at else None),
            "poll_interval_sec": conn.poll_interval_sec if conn else None,
            "signal_strength": (int(response_count / poll_count * 100) if poll_count and response_count else None),
            "mesh_rssi": mesh_rssi,
            "rssi_percent": rssi_pct,
            "battery_level": battery_level,
            "battery_soc": battery_soc,
            "uptime": uptime,
            "pcb_temperature": pcb_temperature,
            "power": power_status,
            "utc_sync": node_fs.get("utcSync"),
            "elevation": node_fs.get("elevation"),
        },
        "lat": lat,
        "lng": lng,
        "temperature_sensors": [],
        "alarms": build_active_alarms(node_id, alarm_manager),
        "alarm_history": build_alarm_history_for_detail(alarm_manager),
        "temperature_trends": None,
        "node_status": NodeStatusEnum(node_status_val),
        # The flag is the device's answer; the stamp and the actor are the
        # record's, and stay there — they are history, and only the
        # gateway knows who pressed the switch and when. The date is gated on
        # the device now saying yes, so a row taken out of service does not
        # keep advertising when it went in.
        "is_commissioned": commissioned,
        "commissioned_by": config.commissioned_by,
        "commissioning_date": (
            datetime.fromtimestamp(config.commissioned_at, tz=UTC) if commissioned and config.commissioned_at else None
        ),
        "door_status": None,
        "do_id": props["do_id"],
        **kind_flags(kind),
        "is_tag_node": is_tag_node,
        "roles": roles,
        "is_detached": config.is_detached,
        "fw_main_cur": props["fw_main_cur"],
        "fw_main_set": props["fw_main_set"],
        "fw_main_pct": props["fw_main_pct"],
        "fw_coproc_cur": props["fw_coproc_cur"],
        "fw_coproc_set": props["fw_coproc_set"],
        "fw_coproc_pct": props["fw_coproc_pct"],
        "firmware_versions": props["firmware_versions"],
        "fw_main_updated": None,
        "fw_coproc_updated": None,
        "notes": notes or [],
    }
    fields.update(extra_fields or {})
    # The product's detail model, which declares the fields its packs fill.
    model: type[NodeDetail] = FEATURE_SET_FIELDS.detail_model or NodeDetail
    return model(**fields)


# ── helpers (shared with sensors endpoint) ──────────────────────────


def extract_ip_from_coap_uri(uri: str | None) -> str | None:
    """Extract IPv6 address from a CoAP URI like ``coap://[::1]:5683``."""
    if not uri:
        return None
    if "coap://[" in uri and "]:" in uri:
        return uri[uri.index("[") + 1 : uri.index("]:")]
    return None


def build_power_status(pwr: dict[str, Any]) -> PowerStatus | None:
    """Build the product's power status from raw power feature data.

    The core fills the generic battery reading; the product's power status
    builder fills the rest of its power status model from the same readings,
    laid over the core's (``POWER_STATUS_FIELDS``). Without one, the core's
    model and fields are the answer.
    """
    if not pwr:
        return None
    pe = PowerEntity.from_feature_data(pwr)
    fields: dict[str, Any] = {
        "v_in": pe.v_in,
        "i_in": pe.i_in,
        "v_bat": pe.v_bat,
        "i_bat": pe.i_bat,
        # No reading when no sensor stands behind it (open, shorted or not yet read).
        "tmp_bat": reported_battery_temp_c(pwr.get("tmpBat")),
        "bat_soc": pe.bat_soc,
        "input_power_watts": round(pe.input_power_watts, 2),
        "battery_power_watts": round(pe.battery_power_watts, 2),
    }
    model = POWER_STATUS_FIELDS.model
    pack_fields = POWER_STATUS_FIELDS.fields(pwr)
    if unknown := sorted(set(pack_fields) - set(model.model_fields)):
        raise ValueError(f"the power status builder fills fields {model.__name__} does not declare: {unknown}")
    fields.update(pack_fields)
    result: PowerStatus = model(**fields)
    return result


def extract_feature_properties(raw_feature_sets: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Extract the core's feature properties from raw feature set dicts.

    Returns a dict of property values with ``None`` defaults for
    missing data: the identify mode, and the firmware versions for both
    the main SoC and the coprocessor.
    """
    result: dict[str, Any] = {
        "do_id": None,
        "fw_main_cur": None,
        "fw_main_set": None,
        "fw_main_pct": None,
        "fw_coproc_cur": None,
        "fw_coproc_set": None,
        "fw_coproc_pct": None,
        "firmware_versions": firmware_versions(None),
    }

    if not raw_feature_sets:
        return result

    node_data = raw_feature_sets.get(NODE_SET, {})
    if node_data:
        result["do_id"] = node_data.get("do_id", False)

        # The node set's own names for its two firmware words, read as the
        # data model has them; each image target's version is in
        # firmware_versions, by the product's table. Firmware version floats
        # are float32-canonicalized on decode by MeshCodec, so no
        # normalization is needed here.
        result["fw_main_cur"] = node_data.get("fwMainCur")
        result["fw_main_set"] = node_data.get("fwMainSet")
        result["fw_main_pct"] = node_data.get("fwMainPct")
        result["fw_coproc_cur"] = node_data.get("fwCoprocCur")
        result["fw_coproc_set"] = node_data.get("fwCoprocSet")
        result["fw_coproc_pct"] = node_data.get("fwCoprocPct")
    result["firmware_versions"] = firmware_versions(node_data)

    return result


def get_alarming_sensor_ids(
    temperatures: list[Optional[float]],
    threshold: float = DEFAULT_TEMP_THRESHOLD,
) -> list[int]:
    """Return sensor indices whose temperature exceeds *threshold*."""
    return [i for i, temp in enumerate(temperatures) if temp is not None and temp > threshold]


def get_alarm_counts(
    alarm_manager: AlarmManager | None,
    node_id: str,
) -> tuple[int, bool]:
    """Return ``(active_alarm_count, has_unacknowledged)`` for a node."""
    active_alarm_count = 0
    has_unacknowledged = False

    if alarm_manager:
        counts = alarm_manager.get_alarm_counts(node_id)
        # The annunciated count, not the registry size: recovered alarms stay
        # on record but must not paint the device page.
        active_alarm_count = counts.get("annunciated", 0)

        for alarm in alarm_manager.active_alarms.values():
            if not alarm.acknowledged and not alarm.returned_to_normal:
                has_unacknowledged = True
                break

    return active_alarm_count, has_unacknowledged


# ── sensor / alarm list builders ────────────────────────────────────


def _derive_alarm_state(alarm: Any) -> str:
    """Map alarm boolean flags to ``active`` / ``rtn`` / ``normal``."""
    if not alarm.returned_to_normal and not alarm.acknowledged:
        return "active"
    if alarm.returned_to_normal and not alarm.acknowledged:
        return "rtn"
    return "normal"


def _update_sensor_alarm_map(sensor_alarm_map: dict[int, str], channel: int, alarm_state: str) -> None:
    """Merge *alarm_state* into *sensor_alarm_map* at highest priority."""
    current = sensor_alarm_map.get(channel)
    if (
        current is None
        or (alarm_state == "active" and current != "active")
        or (alarm_state == "rtn" and current not in ["active", "rtn"])
    ):
        sensor_alarm_map[channel] = alarm_state


def _alarm_channel(alarm: Any) -> tuple[int, ...]:
    """The channel a generic threshold alarm is measured on, if it has one."""
    return () if alarm.sensor_channel is None else (alarm.sensor_channel,)


def build_sensor_list(
    node_id: str,
    temperatures: list[float | None] | None,
    alarm_manager: AlarmManager | None,
    alarm_channels: Callable[[Any], Iterable[int]] = _alarm_channel,
) -> list[TemperatureSensor]:
    """Build temperature sensor list with per-sensor alarm state.

    ``alarm_channels`` gives the channels an alarm watches, each of which
    shows the alarm; by default the one channel the alarm is measured on.
    """
    sensor_alarm_map: dict[int, str] = {}
    watched: list[tuple[Any, tuple[int, ...]]] = []
    if alarm_manager:
        for (wp_id, _feature_set, _alarm_id), alarm in alarm_manager.active_alarms.items():
            if wp_id != node_id:
                continue
            channels = tuple(alarm_channels(alarm))
            watched.append((alarm, channels))
            alarm_state = _derive_alarm_state(alarm)
            for channel in channels:
                _update_sensor_alarm_map(sensor_alarm_map, channel, alarm_state)

    temperature_sensors = []
    for i, temp in enumerate(temperatures or []):
        alarm_state = sensor_alarm_map.get(i, "normal")
        is_alarming = alarm_state in ["active", "rtn"]

        causality = next((alarm.causality for alarm, channels in watched if i in channels), None)

        temperature_sensors.append(
            TemperatureSensor(
                id=i,
                value=temp,
                unit="°C",
                name=f"Sensor {i + 1}",
                alarming=is_alarming,
                causality=causality,
                alarm_state=alarm_state if alarm_state != "normal" else None,
            )
        )

    return temperature_sensors


def build_alarm_history_for_detail(
    alarm_manager: AlarmManager | None,
) -> list[dict[str, Any]]:
    """Format merged alarm history for the node detail response."""
    if not alarm_manager:
        return []

    status_map = {"active": "ACTIVE", "rtn": "RTN", "acknowledged": "CLEARED"}

    merged = get_merged_alarm_history(alarm_manager)
    result = []
    for alarm in merged:
        raw_status = compute_alarm_status(alarm)
        status = status_map.get(raw_status, "ACTIVE")
        started_at = alarm.get("started_at")
        rtn_at = alarm.get("rtn_at")
        result.append(
            {
                "id": alarm.get("id"),
                "alarm_id": alarm.get("alarm_id"),
                "sensor_id": alarm.get("sensor_channel"),
                "status": status,
                "details": alarm.get("message"),
                "alarmOn": started_at.isoformat() if started_at else None,
                "normalAt": rtn_at.isoformat() if rtn_at else None,
                "causality": alarm.get("causality"),
                "has_sensor_error": alarm.get("has_sensor_error", False),
            }
        )
    return result


def build_active_alarms(
    node_id: str,
    alarm_manager: AlarmManager | None,
) -> list[NodeAlarm]:
    """Build list of current alarm states for the node detail response."""
    if not alarm_manager:
        return []
    alarms = []
    for (wp_id, _feature_set, _alarm_id), alarm_state in alarm_manager.active_alarms.items():
        if wp_id != node_id:
            continue
        # Only a board whose alarm ids are the rules of the node's alarm
        # thresholds (``AlarmBoard.threshold_rules``) names the rule an alarm
        # is for, and what set it off.
        is_rule = uses_threshold_rules(alarm_state.feature_set)
        try:
            alarm_type = AlarmType(alarm_state.alarm_type)
        except ValueError:
            continue
        alarms.append(
            NodeAlarm(
                id=alarm_state.id,
                type=alarm_type,
                message=alarm_state.message,
                timestamp=alarm_state.started_at,
                acknowledged=alarm_state.acknowledged,
                sensor_id=alarm_state.sensor_channel,
                value=alarm_state.current_value,
                active=not alarm_state.returned_to_normal,
                rule_id=alarm_state.alarm_id if is_rule else None,
                causality=alarm_state.causality if is_rule else None,
            )
        )
    return alarms
