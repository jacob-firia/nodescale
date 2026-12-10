# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Assembles a NodeViewModel for a Node.

Dispatches on Node.device_type to produce the correct discriminated-union
variant: the core builds the generic ``unknown`` itself, and asks the composed
packs' builders (``pack_view_builders``) for every other kind.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from src.core.devices.constants.commissioned_property import COMMISSIONED_PROPERTY
from src.core.devices.entities.node_entity import (
    compute_signal_strength,
    normalize_rssi,
    rssi_to_percent,
)
from src.core.devices.entities.power_entity import reported_bat_soc
from src.core.devices.enums import NodeStatusEnum
from src.core.devices.rules.node_view_model_base import (
    DriftAlarmEntry,
    ExpectedDownChipData,
    FirmwareStatus,
    NodeViewModelBase,
)
from src.core.devices.rules.node_view_model_types import GenericNodeViewModel
from src.core.devices.rules.operational_rules import (
    is_device_administratively_enabled,
    resolve_commissioned,
)
from src.core.devices.rules.pack_view_builders import PACK_VIEW_BUILDERS, PackViewInputs
from src.core.devices.use_cases.commands.commands_domain import (
    PropertySyncState,
    SyncStatus,
    reports_app_set,
)
from src.core.shared import read_path_meter
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from src.core.devices.node_domain import Node
    from src.core.devices.rules.extract_snapshot import GatewayContext


def _collect_drift_alarms(
    sync_states: dict[str, dict[str, PropertySyncState]] | None,
    node: Node | None = None,
) -> list[DriftAlarmEntry]:
    """Collect DriftAlarmEntry items for every unconfirmed property.

    A property qualifies when it is PENDING and has been since ``queued_at`` —
    that is the whole condition. There is no separate "unconfirmed for long
    enough" state to filter on, because the gateway does not distinguish one:
    a write is either echoed or it is not.

    How long is *too* long is deliberately not decided here. It depends on the
    poll interval and on whether the device is reachable at all, neither of which
    this pure function is given, so the judgement is made server-side where both
    are known and rendered from there.

    ``last_reported_value`` comes from the node's own accumulated feature data —
    the same join `get_property_sync_status` and `get_fleet_properties` already
    make. The reported value is not in the PSM, but it is in the Node this
    builder is handed, and "this property has not converged" without "and here
    is what it actually holds" leaves out the first thing anyone asks.
    """
    if not sync_states:
        return []

    alarms: list[DriftAlarmEntry] = []
    for feature_set, props in sync_states.items():
        reported = (node.get_feature_data(feature_set) or {}) if node is not None else {}
        for prop_name, sync_state in props.items():
            if sync_state.sync_status != SyncStatus.PENDING:
                continue
            if sync_state.queued_at is None:
                continue
            alarms.append(
                DriftAlarmEntry(
                    prop_key=f"{feature_set}.{prop_name}",
                    desired_value=sync_state.desired,
                    last_reported_value=reported.get(prop_name),
                    pending_since_iso=datetime.fromtimestamp(sync_state.queued_at, tz=UTC),
                )
            )
    return alarms


def _build_expected_down_chip(
    node: Node,
    now: datetime,
) -> ExpectedDownChipData | None:
    """Build the expected-down chip data for the view model, or None.

    Returns None when:
      - no expected-down state is set
      - the state's deadline has already elapsed (chip disappears on expiry)

    Edge case: if the deadline elapsed between is_expected_down() and
    expected_down_status() calls (clock race, <1ms window), elapsed_seconds
    may slightly exceed expected_total_seconds. The chip still renders
    cleanly; it will disappear on the next view-model build.
    """
    status = node.expected_down_status()
    if status is None:
        return None

    now_ts = now.timestamp()
    if status.is_expired(now_ts):
        return None

    label: Literal["Rebooting…", "Updating…"] = "Rebooting…" if status.cause == "operator_reboot" else "Updating…"
    elapsed = max(0, int(now_ts - status.set_at_epoch))
    total = max(1, int(status.deadline_epoch - status.set_at_epoch))  # prevent zero division
    deadline_iso = datetime.fromtimestamp(status.deadline_epoch, tz=UTC)

    return ExpectedDownChipData(
        label=label,
        cause=status.cause,
        deadline_iso=deadline_iso,
        elapsed_seconds=elapsed,
        expected_total_seconds=total,
    )


