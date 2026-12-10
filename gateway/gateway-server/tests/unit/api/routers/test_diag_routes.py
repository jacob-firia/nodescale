# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the HTTP diagnostic router.

**What is deliberately not tested here.** Handler logic. ``test_diag_handlers.py``
already holds 181 tests over these same functions, including the JSON-safety
assertion that makes returning ``dict[str, Any]`` safe. Re-asserting handler
output through a TestClient would duplicate that suite against a slower harness
and pin nothing new.

**What is tested.** The three things this router actually owns:

1. **Argument adaptation.** Six handlers still carry the ``args: list[Any]``
   signature they were written against, so the router builds that list from
   typed params. Each parser is
   picky in its own way, and a mismatch produces a *plausible wrong answer*
   (the default limit, fleet-wide stats instead of per-device) rather than an
   error. These are asserted as pure functions.
2. **Parameter binding + envelope.** That each route reaches its handler with
   the params it bound, and returns ``{meta, data}``.
3. **Degraded startup.** That an unwired collaborator surfaces as 503, not 500.

Routes are registered on a bare router rather than the module's admin one, so
these exercise transport in isolation, not auth.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies.monitoring_deps import get_monitoring_service
from src.api.dependencies.read_model_deps import get_fleet_aggregate_service
from src.api.routers.diag_routes import (
    alarms_args,
    commands_args,
    commission_trace_args,
    device_events_all_args,
    device_events_args,
    device_events_stats_args,
    errors_args,
    poll_errors_args,
    register_diag_routes,
    rollout_progress_args,
    vm_cache_args,
)
from src.core.observability.use_cases.diag_handlers import NODE_CLI_READ_VERBS
from src.infrastructure.errors import ApiError, api_error_handler
from src.mesh.mesh_sweep import MeshReport, PollCycle

# ── 1. Argument adapters ─────────────────────────────────────────────────────


def test_errors_args_puts_the_bare_limit_first() -> None:
    """``handle_errors`` ``int()``s any non-``--`` token; the limit must lead."""
    assert errors_args(20, None, None) == ["20"]
    assert errors_args(5, "mesh", "ERROR") == ["5", "--component=mesh", "--severity=ERROR"]


def test_errors_args_omits_unset_filters() -> None:
    """An absent filter must not render as ``--component=None``.

    The handler would read that literal string as a component name and match
    nothing, returning an empty list that looks like "no errors".
    """
    assert errors_args(20, "mesh", None) == ["20", "--component=mesh"]
    assert errors_args(20, None, "WARNING") == ["20", "--severity=WARNING"]


def test_poll_errors_args_renders_a_digit_limit() -> None:
    """``handle_poll_errors`` gates the limit on ``str.isdigit()``.

    A non-digit token is skipped silently and the handler's own default (50) is
    used, so the caller would get 50 rows while believing it asked for another
    number. The route's ``ge=1`` is what keeps this reachable only with digits.
    """
    assert poll_errors_args(10, None) == ["10"]
    assert poll_errors_args(10, None)[0].isdigit()
    assert poll_errors_args(50, "00:11:22:33:44:55") == ["50", "--node=00:11:22:33:44:55"]


def test_device_events_all_args_uses_the_type_flag_name() -> None:
    """The handler parses ``--type=``, even though the concept is event_kind."""
    assert device_events_all_args(50, None) == ["50"]
    assert device_events_all_args(25, "REPORTED_CHANGE") == ["25", "--type=REPORTED_CHANGE"]


def test_device_events_stats_args_is_empty_for_fleet_wide() -> None:
    """No MAC means fleet-wide stats, which the handler signals with an empty list."""
    assert device_events_stats_args(None) == []
    assert device_events_stats_args("00:11:22:33:44:55") == ["00:11:22:33:44:55"]


def test_vm_cache_args_passes_the_sub_view_through() -> None:
    """The HTTP lane passes the vm-cache sub-view through unchanged.

    ``_VM_CACHE_VIEWS`` is ``("summary", "device")``. A stale catalog row for
    the per-node view's older name returned ``unknown sub-view`` once the
    socket renamed it; the HTTP lane sends exactly the view it was given.
    """
    assert vm_cache_args("summary", None) == ["summary"]
    assert vm_cache_args("device", "00:11:22:33:44:55") == ["device", "00:11:22:33:44:55"]


