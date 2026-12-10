# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway status use case.

Assembles the gateway status from the gateway's system status, the CoAP context
every mesh shares, and one status per radio: each mesh graded by itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from errno import errorcode
from typing import Any, Optional, TypeVar

from src.core.gateway.rules.build_mesh_health import build_mesh_health
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    CoapContextStatus,
    CoreGatewayStatus,
    FgetPayloadMonitorStatus,
    FgetPayloadNodeEntry,
    MeshHealthSummary,
    MeshStatus,
    RcpHealthStatus,
    RcpLastFatalInfo,
    StuckNodeStatus,
)
from src.core.shared.clock import epoch
from src.core.shared.health import DOWN as HEALTH_DOWN
from src.mesh.transport_health import CoapTransportSnapshot

S = TypeVar("S", bound=CoreGatewayStatus)

# A mesh's poller is ``ok`` while one of its nodes answered within this long.
POLLER_RESPONSE_FRESH_SEC = 120


def _build_rcp_health_status(rcp_health_monitor: Any) -> Optional[RcpHealthStatus]:
    """Build the ``rcpHealth`` sub-block from a live ``RCPHealthMonitor``.

    Returns ``None`` when the monitor is not set (e.g. wsbrd not running).
    """
    if rcp_health_monitor is None:
        return None
    try:
        last_fatal_raw = rcp_health_monitor.last_fatal()
        last_fatal = (
            RcpLastFatalInfo(
                at_epoch=last_fatal_raw["at_epoch"],
                name=last_fatal_raw["name"],
            )
            if last_fatal_raw is not None
            else None
        )
        return RcpHealthStatus(
            fatal_count_24h=rcp_health_monitor.fatal_count_24h(),
            last_fatal=last_fatal,
        )
    except Exception:  # noqa: BLE001 -- a monitor fault degrades to "no data", never breaks status
        return None


def _build_fget_payload_monitor_status(fget_payload_monitor: Any) -> Optional[FgetPayloadMonitorStatus]:
    """Build the ``fgetPayloadMonitor`` sub-block from a live ``FgetPayloadMonitor``.

    Returns ``None`` when the monitor is not set.
    """
    if fget_payload_monitor is None:
        return None
    try:
        stats = fget_payload_monitor.stats()
        return FgetPayloadMonitorStatus(
            firmware_buffer_bytes=stats["firmware_buffer_bytes"],
            warn_threshold_bytes=stats["warn_threshold_bytes"],
            alert_threshold_bytes=stats["alert_threshold_bytes"],
            max_observed_payload_per_node=[
                FgetPayloadNodeEntry(
                    device_id=entry["device_id"],
                    bytes=entry["bytes"],
                    observed_at=entry["observed_at"],
                )
                for entry in stats.get("max_observed_payload_per_node", [])
            ],
        )
    except Exception:  # noqa: BLE001 -- a monitor fault degrades to "no data", never breaks status
        return None