def build_node_view_model(
    *,
    node: Node,
    now: datetime,
    node_id: str | None = None,
    name: str | None = None,
    sync_states: dict[str, dict[str, PropertySyncState]] | None = None,
    active_alarm_count: int = 0,
    has_unacknowledged: bool = False,
    node_status: NodeStatusEnum | None = None,
    is_detached: bool = False,
    fleet_ctx: GatewayContext | None = None,
    served_kinds: frozenset[str] | None = None,
) -> NodeViewModelBase:
    """Build the appropriate NodeViewModel variant for the given Node.

    Args:
        node: The Node aggregate (connectivity + feature data).
        now: Current wall-clock time used for time-relative fields.
        node_id: Node identifier. Falls back to node.device_id.
        name: Human-readable name. Falls back to node.device_id.
        sync_states: Per-feature-set PSM states for drift alarm rendering.
            Passed through to _base_kwargs → driftAlarms field.
        fleet_ctx: The gateway context the caller passes for every device of
            the build. Handed to a pack's builder as ``PackViewInputs.context``.
        active_alarm_count / has_unacknowledged / node_status: Per-node alarm
            rollup the caller derives from the AlarmRegistry (the pure builder can't
            reach it). Defaults (0 / False / None) leave node_status as the
            online-only status — used by callers without alarm context (e.g. tests).
        is_detached: The operator's detached-config flag from the node's stored
            config, which the pure builder can't read; the caller supplies it.
        served_kinds: The device kinds whose variants the running product's API
            composes (``PackRegistration.view_model_variants``). A node of any
            other kind is served as the generic variant, so a product never emits
            a variant its response union cannot describe. ``None`` serves every
            kind (callers without a product, e.g. tests).

    Returns the variant a composed pack's builder returns for its kind, or
    GenericNodeViewModel.
    """
    # `Node.device_type` prefers the firmware's own declaration of its sets
    # (`node.featSets`) and
    # falls back to the accumulator. Deriving from the accumulator directly
    # would leave a window after every reboot where a device has polled
    # `node` — declaring its kind — but not yet the feature set that marks it,
    # so it would be emitted as `kind="unknown"` and the frontend's per-kind
    # selector would drop it: when many devices reboot at once, an empty device
    # list beside a healthy connection dot.
    read_path_meter.count(read_path_meter.VM_BUILD)
    kind = node.device_type
    if served_kinds is not None and kind not in served_kinds:
        kind = "unknown"
    wid = node_id or node.device_id
    display_name = name or node.device_id

    # The alarm rollup (count + unacked + alarm-aware status) is registry-derived and
    # the detached flag is stored config, so the caller supplies both (cache inputs /
    # query-path derive) and they thread down to _base_kwargs — the builder stays pure
    # and never reaches the AlarmRegistry or the store.
    alarm_kwargs: dict[str, Any] = {
        "active_alarm_count": active_alarm_count,
        "has_unacknowledged": has_unacknowledged,
        "node_status": node_status,
        "is_detached": is_detached,
    }
    pack_builder = PACK_VIEW_BUILDERS.get(kind) if kind is not None else None
    if pack_builder is not None:
        return pack_builder(
            node,
            _base_kwargs(node, wid, display_name, now=now, sync_states=sync_states, **alarm_kwargs),
            PackViewInputs(now=now, sync_states=sync_states, context=fleet_ctx),
        )
    return _build_generic_variant(node, now, wid, display_name, sync_states=sync_states, **alarm_kwargs)


def _firmware_status(node: Node) -> FirmwareStatus:
    fw: dict[str, Any] = node.get_feature_data(NODE_SET) or {}
    return FirmwareStatus(
        main_cur=fw.get("fwMainCur"),
        main_set=fw.get("fwMainSet"),
        main_pct=fw.get("fwMainPct"),
        coproc_cur=fw.get("fwCoprocCur"),
        coproc_set=fw.get("fwCoprocSet"),
        coproc_pct=fw.get("fwCoprocPct"),
    )


def _epoch_dt(ts: float | None) -> datetime | None:
    """Epoch seconds -> aware UTC datetime, passing None through."""
    return datetime.fromtimestamp(ts, tz=UTC) if ts else None


def _last_seen_dt(node: Node) -> datetime | None:
    ts = node.connectivity.last_seen
    return datetime.fromtimestamp(float(ts), tz=UTC) if ts is not None else None


def _node_status(node: Node) -> NodeStatusEnum:
    return NodeStatusEnum.NORMAL if node.is_online else NodeStatusEnum.OFFLINE


