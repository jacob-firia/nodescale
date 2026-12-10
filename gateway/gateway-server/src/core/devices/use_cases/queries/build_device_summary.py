# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build a NodeSummaryFlat from Node + feature data.

Pure function: takes NodeConfig + Node (connectivity/feature data),
returns a NodeSummaryFlat Pydantic schema ready for serialization.

Alarm counts are passed as parameters because AlarmRecord is not in the
StorePort. The breakdown matches the parameters needed by
compute_node_status().

Internally constructs frozen entity dataclasses (NodeEntity,
PowerEntity) for clean field access — the entities handle
camelCase-to-snake_case mapping and safe defaults.

A field read from a pack's own feature set comes from that pack
(``FEATURE_SET_FIELDS``, ``PackRegistration.feature_set_fields``), laid over
the fields built here.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.alarms.boards import sensors_all_offline
from src.core.devices import Online, status_label
from src.core.devices.entities import NodeEntity, PowerEntity
from src.core.devices.entities.node_entity import compute_signal_strength, rssi_to_percent
from src.core.devices.enums import NodeStatusEnum
from src.core.devices.rules.compute_node_status import compute_node_status
from src.core.devices.rules.device_classification import kind_flags, roles_from_features
from src.core.devices.rules.device_type_helpers import derive_device_type
from src.core.devices.rules.feature_set_fields import FEATURE_SET_FIELDS
from src.core.devices.rules.geo import resolve_node_latlng
from src.core.devices.rules.operational_rules import is_out_of_service
from src.core.devices.schemas.node import NodeSummaryFlat
from src.core.firmware.rules.image_targets import firmware_versions
from src.core.shared import read_path_meter
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from src.core.devices.node_domain import Node
    from src.core.devices.records import NodeConfig
    from src.core.devices.rules.summarize_sync import SyncSummary


