# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway status query: the shared CoAP context, and one status per radio."""

from __future__ import annotations

import errno
import re
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.gateway.use_cases.queries.get_gateway_status import (
    RadioMesh,
    collect_mesh_health_inputs,
    compute_coap_context_status,
    compute_gateway_status,
)
from src.core.gateway.use_cases.schemas.gateway_schemas import CoapContextStatus, MeshHealthSummary, RcpHealthStatus
from src.core.shared.health import DOWN, OK, UNKNOWN
from src.mesh import gateway as mesh_gateway_module
from src.mesh.mesh_sweep import MeshReport, PollCycle
from src.mesh.transport_health import CoapTransportSnapshot, StuckNode
from src.testing.mesh_health_wire import WIRE_KEYS, grade_wire, graded

pytestmark = pytest.mark.unit


def _transport(
    stuck: tuple[StuckNode, ...] = (),
    *,
    resets: tuple[dict[str, Any], ...] = (),
    trigger: str | None = None,
) -> CoapTransportSnapshot:
    """The mesh's transport snapshot, with a quiet socket unless told otherwise."""
    return CoapTransportSnapshot(
        context_reset_in_progress=False,
        context_reset_count=len(resets),
        last_context_reset=0,
        last_reset_trigger=trigger,
        context_resets=resets,
        poll_failures=(),
        stuck_nodes=stuck,
        registered_node_count=0,
    )


class TestStuckNodesOnCoapContext:
    """The per-node half of "the transport is unhealthy".

    ``resetCount`` says the CoAP transport is in trouble. These say *which* nodes, and with what errno — the
    question the dashboard's Mesh Network card raised but could not answer, because the data
    existed only behind the diag socket.
    """

    def test_stuck_nodes_are_surfaced_with_their_errno(self) -> None:
        stuck = (
            StuckNode("aa:bb:cc:dd:ee:ff", 42.37, errno.EHOSTUNREACH),
            StuckNode("11:22:33:44:55:66", 8.0, errno.ECONNREFUSED),
        )

        result = compute_coap_context_status(_transport(stuck))

        assert result is not None
        assert result.stuck_nodes_count == 2
        first = result.stuck_nodes[0]
        assert first.device_id == "aa:bb:cc:dd:ee:ff"
        # Rounded to 0.1s: the monitor's float is a monotonic delta, and a
        # sub-decisecond figure is noise an operator would have to ignore.
        assert first.stuck_duration_sec == 42.4
        assert first.errno == errno.EHOSTUNREACH
        assert first.errno_name == "EHOSTUNREACH"

    def test_a_transport_with_no_stuck_node_reports_an_empty_list(self) -> None:
        """No stuck node is an empty list, never a missing field.

        This block rides on ``/gateway/status``, which the dashboard polls every
        10s, and a healthy mesh has no stuck nodes to report.
        """
        result = compute_coap_context_status(_transport())

        assert result is not None
        assert result.stuck_nodes == []
        assert result.stuck_nodes_count == 0

    def test_an_unrecognised_errno_falls_back_to_its_number(self) -> None:
        """``errorcode`` has no entry for every possible errno; the name field
        must still be a string the UI can render."""
        result = compute_coap_context_status(_transport((StuckNode("aa:bb:cc:dd:ee:ff", 1.0, 9999),)))

        assert result is not None
        assert result.stuck_nodes[0].errno_name == "9999"


def _triggers_the_mesh_gateway_can_record() -> set[str]:
    """Every trigger ``MeshGateway`` resets the CoAP context with.

    Read from its source: each ``_perform_context_reset("<trigger>")`` call.
    Every call passes a literal, so a call that passes anything else fails here.
    """
    source = Path(mesh_gateway_module.__file__).read_text()
    calls = re.findall(r"_perform_context_reset\(([^)]*)\)", source)
    calls = [c for c in calls if c != "self, trigger: str"]
    literals = set(re.findall(r'^"([a-z_]+)"$', "\n".join(calls), re.MULTILINE))
    assert literals, calls
    assert len(literals) == len(calls), calls
    return literals


@pytest.mark.parametrize("trigger", sorted(_triggers_the_mesh_gateway_can_record()))
def test_every_trigger_the_mesh_gateway_records_is_reportable(trigger: str) -> None:
    """A trigger the schema rejects fails the whole status response.

    ``CoapContextStatus`` constrains the trigger to a ``Literal``, so one the
    gateway can record but the schema does not name raises on every status
    read until another reset overwrites it — the dashboard, the site view and
    the heartbeat's mesh inputs all go dark after exactly the reset they
    should be reporting.
    """
    result = compute_coap_context_status(_transport(trigger=trigger))

    assert result is not None
    assert result.last_reset_trigger == trigger