def test_commission_trace_args_carries_only_the_limit() -> None:
    """The MAC is a path param; the handler takes it positionally, not in args."""
    assert commission_trace_args(200) == ["200"]


def test_rollout_progress_args_gates_the_full_series_behind_the_flag() -> None:
    """No ``--device=`` means the summary; the flag is the size switch, not a filter.

    Unfiltered the full sample ring is ~1.65MB for a 500-device rollout. If the
    route emitted the flag unconditionally — say with an empty value — every
    call would take the expensive branch.
    """
    assert rollout_progress_args(None) == []
    assert rollout_progress_args("dev-7") == ["--device=dev-7"]


def test_commands_args_renders_the_bare_limit() -> None:
    """``handle_commands`` ``int()``s the first non-``--`` token."""
    assert commands_args(50) == ["50"]


def test_device_events_args_uses_the_handlers_flag_names() -> None:
    """``--event-kind=``: the only event kind argument ``device-events`` takes."""
    assert device_events_args(10, None, None, None) == ["10"]
    assert device_events_args(10, "operator", "envsns", "command_issued") == [
        "10",
        "--source-kind=operator",
        "--feature-set=envsns",
        "--event-kind=command_issued",
    ]


def test_alarms_args_is_two_slot_positional() -> None:
    """``[view]`` or ``[view, node_id]`` — the handler reads ``args[1]`` for the node."""
    assert alarms_args("all", None) == ["all"]
    assert alarms_args("config", "node-3") == ["config", "node-3"]


# ── 2. Binding + envelope ────────────────────────────────────────────────────


def _client(**state: Any) -> TestClient:
    """A minimal app carrying the diag routes and the given ``app.state``.

    The factories read ``request.app.state`` directly, so seeding state is
    enough — no dependency overrides. ``api_error_handler`` is registered so a
    503 renders as a response rather than propagating as an exception.
    """
    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    bare = APIRouter(prefix="/api/v1/diag")
    register_diag_routes(bare)
    app.include_router(bare)
    for key, value in state.items():
        setattr(app.state, key, value)
    return TestClient(app, raise_server_exceptions=False)


class _RecordingErrorStore:
    """Captures the args list the route handed the handler."""

    def __init__(self) -> None:
        self.seen: list[Any] | None = None

    def get_recent(self, limit: int = 50, component: Any = None, min_severity: Any = None) -> list[Any]:
        self.seen = [limit, component, min_severity]
        return []

    def get_stats(self) -> dict[str, Any]:
        return {"total_errors": 0, "buffer_size": 0}


def test_errors_route_envelopes_and_binds_query_params() -> None:
    """The route returns ``{meta, data}`` and the query params reach the store."""
    store = _RecordingErrorStore()
    response = _client(error_store=store).get("/api/v1/diag/errors?limit=7&component=mesh")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"meta", "data"}
    assert "requestId" in body["meta"]
    assert body["data"]["count"] == 0
    # limit and component travelled the whole way through the args list.
    assert store.seen == [7, "mesh", None]


def test_vm_cache_route_rejects_a_sub_view_it_does_not_serve() -> None:
    """``view=node`` is a 422 here, not a 200 carrying ``{"error": ...}``.

    The ``Literal`` on this route refuses a sub-view the cache does not
    serve, so no request that cannot succeed reaches the handler.
    """
    client = _client(vm_cache_diag_views=SimpleNamespace(summary=lambda: {"vm_count": 0}))
    assert client.get("/api/v1/diag/vm-cache?view=node").status_code == 422
    assert client.get("/api/v1/diag/vm-cache?view=summary").status_code == 200


def test_alarm_counts_route_envelopes_the_counts_unchanged() -> None:
    """The route passes the view's dict through without reshaping the keys.

    The management sidecar's heartbeat reads ``data.annunciated`` and
    ``data.active_unacknowledged`` by name from this envelope, so a rename
    anywhere on the path would leave the cloud storing nulls with no error
    anywhere. Pinned as literals here and again in the view's own test.
    """
    views = SimpleNamespace(counts=lambda: {"annunciated": 3, "active_unacknowledged": 2})
    response = _client(alarms_diag_views=views).get("/api/v1/diag/alarm-counts")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"meta", "data"}
    assert body["data"]["annunciated"] == 3
    assert body["data"]["active_unacknowledged"] == 2