def _base_kwargs(
    node: Node,
    wid: str,
    display_name: str,
    *,
    now: datetime | None = None,
    primary_state_label: str | None = None,
    primary_state_tone: str | None = None,
    primary_state_reason: str | None = None,
    primary_state_reason_short: str | None = None,
    sync_states: dict[str, dict[str, PropertySyncState]] | None = None,
    active_alarm_count: int = 0,
    has_unacknowledged: bool = False,
    node_status: NodeStatusEnum | None = None,
    is_detached: bool = False,
) -> dict[str, Any]:
    """Shared base fields for all variant constructors.

    ``is_administratively_enabled`` is built for a device with no mode to be
    disabled in; a pack whose kind has one overrides it in its builder.
    """
    tone = primary_state_tone or ("success" if node.is_online else "error")
    label = primary_state_label or ("Online" if node.is_online else "Offline")
    pwr: dict[str, Any] = node.get_feature_data("pwr") or {}
    node_props: dict[str, Any] = node.get_feature_data(NODE_SET) or {}
    _now = now or datetime.now(tz=UTC)

    # Freshness tier from the SWAPPABLE clock (NOT _now / datetime.now) so the
    # periodic sweep's TestClock can age a silent device good->stale->bad.
    from src.core.devices.rules.freshness import node_quality

    _quality = node_quality(node)

    # Mesh/signal — derived exactly as the /nodes flat summary does
    # (compute_signal_strength + rssi_to_percent) so the VM and that endpoint
    # return identical values. node.meshRssi's -255 is the firmware "no reading"
    # sentinel → None (matches build_device_summary's has_node_set gate).
    has_node_set = NODE_SET in node.feature_set_names
    _mesh_rssi = normalize_rssi(node_props.get("meshRssi")) if has_node_set else None

    # The device's own flag, not the gateway record -- the same source the state
    # chain reads. The resolver keeps both absences None: firmware that predates
    # the flag, and device kinds the flag does not apply to (one that never
    # commissions reports it false forever). Collapsing either to False would misreport
    # the device as uncommissioned on every surface that displays the flag.
    _commissioned = resolve_commissioned(node_props.get(COMMISSIONED_PROPERTY), device_type=node.device_type)
    return {
        "id": wid,
        "name": display_name,
        "mac_address": node.device_id,
        "is_online": node.is_online,
        "last_seen": _last_seen_dt(node),
        "quality": _quality,
        "failed_polls": node.connectivity.failed_polls,
        "max_failed_polls": node.connectivity.max_failed_polls,
        "next_poll_at": _epoch_dt(node.connectivity.next_poll_at),
        "poll_interval_sec": node.connectivity.poll_interval_sec,
        "mesh": node.connectivity.mesh,
        "primary_state_label": label,
        "primary_state_tone": tone,
        "primary_state_reason": primary_state_reason,
        "primary_state_reason_short": primary_state_reason_short,
        "node_status": node_status if node_status is not None else _node_status(node),
        "signal_strength": compute_signal_strength(node.connectivity),
        "mesh_rssi": _mesh_rssi,
        "rssi_percent": rssi_to_percent(_mesh_rssi),
        "battery_soc": reported_bat_soc(pwr.get("batSoc")),
        "battery_level": pwr.get("vBat"),
        "charge_phase": None,
        "is_charging": None,
        "low_batt_lockout": None,
        "lat": None,
        "lng": None,
        "active_alarm_count": active_alarm_count,
        "has_unacknowledged": has_unacknowledged,
        "is_commissioned": _commissioned,
        "is_administratively_enabled": is_device_administratively_enabled(admin_disabled=False),
        "is_identifying": bool(node_props.get("do_id", False)),
        "is_detached": is_detached,
        "has_app_set": reports_app_set((node.get_feature_data("app") or {}).get("cur")),
        "expected_down_state": _build_expected_down_chip(node, _now),
        "firmware": _firmware_status(node),
        "drift_alarms": _collect_drift_alarms(sync_states, node),
    }


# Public alias: the fields every variant shares, for a caller that builds a
# variant's base itself rather than through build_node_view_model.
base_kwargs = _base_kwargs


def _build_generic_variant(
    node: Node,
    now: datetime,
    wid: str,
    display_name: str,
    *,
    sync_states: dict[str, dict[str, PropertySyncState]] | None = None,
    active_alarm_count: int = 0,
    has_unacknowledged: bool = False,
    node_status: NodeStatusEnum | None = None,
    is_detached: bool = False,
) -> GenericNodeViewModel:
    return GenericNodeViewModel(
        **_base_kwargs(
            node,
            wid,
            display_name,
            now=now,
            sync_states=sync_states,
            active_alarm_count=active_alarm_count,
            has_unacknowledged=has_unacknowledged,
            node_status=node_status,
            is_detached=is_detached,
        ),
        kind="unknown",
    )