_IDLE_CYCLE = PollCycle(
    started_at=None,
    next_cycle_at=None,
    replies=0,
    targets=0,
    completed_replies=0,
    completed_targets=0,
    period_sec=None,
    in_progress=False,
)


def _report(mesh: str = "subghz", technology: str = "wisun", **overrides: Any) -> MeshReport:
    fields: dict[str, Any] = {
        "mesh": mesh,
        "technology": technology,
        "node_macs": tuple(f"{mesh}-{i}" for i in range(48)),
        "online": 48,
        "polling_interval": 5.0,
        "last_cycle_at": time.time(),
        "stall_cycles": 0,
        "stall_seconds": None,
        "no_route_since": None,
        "poll_success_pct": 99.5,
        "last_response_at": time.time(),
        "tx_wedged": False,
        "cycle": _IDLE_CYCLE,
    }
    fields.update(overrides)
    return MeshReport(**fields)


def _radio(report: MeshReport | None, **overrides: Any) -> RadioMesh:
    fields: dict[str, Any] = {
        "radio": report.mesh if report else "2p4ghz",
        "protocol": report.technology if report else None,
        "rcp_state": OK if report else UNKNOWN,
        "report": report,
        "expected_down_count": 0,
        "rcp_health": None,
    }
    fields.update(overrides)
    return RadioMesh(**fields)


def _verdict(radio: RadioMesh, context: CoapContextStatus | None = None) -> MeshHealthSummary:
    """The radio's verdict; every radio these tests grade runs a mesh."""
    verdict = radio.mesh_health(context)
    assert verdict is not None
    return verdict


def _context(**overrides: object) -> CoapContextStatus:
    fields: dict[str, object] = {
        "reset_count": 0,
        "reset_count24h": 0,
        "last_reset_trigger": None,
        "reset_in_progress": False,
        "reset_downtime_ms24h": 0,
    }
    fields.update(overrides)
    return CoapContextStatus(**fields)  # type: ignore[arg-type]


def _gateway_instance(radios: dict[str, str]) -> SimpleNamespace:
    """A ``Gateway`` with these radios and their RCP health states."""
    return SimpleNamespace(
        radios=list(radios),
        rcp_health=lambda radio: (radios[radio], None),
        get_status=lambda _mesh_online: {
            "uptime": 1,
            "time_zone": "UTC",
            "network_status": {"mesh": "online"},
        },
    )


def _mesh_service(transport: CoapTransportSnapshot, reports: list[MeshReport]) -> SimpleNamespace:
    return SimpleNamespace(
        gateway=object(),
        transport_snapshot=lambda: transport,
        mesh_reports=lambda: reports,
        meshes=tuple(SimpleNamespace(id=r.mesh, technology=r.technology) for r in reports),
    )


class TestEachRadioIsGradedByItself:
    """A mesh per radio, each with its own state and verdict; nothing read across them."""

    @pytest.mark.parametrize(
        ("radio", "state"),
        [
            pytest.param(_radio(None), "disabled", id="radio-off"),
            pytest.param(_radio(_report()), "up", id="up"),
            pytest.param(_radio(_report(), rcp_state=DOWN), "faulted", id="rcp-service-down"),
            pytest.param(_radio(_report(tx_wedged=True)), "faulted", id="tx-wedged"),
            pytest.param(_radio(_report(no_route_since=1.0, stall_cycles=3)), "no_route", id="no-route"),
            pytest.param(_radio(_report(stall_cycles=1, stall_seconds=7.0)), "stalled", id="stalled"),
            pytest.param(_radio(None, protocol="thread", rcp_state=OK), "faulted", id="protocol-but-no-mesh-running"),
        ],
    )
    def test_state(self, radio: RadioMesh, state: str) -> None:
        assert radio.state == state

    def test_a_stopped_radio_is_down_while_its_nodes_still_read_online(self) -> None:
        """Its nodes stay online until they miss enough polls; the verdict does not wait."""
        stopped = _radio(_report(), rcp_state=DOWN)

        assert stopped.state == "faulted"
        assert _verdict(stopped).verdict == "down"
        assert _verdict(stopped).headline == "This radio's mesh is not running."

    def test_a_wedged_transmitter_keeps_its_own_verdict(self) -> None:
        verdict = _verdict(_radio(_report(tx_wedged=True)))

        assert verdict.verdict == "down"
        assert "stopped transmitting" in verdict.headline

    def test_a_radio_that_is_off_has_no_verdict(self) -> None:
        assert _radio(None).mesh_health(None) is None

    def test_one_mesh_down_leaves_the_other_healthy(self) -> None:
        """The stall of one mesh is not read into the other's verdict."""
        silent = _radio(_report("2p4ghz", "thread", online=0, stall_cycles=4, last_response_at=time.time() - 600))
        healthy = _radio(_report())

        assert _verdict(silent).verdict == "down"
        assert _verdict(healthy).verdict == "ok"

    def test_the_rcp_crash_count_is_its_radios_issue_only(self) -> None:
        crashes = RcpHealthStatus(fatal_count_24h=2, last_fatal=None)
        verdict = _verdict(_radio(_report(), rcp_health=crashes))

        assert verdict.issues == ["Radio co-processor crashed 2 times in 24h"]

    def test_poller_is_unknown_before_any_poll(self) -> None:
        """Nodes seeded at boot are registered before the first poll; that is no outage."""
        status = _radio(_report(online=0, poll_success_pct=None, last_response_at=None)).status(None)

        assert status.poller_health == "unknown"
        assert status.mesh_health is not None
        assert status.mesh_health.verdict != "down"

    def test_one_unanswered_poll_is_enough_to_judge(self) -> None:
        status = _radio(_report(online=0, poll_success_pct=0.0, last_response_at=None)).status(None)

        assert status.poller_health == "down"

    def test_a_stale_last_answer_is_a_down_poller(self) -> None:
        status = _radio(_report(last_response_at=time.time() - 300)).status(None)

        assert status.poller_health == "down"