class _StubMonitoringService:
    """Answers the unfiltered dashboard counts only; any filter would be a wrong key."""

    def dashboard_fleet_part(self, kind_filters: Any = None, role: Any = None) -> Any:
        assert (kind_filters, role) == ({}, None)
        return SimpleNamespace(total_nodes=7, online_nodes=5)


def test_device_counts_route_serves_the_unfiltered_dashboard_totals() -> None:
    """Snake-case ``total`` / ``online``, lifted from the unfiltered dashboard.

    The management sidecar's heartbeat reads ``data.total`` and ``data.online`` by name and
    sends them as the site's node counts. The route must ask the aggregates
    for the unfiltered slot — the key the overview tile uses — or
    the cloud and the tile would be two computations that merely usually agree.
    """
    keys: list[Any] = []

    def dashboard(key: Any, compute: Any) -> Any:
        keys.append(key)
        return compute()

    client = _client()
    app: Any = client.app
    app.dependency_overrides[get_monitoring_service] = _StubMonitoringService
    app.dependency_overrides[get_fleet_aggregate_service] = lambda: SimpleNamespace(dashboard=dashboard)

    response = client.get("/api/v1/diag/device-counts")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"meta", "data"}
    assert body["data"] == {"total": 7, "online": 5}
    assert keys == [((), None)]


class _StubRegistryNode:
    def __init__(self, device_id: str, *, expected_down: bool) -> None:
        self.device_id = device_id
        self._expected_down = expected_down

    def is_expected_down(self) -> bool:
        return self._expected_down


def test_mesh_health_inputs_route_serves_each_meshs_inputs_by_name() -> None:
    """One entry per radio, a radio that is off included, with snake-case keys pinned whole.

    The management sidecar's heartbeat reads each key by name and the cloud grades each
    mesh from its inputs with its own copy of ``build_mesh_health``. A key
    renamed or added here would reach the cloud as a missing field, so the
    whole object is pinned rather than a subset.
    """
    report = MeshReport(
        mesh="subghz",
        technology="wisun",
        node_macs=("aa", "bb", "cc", "dd", "ee", "ff"),
        online=4,
        polling_interval=5.0,
        last_cycle_at=None,
        stall_cycles=0,
        stall_seconds=None,
        no_route_since=None,
        poll_success_pct=90.0,
        last_response_at=None,
        tx_wedged=None,
        cycle=PollCycle(
            started_at=None,
            next_cycle_at=None,
            replies=0,
            targets=0,
            completed_replies=0,
            completed_targets=0,
            period_sec=None,
            in_progress=False,
        ),
    )
    mesh_service = SimpleNamespace(
        gateway=None,
        transport_snapshot=lambda: None,
        mesh_reports=lambda: [report],
        meshes=(SimpleNamespace(id="subghz", technology="wisun"),),
    )
    radios = SimpleNamespace(radios=["subghz", "2p4ghz"], rcp_health=lambda radio: ("OK", None))
    registry = SimpleNamespace(
        all=lambda: [
            _StubRegistryNode("aa", expected_down=True),
            _StubRegistryNode("bb", expected_down=False),
        ]
    )
    client = _client(mesh_service=mesh_service, gateway_instance=radios, node_registry=registry)

    response = client.get("/api/v1/diag/mesh-health-inputs")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"meta", "data"}
    assert body["data"] == {
        "meshes": [
            {
                "radio": "subghz",
                "protocol": "wisun",
                "state": "up",
                "stall_cycles": 0,
                "stall_seconds": None,
                "inputs": {
                    "registered": 6,
                    "online": 4,
                    "expected_down": 1,
                    # Polls went out and no response was ever timestamped:
                    # nothing recent came back.
                    "poll_success_pct": 90.0,
                    "poller_health": "down",
                    "no_route_to_mesh": False,
                    # No detector watches the mesh: graded, and sent, as not wedged.
                    "tx_wedge_active": False,
                    # The mesh service never started (``gateway`` is None): no transport state.
                    "reset_in_progress": False,
                    "reset_count_24h": 0,
                    "reset_downtime_ms_24h": 0,
                    "last_reset_trigger": None,
                },
            },
            {
                "radio": "2p4ghz",
                "protocol": None,
                "state": "disabled",
                "stall_cycles": None,
                "stall_seconds": None,
                "inputs": None,
            },
        ]
    }