def build_device_summary(
    config: NodeConfig,
    node: Node | None,
    feature_sets: dict[str, dict[str, Any]],
    *,
    active_unacknowledged: int = 0,
    active_acknowledged: int = 0,
    rtn_count: int = 0,
    annunciated: int = 0,
    position_nv: dict[str, dict[str, Any]] | None = None,
    sync_summary: SyncSummary | None = None,
    commissioned: bool | None = None,
    setup_incomplete: bool = False,
) -> NodeSummaryFlat:
    """Build a NodeSummaryFlat from Node + feature data.

    Args:
        config: Commissioned device identity from StorePort.
        node: Node from NodeRegistry (None if device never polled).
        feature_sets: Raw feature set dicts keyed by name.
        active_unacknowledged: Alarms active and not yet acknowledged.
        active_acknowledged: Alarms active but already acknowledged.
        rtn_count: Alarms returned to normal awaiting acknowledgment.
        annunciated: How many of this node's alarms are live, as the alarm
            domain's ``is_annunciated`` rule decides -- the registry's
            ``annunciated`` count. Reported as ``active_alarm_count``, so the
            list agrees with the device's own page. Never derive it from the
            buckets above: that second formula is how recovered alarms came
            to be counted here and nowhere else.
        setup_incomplete: The node's commissioning checklist is incomplete, for
            a product that turns on the setup status option; the caller asks
            the checklist (``setup_status.make_setup_incomplete_fn``). The row
            then reads ``pending`` below every alarm rung.
        position_nv: Where the operator put this device, from
            ``node_queries.get_position_nv_view``. Carries only
            ``node.lat``/``lon``, resolved target-first -- a map marker is a
            placement someone made, not a measurement. Omitting it leaves the
            device unplaced.
        sync_summary: The device's most salient unconverged property status
            and whether it persists, from
            ``rules.summarize_sync.summarize_sync_states``. None means nothing
            to report, which is also what a caller that does not track sync at
            all should pass.

    Returns:
        NodeSummaryFlat ready for API serialization.
    """
    read_path_meter.count(read_path_meter.SUMMARY_BUILD)
    conn = node.connectivity if node else None
    online = conn.status == "online" if conn else False

    # Feature set dicts (empty if no data yet)
    fs = feature_sets
    node_data = fs.get(NODE_SET, {})

    # Single in-memory source of truth: derive role from the feature-set names
    # the device has reported.  In production the caller passes
    # ``node.get_all_feature_data()``, so ``feature_sets.keys()`` and
    # ``node.feature_set_names`` are interchangeable.  Devices that have never
    # polled have ``fs == {}`` and resolve to ``None`` — they are intentionally
    # excluded from role-filtered surfaces: a device that has told the gateway
    # nothing about itself has no role to filter on, and a role guessed from a
    # stored value goes stale when the device changes role.
    role = derive_device_type(fs.keys())
    roles = roles_from_features(fs.keys())
    # Two different questions, two different answers, both on the wire.
    #
    # Each flagged kind's boolean (`kind_flags`) answers "which ONE kind is this
    # device?" — they come off the single `derive_device_type` pick, so at most
    # one is ever True. They are fields of the product's list-row model, which
    # its packs declare.
    #
    # `roles` answers "which capabilities does it carry?" — several can hold at
    # once (a device whose role extends a kind's carries both). Do NOT assume
    # the two agree for a hybrid device; that is the point of having both.
    # is_tag_node is an orthogonal capability — any role can opt into asset-tag
    # scanning by reporting the tagctl feature set.
    is_tag_node = "tagctl" in fs
    #
    # Reported fleet-config state for the Fleet Commands device-config card:
    # tagctl.scan_en for tag-capable devices, node.coprocAnt for any device that
    # has reported the antenna selection. None until the device reports.
    tagctl_data = fs.get("tagctl", {}) if is_tag_node else {}
    tag_scan_enabled = tagctl_data.get("scan_en")
    pwr_data = fs.get("pwr", {})

    # Build entities from feature set dicts — these handle camelCase key
    # lookup and provide safe defaults for missing keys.
    has_node_set = bool(node_data) or NODE_SET in fs
    node_entity = NodeEntity.from_feature_data(node_data)

    has_pwr = "pwr" in fs
    pwr = PowerEntity.from_feature_data(pwr_data) if has_pwr else None

    # Battery — preserve None when pwr feature set is absent (voltage-corrected SoC)
    battery_soc = pwr.effective_bat_soc if pwr is not None else None
    battery_level = pwr.v_bat if pwr is not None else None

    # Signal strength (poll success rate %)
    signal_strength = compute_signal_strength(conn)

    # Firmware — from NodeEntity (values float32-canonicalized on decode)
    fw_main_cur = node_entity.fw_main_cur
    fw_coproc_cur = node_entity.fw_coproc_cur

    # Node status — compute_node_status returns a NodeStatusVariant
    # union type. Map to the lowercase string expected by NodeStatusEnum:
    # Online() → "normal",
    # all other variants → status_label().lower().
    wp_status = compute_node_status(
        is_online=online,
        active_unacknowledged=active_unacknowledged,
        active_acknowledged=active_acknowledged,
        rtn=rtn_count,
        # This is the device list. A device reading Normal here beside a
        # detail page reading Alarm, for a board whose every sensor has failed,
        # would be the same fault told two ways; both read the board's rule.
        sensors_all_offline=sensors_all_offline(fs.get),
        setup_incomplete=setup_incomplete,
    )
    node_status = NodeStatusEnum("normal" if isinstance(wp_status, Online) else status_label(wp_status).lower())

    has_unacknowledged = active_unacknowledged > 0

    # IPv6 address — parsed from CoAP URI
    ip_address = None
    if conn and conn.uri:
        uri = conn.uri
        if "coap://[" in uri and "]:" in uri:
            ip_address = uri[uri.index("[") + 1 : uri.index("]:")]

    # Registration time — first mesh discovery timestamp
    registration_time = None
    if conn and conn.registered_at:
        registration_time = datetime.fromtimestamp(conn.registered_at, tz=UTC)

    # Last seen as datetime
    last_seen = None
    if conn and conn.last_seen:
        last_seen = datetime.fromtimestamp(conn.last_seen, tz=UTC)

    # Uptime — entity defaults to 0 for missing data, but the schema
    # expects None when node feature set is absent.
    uptime = node_entity.uptime if has_node_set else None

    # RSSI percent — only meaningful when node feature set is present
    # (default of -255 is sentinel for "no data").
    rssi_pct = rssi_to_percent(node_entity.mesh_rssi) if has_node_set else None

    # Commissioned metadata
    commissioned_at = datetime.fromtimestamp(config.commissioned_at, tz=UTC) if config.commissioned_at else None

    # Position comes from the per-property sync table's node.lat/lon
    # (decimicrodegrees), resolved to decimal degrees. Target-first, unlike
    # every other property: the operator's placement outranks the device's own
    # GPS reading.
    lat, lng = resolve_node_latlng(position_nv)

    fields: dict[str, Any] = {
        "id": config.node_id,
        "name": config.name or config.node_id,
        "mac_address": config.device_id,
        "ip_address": ip_address,
        "poll_count": conn.poll_count if conn else None,
        "response_count": conn.response_count if conn else None,
        "registration_time": registration_time,
        "online": online,
        "last_seen": last_seen,
        "signal_strength": signal_strength,
        "rssi_percent": rssi_pct,
        "battery_level": battery_level,
        "battery_soc": battery_soc,
        "uptime": uptime,
        "lat": lat,
        "lng": lng,
        "do_id": node_entity.do_id,
        **kind_flags(role),
        "is_tag_node": is_tag_node,
        "roles": roles,
        "tag_scan_enabled": tag_scan_enabled,
        "coproc_ant": node_data.get("coprocAnt"),
        "sync_summary": sync_summary.status if sync_summary else None,
        "sync_summary_is_persistent": (sync_summary.is_persistent if sync_summary else None),
        "active_alarm_count": annunciated,
        "has_unacknowledged": has_unacknowledged,
        "node_status": node_status,
        "fw_main_cur": fw_main_cur,
        "fw_coproc_cur": fw_coproc_cur,
        "firmware_versions": firmware_versions(node_data),
        "app_cur": fs["app"].get("cur", "") if "app" in fs else None,
        "feature_sets": sorted(fs.keys()),
        "mesh": conn.mesh if conn else None,
        "is_commissioned": commissioned,
        "is_detached": config.is_detached,
        # The fact the fleet counts and the alarm scope read: only the
        # operator's out-of-service act, as the device's kind defines it, takes
        # a device out of service (operational_rules). The map draws such a row
        # as out of service.
        "in_service": not is_out_of_service(fs.get),
        "commissioned_at": commissioned_at,
        "commissioned_by": None,
    }
    fields.update(FEATURE_SET_FIELDS.summary(node, fs))
    # The product's list-row model, which declares the fields its packs fill.
    model: type[NodeSummaryFlat] = FEATURE_SET_FIELDS.summary_model or NodeSummaryFlat
    return model(**fields)