class TestCollectingTheRadios:
    def test_every_radio_is_reported_a_radio_that_is_off_included(self) -> None:
        service = _mesh_service(_transport(), [_report()])
        inputs = collect_mesh_health_inputs(
            gateway_instance=_gateway_instance({"subghz": OK, "2p4ghz": UNKNOWN}),
            gateway_service=service,
            node_registry=None,
        )

        assert [(r.radio, r.state) for r in inputs.radios] == [("subghz", "up"), ("2p4ghz", "disabled")]

    def test_a_missing_mesh_service_reads_each_radio_with_a_protocol_as_off(self) -> None:
        inputs = collect_mesh_health_inputs(
            gateway_instance=_gateway_instance({"subghz": OK}), gateway_service=None, node_registry=None
        )

        assert inputs.coap_context is None
        assert [r.state for r in inputs.radios] == ["disabled"]

    def test_expected_down_is_counted_per_mesh(self) -> None:
        registry = MagicMock()
        registry.all.return_value = [
            SimpleNamespace(device_id="subghz-1", is_expected_down=lambda: True),
            SimpleNamespace(device_id="2p4ghz-1", is_expected_down=lambda: True),
            SimpleNamespace(device_id="2p4ghz-2", is_expected_down=lambda: True),
            SimpleNamespace(device_id="subghz-2", is_expected_down=lambda: False),
        ]
        service = _mesh_service(_transport(), [_report(), _report("2p4ghz", "thread")])
        inputs = collect_mesh_health_inputs(
            gateway_instance=_gateway_instance({"subghz": OK, "2p4ghz": OK}),
            gateway_service=service,
            node_registry=registry,
        )

        assert [r.expected_down_count for r in inputs.radios] == [1, 2]

    def test_the_rcp_monitor_fills_its_own_radio_only(self) -> None:
        monitor = SimpleNamespace(radio="subghz", fatal_count_24h=lambda: 3, last_fatal=lambda: None)
        service = _mesh_service(_transport(), [_report(), _report("2p4ghz", "thread")])
        inputs = collect_mesh_health_inputs(
            gateway_instance=_gateway_instance({"subghz": OK, "2p4ghz": OK}),
            gateway_service=service,
            node_registry=None,
            rcp_health_monitor=monitor,
        )

        assert [r.rcp_health.fatal_count_24h if r.rcp_health else None for r in inputs.radios] == [3, None]

    def test_the_status_response_carries_each_radios_status(self) -> None:
        """The status endpoint is one reader of the gathering, not a second gathering."""
        now = time.time()
        transport = _transport(resets=({"type": "completed", "ts": now, "duration_ms": 1500},), trigger="recvq_stall")
        service = _mesh_service(
            transport, [_report(online=40), _report("2p4ghz", "thread", node_macs=("a",), online=1)]
        )
        instance = _gateway_instance({"subghz": OK, "2p4ghz": OK})
        config = SimpleNamespace(lat=1.0, lng=2.0, timezone="UTC", site_name="Test Site")

        status = compute_gateway_status(
            config=config,
            gateway_id="GW-1",
            gateway_instance=instance,
            gateway_service=service,
            node_registry=None,
        )
        inputs = collect_mesh_health_inputs(gateway_instance=instance, gateway_service=service, node_registry=None)

        assert status.online_node_count == 41
        assert status.registered_node_count == 49
        assert status.coap_context is not None
        assert status.coap_context.reset_count24h == 1
        assert status.meshes == inputs.mesh_statuses()
        assert [(m.radio, m.protocol, m.state) for m in status.meshes] == [
            ("subghz", "wisun", "up"),
            ("2p4ghz", "thread", "up"),
        ]