def test_mesh_health_inputs_route_needs_the_gateways_radios() -> None:
    """Without the radios it cannot say which meshes exist: a 503 naming them."""
    mesh_service = SimpleNamespace(gateway=None, mesh_reports=list, meshes=())
    response = _client(mesh_service=mesh_service, node_registry=SimpleNamespace(all=list)).get(
        "/api/v1/diag/mesh-health-inputs"
    )

    assert response.status_code == 503
    assert "gateway_instance" in response.text


def test_version_route_serves_the_running_software_version(monkeypatch: pytest.MonkeyPatch) -> None:
    """``{"version": ...}``, the same value ``/api/v1/system/version`` reports.

    The management sidecar's heartbeat reports it to the cloud beside the image it read
    from Docker, so the cloud can say which build a container is running.
    """
    from src.api.routers import diag_routes

    monkeypatch.setattr(diag_routes, "get_settings", lambda: SimpleNamespace(SW_VERSION="2026.10.1"))

    response = _client().get("/api/v1/diag/version")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"meta", "data"}
    assert body["data"] == {"version": "2026.10.1"}


def test_read_path_route_serves_the_meter_without_its_read_models() -> None:
    """The counters exist from import, so a degraded startup still answers.

    It is the read a technician takes to ask "is the memo hitting?" on a slow
    gateway; a 503 there would hide the answer exactly when it is wanted.
    """
    response = _client().get("/api/v1/diag/read-path")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"meta", "data"}
    assert set(body["data"]) == {"counters", "aggregates", "summaries"}
    assert body["data"]["summaries"] is None


def test_device_events_stats_route_rejects_a_flag_shaped_mac() -> None:
    """A ``--``-prefixed MAC would silently downgrade to fleet-wide stats."""
    client = _client(device_event_log=SimpleNamespace(get_stats=lambda: {"total": 0}))
    assert client.get("/api/v1/diag/device-events-stats?node_mac=--type=X").status_code == 422


@pytest.mark.parametrize(
    ("path", "attr"),
    [
        ("/api/v1/diag/errors", "error_store"),
        ("/api/v1/diag/error-stats", "error_store"),
        ("/api/v1/diag/error-rate", "error_store"),
        ("/api/v1/diag/poll-errors", "mesh_service"),
        ("/api/v1/diag/udp6-context", "mesh_service"),
        ("/api/v1/diag/ondemand", "mesh_service"),
        ("/api/v1/diag/device-events-all", "device_event_log"),
        ("/api/v1/diag/device-events-stats", "device_event_log"),
        ("/api/v1/diag/vm-cache", "vm_cache_diag_views"),
        ("/api/v1/diag/services", "service_registry"),
        ("/api/v1/diag/twins", "mesh_service"),
        ("/api/v1/diag/twin/aa:bb", "mesh_service"),
        ("/api/v1/diag/twin-sync/aa:bb", "mesh_service"),
        ("/api/v1/diag/twin-sync-all/aa:bb", "mesh_service"),
        ("/api/v1/diag/buffer", "device_event_ring"),
        ("/api/v1/diag/stats", "device_event_ring"),
        ("/api/v1/diag/poll-trace", "poll_tracer"),
        ("/api/v1/diag/coap-context", "mesh_service"),
        ("/api/v1/diag/health", "mesh_service"),
        ("/api/v1/diag/rollouts", "rollout_coordinator"),
        ("/api/v1/diag/rollout?id=r-1", "rollout_coordinator"),
        ("/api/v1/diag/rollout-progress?id=r-1", "rollout_coordinator"),
        ("/api/v1/diag/rollout-events?id=r-1", "rollout_coordinator"),
        ("/api/v1/diag/firmware-files", "firmware_provider"),
        ("/api/v1/diag/command-log/aa:bb", "mesh_service"),
        ("/api/v1/diag/commands", "command_ring"),
        ("/api/v1/diag/command-detail?id=c-1", "command_ring"),
        ("/api/v1/diag/device-events/aa:bb", "device_event_ring"),
        ("/api/v1/diag/alarms", "alarms_diag_views"),
        ("/api/v1/diag/alarm-counts", "alarms_diag_views"),
        ("/api/v1/diag/mesh-health-inputs", "mesh_service"),
        ("/api/v1/diag/node-cli/aa:bb?verb=net", "mesh_service"),
    ],
)
def test_route_returns_503_when_its_collaborator_is_unwired(path: str, attr: str) -> None:
    """A degraded startup is a 503 naming the missing piece, never a 500.

    Every collaborator here is nullable in production: ``_init_diagnostics``
    returns ``None`` on failure and several views are built only inside an
    ``if``. A 500 would tell an operator nothing about which subsystem is down.
    """
    response = _client().get(path)
    assert response.status_code == 503
    assert attr in response.text