def compute_coap_context_status(
    transport: Optional[CoapTransportSnapshot],
    fget_payload_monitor: Optional[Any] = None,
) -> Optional[CoapContextStatus]:
    """Build the ``coapContext`` block: the socket every mesh shares.

    Returns ``None`` when no mesh gateway runs (e.g. the mesh service failed
    to start). The 24h count walks the transport's reset log, filtering for
    ``"completed"`` entries within the rolling window so the UI shows recent
    activity without a secondary query.

    Args:
        transport: The mesh's ``CoapTransportSnapshot``, or None.
        fget_payload_monitor: Optional ``FgetPayloadMonitor`` — populates
            the ``fget_payload_monitor`` sub-field when provided.
    """
    if transport is None:
        return None

    now = epoch()
    cutoff = now - 86400
    completed_24h = [
        entry for entry in transport.context_resets if entry.get("type") == "completed" and entry.get("ts", 0) >= cutoff
    ]
    reset_count_24h = len(completed_24h)
    # Measured, not modelled: each completed entry carries the duration the
    # reset actually took, so the fleet's lost polling time is a sum rather
    # than an estimate.
    reset_downtime_ms_24h = int(sum(entry.get("duration_ms") or 0 for entry in completed_24h))

    last_reset_at: Optional[datetime] = (
        datetime.fromtimestamp(transport.last_context_reset, tz=UTC) if transport.last_context_reset > 0 else None
    )

    # The rows are rounded to 0.1 s: the monitor's float is a monotonic
    # delta, and a sub-decisecond figure is noise an operator would ignore.
    stuck_nodes = [
        StuckNodeStatus(
            device_id=stuck.device_id,
            stuck_duration_sec=round(stuck.stuck_duration_sec, 1),
            errno=stuck.errno,
            errno_name=errorcode.get(stuck.errno, str(stuck.errno)),
        )
        for stuck in transport.stuck_nodes
    ]

    return CoapContextStatus(
        reset_count=transport.context_reset_count,
        reset_count24h=reset_count_24h,
        last_reset_at=last_reset_at,
        last_reset_trigger=transport.last_reset_trigger,
        reset_in_progress=transport.context_reset_in_progress,
        fget_payload_monitor=_build_fget_payload_monitor_status(fget_payload_monitor),
        reset_downtime_ms24h=reset_downtime_ms_24h,
        stuck_nodes=stuck_nodes,
        stuck_nodes_count=len(stuck_nodes),
    )


def _epoch_dt(ts: float | None) -> Optional[datetime]:
    return datetime.fromtimestamp(ts, tz=UTC) if ts is not None else None


def _poller_health(report: Any) -> str:
    """``ok`` while a node on the mesh answered within two minutes, ``down`` when polls get no answer."""
    if report.last_response_at is not None:
        return "ok" if epoch() - report.last_response_at < POLLER_RESPONSE_FRESH_SEC else "down"
    return "down" if report.poll_success_pct is not None else "unknown"