class TestEachMeshOnTheWire:
    """``as_wire()``: each mesh's verdict inputs, for a reader that grades them itself.

    The management sidecar's heartbeat forwards these to the cloud, which must show the
    gateway's own card for each mesh. The keys are read by name on the far
    side, so they are pinned here as literals.
    """

    def test_keys_and_values(self) -> None:
        wire = _radio(
            _report(online=40, poll_success_pct=87.5, tx_wedged=True, stall_cycles=2, stall_seconds=12.0),
            expected_down_count=2,
        ).as_wire(
            _context(
                reset_count24h=4,
                reset_downtime_ms24h=12_000,
                last_reset_trigger="recvq_stall",
                reset_in_progress=True,
            )
        )

        assert wire == {
            "radio": "subghz",
            "protocol": "wisun",
            "state": "faulted",
            "stall_cycles": 2,
            "stall_seconds": 12.0,
            "inputs": {
                "registered": 48,
                "online": 40,
                "expected_down": 2,
                "poll_success_pct": 87.5,
                "poller_health": "ok",
                "no_route_to_mesh": False,
                "tx_wedge_active": True,
                "reset_in_progress": True,
                "reset_count_24h": 4,
                "reset_downtime_ms_24h": 12_000,
                "last_reset_trigger": "recvq_stall",
            },
        }
        assert set(wire["inputs"]) == WIRE_KEYS

    def test_a_radio_that_is_off_carries_no_inputs(self) -> None:
        assert _radio(None).as_wire(None) == {
            "radio": "2p4ghz",
            "protocol": None,
            "state": "disabled",
            "stall_cycles": None,
            "stall_seconds": None,
            "inputs": None,
        }

    def test_no_transport_state_sends_the_quiet_values(self) -> None:
        """A mesh service that never started has no resets to report."""
        inputs = _radio(_report()).as_wire(None)["inputs"]

        assert inputs["reset_in_progress"] is False
        assert inputs["reset_count_24h"] == 0
        assert inputs["reset_downtime_ms_24h"] == 0
        assert inputs["last_reset_trigger"] is None

    def test_an_unknown_wedge_is_sent_as_not_wedged(self) -> None:
        """No detector reads ``None``; the card grades it as False, so the wire carries False."""
        unwatched = _radio(_report(tx_wedged=None))

        assert unwatched.as_wire(None)["inputs"]["tx_wedge_active"] is False
        assert _verdict(unwatched).verdict == "ok"
        assert unwatched.state == "up"

    @pytest.mark.parametrize(
        ("radio", "context"),
        [
            pytest.param(_radio(_report()), None, id="all-reachable"),
            pytest.param(
                _radio(_report(node_macs=(), online=0, poll_success_pct=None, last_response_at=None)),
                None,
                id="no-nodes",
            ),
            pytest.param(_radio(_report(online=40)), None, id="fair"),
            pytest.param(_radio(_report(online=10)), None, id="degraded"),
            pytest.param(_radio(_report(online=0)), None, id="silent"),
            pytest.param(
                _radio(_report(online=0, poll_success_pct=None, last_response_at=None)), None, id="first-cycle"
            ),
            pytest.param(_radio(_report(last_response_at=time.time() - 600)), None, id="poller-down"),
            pytest.param(_radio(_report(online=46), expected_down_count=2), None, id="expected-down"),
            pytest.param(_radio(_report(poll_success_pct=70.0)), None, id="low-poll-success"),
            pytest.param(_radio(_report(no_route_since=1.0)), None, id="no-route"),
            pytest.param(_radio(_report(tx_wedged=True)), _context(reset_downtime_ms24h=95_000), id="wedged"),
            pytest.param(_radio(_report()), _context(reset_in_progress=True), id="resetting"),
            pytest.param(
                _radio(_report()),
                _context(reset_count24h=5, reset_downtime_ms24h=30_000, last_reset_trigger="recvq_growth"),
                id="unstable",
            ),
            pytest.param(_radio(_report()), _context(reset_count24h=3), id="unstable-no-trigger"),
            pytest.param(_radio(_report()), _context(reset_count24h=1), id="one-reset"),
        ],
    )
    def test_the_wire_grades_to_the_card(self, radio: RadioMesh, context: CoapContextStatus | None) -> None:
        """Eleven inputs are enough to reproduce the verdict, headline, detail and action."""
        assert graded(grade_wire(radio.as_wire(context)["inputs"])) == graded(radio.mesh_health(context))