def test_registering_twice_yields_identical_route_sets() -> None:
    """Both lanes must expose the same commands.

    ``register_diag_routes`` exists so the admin and loopback routers cannot
    drift; if one lane could carry a route the other lacked, a catalog template
    would work on one transport and 404 on the other.
    """
    admin = APIRouter(prefix="/api/v1/diag")
    internal = APIRouter(prefix="/api/internal/diag")
    register_diag_routes(admin)
    register_diag_routes(internal)

    def suffixes(router: APIRouter, prefix: str) -> set[tuple[str, frozenset[str]]]:
        return {
            (r.path[len(prefix) :], frozenset(r.methods))  # type: ignore[attr-defined]
            for r in router.routes
        }

    assert suffixes(admin, "/api/v1/diag") == suffixes(internal, "/api/internal/diag")
    # The number is pinned so that a route added to one registration and not
    # the other is a failure here rather than a surprise on one transport.
    assert len(admin.routes) == 37


def test_health_components_exists_on_the_loopback_lane() -> None:
    """The management sidecar holds no credential and can reach only this lane.

    Spelled out separately from the parity test above because the heartbeat
    depends on it specifically: a health read that existed only on the authed
    lane would be unreachable by the one caller that forwards it to the cloud.
    """
    internal = APIRouter(prefix="/api/internal/diag")
    register_diag_routes(internal)

    paths = {r.path for r in internal.routes}  # type: ignore[attr-defined]
    assert "/api/internal/diag/health-components" in paths


def test_device_counts_exists_on_the_loopback_lane() -> None:
    """The heartbeat's node counts come from here; same reasoning as above."""
    internal = APIRouter(prefix="/api/internal/diag")
    register_diag_routes(internal)

    paths = {r.path for r in internal.routes}  # type: ignore[attr-defined]
    assert "/api/internal/diag/device-counts" in paths


def test_mesh_health_inputs_exists_on_the_loopback_lane() -> None:
    """The heartbeat's mesh verdict inputs come from here; same reasoning as above."""
    internal = APIRouter(prefix="/api/internal/diag")
    register_diag_routes(internal)

    paths = {r.path for r in internal.routes}  # type: ignore[attr-defined]
    assert "/api/internal/diag/mesh-health-inputs" in paths


def test_version_exists_on_the_loopback_lane() -> None:
    """The heartbeat's gateway-server version comes from here.

    ``/api/v1/system/version`` needs a session, which the sidecar cannot hold.
    """
    internal = APIRouter(prefix="/api/internal/diag")
    register_diag_routes(internal)

    paths = {r.path for r in internal.routes}  # type: ignore[attr-defined]
    assert "/api/internal/diag/version" in paths


# ── 4. Structural tripwires ──────────────────────────────────────────────────


def test_node_cli_literal_matches_allowlist() -> None:
    """The route's ``Literal`` and the handler's allowlist must name the same verbs.

    Two independent gates guard the live node CLI: FastAPI 422s
    an unlisted verb before any handler code runs, and ``_is_bare_read_verb``
    refuses it again downstream. They are declared in different modules, so
    adding a verb to ``NODE_CLI_READ_VERBS`` would silently leave the HTTP lane
    refusing it — or, worse in the other direction, a verb widened only in the
    route's ``Literal`` would reach a node the handler's own whitelist was
    written to keep it away from. Neither drift can survive this assertion.
    """
    import typing

    from src.api.routers import diag_routes

    router = APIRouter()
    diag_routes.register_diag_routes(router)
    route = next(r for r in router.routes if r.path == "/node-cli/{query}")  # type: ignore[attr-defined]
    annotation = typing.get_type_hints(route.endpoint)["verb"]  # type: ignore[attr-defined]

    assert set(typing.get_args(annotation)) == set(NODE_CLI_READ_VERBS)