@dataclass(frozen=True)
class RadioMesh:
    """One radio and what the gateway knows of the mesh on it, gathered once.

    Attributes:
        radio: The radio's id.
        protocol: What it runs, ``None`` when it is off.
        rcp_state: Its RCP service's health state (``src.core.shared.health``).
        report: Its mesh's report (``MeshReport``), ``None`` when no mesh runs on it.
        expected_down_count: The mesh's nodes inside a planned down window.
        rcp_health: Its RCP's FATAL counts, when something watches its RCP log.
    """

    radio: str
    protocol: Optional[str]
    rcp_state: str
    report: Any
    expected_down_count: int
    rcp_health: Optional[RcpHealthStatus]

    @property
    def state(self) -> str:
        """``disabled``, ``faulted``, ``no_route``, ``stalled`` or ``up`` (see ``MeshStatus.state``)."""
        report = self.report
        if self.protocol is None:
            return "disabled"
        if report is None or self.rcp_state == HEALTH_DOWN or report.tx_wedged:
            return "faulted"
        if report.no_route_since is not None:
            return "no_route"
        if report.stall_cycles >= 1:
            return "stalled"
        return "up"

    def mesh_health(self, coap_context: Optional[CoapContextStatus]) -> Optional[MeshHealthSummary]:
        """The operator-facing verdict on this mesh; ``None`` for a radio that is off.

        A faulted mesh whose transmitter is not wedged has a border router
        that is not running: Down at once, whatever its counts say. Its nodes
        stay online until they miss enough polls, and a Healthy badge beside a
        stopped radio is wrong. The cloud reads the same rule off ``state``.
        """
        report = self.report
        if self.protocol is None:
            return None
        if report is None or (self.state == "faulted" and not report.tx_wedged):
            return MeshHealthSummary(
                verdict="down",
                headline="This radio's mesh is not running.",
                detail="Nothing on it is being monitored.",
                action="Check the radio's border-router service and the gateway logs.",
                issues=[],
            )
        return build_mesh_health(
            online_node_count=report.online,
            registered_node_count=report.registered,
            expected_down_count=self.expected_down_count,
            poll_success_rate_pct=report.poll_success_pct,
            poller_health=_poller_health(report),
            no_route_to_mesh=report.no_route_since is not None,
            tx_wedge_active=bool(report.tx_wedged),
            coap_context=coap_context,
            stall_cycles=report.stall_cycles,
            rcp_fatal_count_24h=self.rcp_health.fatal_count_24h if self.rcp_health else 0,
        )

    def status(self, coap_context: Optional[CoapContextStatus]) -> MeshStatus:
        report = self.report
        fields: dict[str, Any] = {}
        if report is not None:
            fields = {
                "registered_node_count": report.registered,
                "online_node_count": report.online,
                "last_poll": _epoch_dt(report.last_cycle_at),
                "polling_interval": report.polling_interval,
                "cycle_period": report.cycle_period,
                "stall_cycles": report.stall_cycles,
                "stall_seconds": report.stall_seconds,
                "no_route_since": _epoch_dt(report.no_route_since),
                "poll_success_rate_pct": report.poll_success_pct,
                "last_any_response": _epoch_dt(report.last_response_at),
                "poller_health": _poller_health(report),
                "tx_wedge_active": report.tx_wedged,
            }
        return MeshStatus(
            radio=self.radio,
            protocol=self.protocol,
            state=self.state,
            expected_down_count=self.expected_down_count,
            rcp_health=self.rcp_health,
            mesh_health=self.mesh_health(coap_context),
            **fields,
        )

    def as_wire(self, coap_context: Optional[CoapContextStatus]) -> dict[str, Any]:
        """This mesh's verdict inputs, for a reader that grades the verdict itself.

        The management sidecar's heartbeat forwards these to the cloud, whose fleet view
        must show each mesh exactly as the gateway's own card does. The
        cloud's mirror (``gateway/mesh-condition``) grades the eleven inputs
        as ``build_mesh_health`` does, so each is the value the card was
        graded on:

        * ``tx_wedge_active`` is ``False`` when no detector watches the mesh,
          because the card treats "no evidence" as "not wedged" too.
        * With no CoAP context (the mesh service never started) the reset
          fields carry the values the card assumes: not resetting, no
          resets, no downtime, no trigger.

        A radio that is off, or one whose mesh is not running, carries null
        inputs: there is nothing to grade. Keys are snake_case literals
        because the reader looks them up by name.
        """
        report = self.report
        wire: dict[str, Any] = {"radio": self.radio, "protocol": self.protocol, "state": self.state}
        if report is None:
            return {**wire, "stall_cycles": None, "stall_seconds": None, "inputs": None}
        context = coap_context
        return {
            **wire,
            "stall_cycles": report.stall_cycles,
            "stall_seconds": report.stall_seconds,
            "inputs": {
                "registered": report.registered,
                "online": report.online,
                "expected_down": self.expected_down_count,
                "poll_success_pct": report.poll_success_pct,
                "poller_health": _poller_health(report),
                "no_route_to_mesh": report.no_route_since is not None,
                "tx_wedge_active": bool(report.tx_wedged),
                "reset_in_progress": context.reset_in_progress if context else False,
                "reset_count_24h": context.reset_count24h if context else 0,
                "reset_downtime_ms_24h": context.reset_downtime_ms24h if context else 0,
                "last_reset_trigger": context.last_reset_trigger if context else None,
            },
        }


@dataclass(frozen=True)
class MeshHealthInputs:
    """Everything the meshes' verdicts read, gathered once.

    The status endpoint grades each mesh's card from this, and the heartbeat
    forwards the same gathering for the cloud to grade. Two gatherings of
    "the same" numbers would drift apart the first time one of them learned
    about a new case, and the two surfaces would then disagree about a mesh
    neither of them misread.
    """

    radios: list[RadioMesh]
    coap_context: Optional[CoapContextStatus]

    def mesh_statuses(self) -> list[MeshStatus]:
        return [radio.status(self.coap_context) for radio in self.radios]

    def as_wire(self) -> dict[str, Any]:
        """Each radio's verdict inputs (``RadioMesh.as_wire``), in radio order."""
        return {"meshes": [radio.as_wire(self.coap_context) for radio in self.radios]}


def collect_mesh_health_inputs(
    *,
    gateway_instance: Any,
    gateway_service: Any,
    node_registry: Any,
    rcp_health_monitor: Optional[Any] = None,
    fget_payload_monitor: Optional[Any] = None,
) -> MeshHealthInputs:
    """Gather each radio's mesh and the shared CoAP context from pre-resolved dependencies.

    Every radio the gateway has is reported, one that is off included. A
    missing mesh service, or one whose gateway never started, leaves each
    radio that runs a protocol with no report, which reads as faulted.
    """
    reports = {report.mesh: report for report in (gateway_service.mesh_reports() if gateway_service else [])}
    protocols = {mesh.id: mesh.technology for mesh in (gateway_service.meshes if gateway_service else ())}
    expected_down = {
        n.device_id for n in (node_registry.all() if node_registry is not None else []) if n.is_expected_down()
    }
    watched_radio = getattr(rcp_health_monitor, "radio", None)
    radios = [
        RadioMesh(
            radio=radio,
            protocol=protocols.get(radio),
            rcp_state=gateway_instance.rcp_health(radio)[0],
            report=reports.get(radio),
            expected_down_count=(
                sum(1 for mac in reports[radio].node_macs if mac in expected_down) if radio in reports else 0
            ),
            rcp_health=_build_rcp_health_status(rcp_health_monitor) if radio == watched_radio else None,
        )
        for radio in gateway_instance.radios
    ]
    transport = gateway_service.transport_snapshot() if gateway_service else None
    return MeshHealthInputs(
        radios=radios,
        coap_context=compute_coap_context_status(transport, fget_payload_monitor=fget_payload_monitor),
    )


def compute_gateway_status(
    *,
    config: Any,  # GatewayConfig — typed as Any to avoid pulling gateway_service import chain
    gateway_id: str,
    gateway_instance: Any,
    gateway_service: Any,
    node_registry: Any,
    rcp_health_monitor: Optional[Any] = None,
    fget_payload_monitor: Optional[Any] = None,
    model: type[S] = CoreGatewayStatus,  # type: ignore[assignment]
) -> S:
    """Assemble the full gateway status, as ``model``, from pre-resolved dependencies.

    All infrastructure lookups (DB, settings, serial number) must be done by the
    caller and passed in as plain values — this function is infrastructure-free.
    ``model`` is the product's status model (the ``gateway_status`` slot's),
    which names the status rows its packs add.
    """
    mesh_gateway = gateway_service.gateway if gateway_service else None
    status_dict = gateway_instance.get_status(mesh_gateway is not None)

    status_dict["lat"] = config.lat
    status_dict["lng"] = config.lng
    status_dict["location_set"] = config.lat is not None and config.lng is not None
    status_dict["time_zone"] = config.timezone
    status_dict["site_name"] = config.site_name
    status_dict["gateway_id"] = gateway_id

    inputs = collect_mesh_health_inputs(
        gateway_instance=gateway_instance,
        gateway_service=gateway_service,
        node_registry=node_registry,
        rcp_health_monitor=rcp_health_monitor,
        fget_payload_monitor=fget_payload_monitor,
    )
    meshes = inputs.mesh_statuses()
    status_dict["online_node_count"] = sum(mesh.online_node_count for mesh in meshes)
    status_dict["registered_node_count"] = sum(mesh.registered_node_count for mesh in meshes)
    status_dict["coap_context"] = inputs.coap_context
    status_dict["meshes"] = meshes
    return model(**status_dict)
