# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""POST /api/v1/dev/sync/seed-divergence — the staged divergence fixture.

Everything downstream of this endpoint trusts it: a Playwright script that
asserts a stuck chip renders, an end-to-end check, a person clicking through the
device page. So the thing worth pinning is not that it returns 200 — it is the
order of operations, because every way this fixture can lie is an ordering
mistake. Freeze the device after the write and it has already converged; skip
the settling poll and the caller reads a pre-poll state; seed two nodes out of
three and the caller blames the product for the third.

The mock network itself is faked here. What it does (freeze an override) is
covered where it lives; what matters at this layer is that the endpoint asks
for it, asks before writing, and asks on the right nodes.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_commands_manager, get_mesh_service, get_node_registry
from src.api.dependencies.auth_deps import get_current_user
from src.api.dependencies.dev_deps import get_mocknet_manager
from src.api.routers.dev_sync_routes import router as dev_sync_router
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.commands.commands_domain import PropertySyncState, SyncStatus
from src.core.shared.clock import epoch
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store import get_store
from src.infrastructure.store.store import Store
from src.mesh.feature_encoder import PropAccess

pytestmark = pytest.mark.unit

POLL = 60.0
FS, PROP = "pwr", "htrTgtC"


class _RecordingMockNet:
    """Records the drive verbs in the order they were issued."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def send_command(self, device_id: str, command: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((device_id, command))
        return {"success": True}


class _RecordingMesh:
    def __init__(self) -> None:
        self.events: list[str] = []

    def poll_interval_sec(self) -> float:
        return POLL

    async def poll_once(self) -> int:
        self.events.append("poll")
        return 0

    async def advertise_once(self) -> None:
        self.events.append("advertise")


def _store(count: int = 3) -> Store:
    store = Store()
    store.register(NodeConfig, persistent=False)
    for n in range(1, count + 1):
        wp = f"node-{n:03d}"
        store.put(NodeConfig, wp, NodeConfig(node_id=wp, device_id=f"AA:{n:02d}", name=f"Row {n}"))
    return store


class _FakeNode:
    """A node that reports the seeded property, which is what makes it eligible."""

    # The device resolver reads the Node's inter-poll motion observation, so
    # device-state resolution can tell a moving device from a still one. A
    # stand-in has no poll history and therefore no observation.
    motion = None

    def __init__(self, value: Any = 0) -> None:
        self.value = value
        self.connectivity = MagicMock(status="online")
        self.device_type = "env_sensor"
        self.feature_set_names = [FS]

    def get_all_feature_data(self) -> dict[str, dict[str, Any]]:
        return {FS: {PROP: self.value}}

    def get_all_reported_at(self) -> dict[str, dict[str, float]]:
        return {}


def _client(
    store: Store,
    mocknet: Any,
    mesh: Any,
    states: dict[str, PropertySyncState],
    nodes: dict[str, _FakeNode] | None = None,
) -> TestClient:
    app = FastAPI()
    # The routes are owner-only (viewer-roles); sign an owner in.
    app.dependency_overrides[get_current_user] = lambda: {"username": "dev", "role": "owner"}
    app.add_exception_handler(ApiError, api_error_handler)
    app.include_router(dev_sync_router, prefix="/api/v1/dev")

    fleet = nodes if nodes is not None else {c.device_id: _FakeNode() for c in store.get_all(NodeConfig)}
    registry = MagicMock()
    registry.get.side_effect = fleet.get

    commands = MagicMock()
    commands.get_or_create.side_effect = lambda device_id: MagicMock(
        get_property_sync_state=lambda fs, prop: states.get(device_id),
        get_all_property_sync_states=lambda: ({FS: {PROP: states[device_id]}} if device_id in states else {}),
    )

    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_mesh_service] = lambda: mesh
    app.dependency_overrides[get_mocknet_manager] = lambda: mocknet
    app.dependency_overrides[get_node_registry] = lambda: registry
    app.dependency_overrides[get_commands_manager] = lambda: commands
    return TestClient(app)


def _pending_state() -> PropertySyncState:
    state = PropertySyncState(desired=2, sync_status=SyncStatus.PENDING, access=PropAccess.RW_NV)
    state.queued_at = epoch()
    return state


def _seed(client: TestClient, body: dict[str, Any] | None = None) -> dict[str, Any]:
    response = client.post("/api/v1/dev/sync/seed-divergence", json=body or {})
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()["data"]
    return data


def test_the_three_shapes_land_on_the_first_three_nodes_in_id_order(monkeypatch) -> None:
    """Deterministic assignment is the point: a test that stages the fixture
    must be able to name the node it will then assert against."""
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", lambda *a, **k: None)
    data = _seed(_client(_store(), _RecordingMockNet(), _RecordingMesh(), {}))

    assert [(n["shape"], n["nodeId"]) for n in data["nodes"]] == [
        ("pending", "node-001"),
        ("stuck", "node-002"),
        ("offline_queued", "node-003"),
    ]


def test_the_devices_are_staged_before_anything_is_written(monkeypatch) -> None:
    """The ordering the whole fixture rests on.

    A node that is still applying writes when its write arrives echoes it on
    the next poll, and the pending shape is gone before the caller ever sees
    it. Freezing first is what makes the state stay put.
    """
    order: list[str] = []
    mocknet = _RecordingMockNet()

    def _spy_write(*_args: Any, **_kwargs: Any) -> None:
        order.append("write")

    original = mocknet.send_command

    async def _tracking(device_id: str, command: str, args: dict[str, Any]) -> dict[str, Any]:
        order.append(f"mock:{command}")
        return await original(device_id, command, args)

    mocknet.send_command = _tracking  # type: ignore[method-assign]
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", _spy_write)

    _seed(_client(_store(), mocknet, _RecordingMesh(), {}))

    assert order.index("write") > max(i for i, step in enumerate(order) if step.startswith("mock:"))


def test_two_nodes_get_frozen_and_one_gets_taken_offline(monkeypatch) -> None:
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", lambda *a, **k: None)
    mocknet = _RecordingMockNet()
    _seed(_client(_store(), mocknet, _RecordingMesh(), {}))

    assert mocknet.calls == [
        ("AA:01", "drop_writes"),
        ("AA:02", "drop_writes"),
        ("AA:03", "set_online"),
    ]


def test_the_stuck_node_is_aged_past_the_threshold(monkeypatch) -> None:
    """Backdating rather than waiting is the whole reason this is usable in a
    test: at a 60s cadence, reaching STUCK honestly costs over two minutes."""
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", lambda *a, **k: None)
    stuck = _pending_state()
    before = stuck.queued_at
    _seed(_client(_store(), _RecordingMockNet(), _RecordingMesh(), {"AA:02": stuck}))

    assert before is not None
    assert stuck.queued_at is not None
    assert before - stuck.queued_at >= 2 * POLL, "the episode was not aged past the STUCK threshold"


def test_the_backdating_cannot_be_asked_for_below_the_threshold() -> None:
    """A caller who asked for a stuck node and got a merely-pending one would
    have a fixture that silently tests the wrong state."""
    response = _client(_store(), _RecordingMockNet(), _RecordingMesh(), {}).post(
        "/api/v1/dev/sync/seed-divergence", json={"stuckPollIntervals": 1.5}
    )
    assert response.status_code == 422


def test_a_settling_poll_runs_after_the_writes(monkeypatch) -> None:
    """Without it the caller reads a pre-poll snapshot and sees the shapes only
    on a later request — which reads as flakiness, not as a missing step.

    Asserted as an ordering rather than a poll count: the staging half of the
    sequence polls until the silenced node is agreed offline, so its length is
    a property of connectivity's failure threshold and not of this invariant.
    A count here would fail the next time that threshold moves, and would say
    nothing about whether a poll actually followed the writes.
    """
    mesh = _RecordingMesh()
    monkeypatch.setattr(
        "src.api.routers.dev_sync_routes.set_single_property",
        lambda *a, **k: mesh.events.append("write"),
    )
    _seed(_client(_store(), _RecordingMockNet(), mesh, {}))

    assert "write" in mesh.events, "the fixture never wrote anything"
    assert mesh.events[-1] == "poll", "expected a settling poll after the last write"
    assert mesh.events[0] == "poll", "expected the staging polls before the writes"


def test_a_node_that_does_not_report_the_property_is_not_used(monkeypatch) -> None:
    """A fleet's first nodes do not all report the property.

    Seeding on one that does not run ``pwr`` produces a row that says
    ``pending`` with `reported` and `undoValue` null — the status the caller
    asked for and none of the state it was staged to show, which is worse than
    no fixture because it passes a shallow assertion.
    """
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", lambda *a, **k: None)
    store = _store(count=4)
    fleet = {"AA:02": _FakeNode(), "AA:03": _FakeNode(), "AA:04": _FakeNode()}  # node-001 reports no pwr
    data = _seed(_client(store, _RecordingMockNet(), _RecordingMesh(), {}, nodes=fleet))

    assert [n["nodeId"] for n in data["nodes"]] == ["node-002", "node-003", "node-004"]


def test_the_write_differs_from_what_the_device_already_reports(monkeypatch) -> None:
    """Re-seeding must stage a real divergence, not a no-op.

    Writing a value the node is already running converges on the ACK and stages
    nothing — which is exactly what happened the second time the fixture was
    called, because its own teardown had left the fleet at the value the next
    seed then asked for.
    """
    written: list[Any] = []
    monkeypatch.setattr(
        "src.api.routers.dev_sync_routes.set_single_property",
        lambda _s, _m, _wp, _fs, _p, value, **_kw: written.append(value),
    )
    already_at_two = {f"AA:{n:02d}": _FakeNode(value=5.0) for n in (1, 2, 3)}
    _seed(_client(_store(), _RecordingMockNet(), _RecordingMesh(), {}, nodes=already_at_two), {"value": 5})

    assert written, "nothing was written"
    assert all(v != 5 for v in written), "seeded the value the devices were already running"


def test_a_caller_can_name_the_nodes_it_wants_staged(monkeypatch) -> None:
    """The default picks whatever is reporting, which is not stable across a
    cold start — a node that has not answered a poll yet is not a candidate. A
    test that will assert against a named node needs to choose it."""
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", lambda *a, **k: None)
    data = _seed(
        _client(_store(count=5), _RecordingMockNet(), _RecordingMesh(), {}),
        {"nodeIds": ["node-005", "node-003", "node-001"]},
    )

    assert [(n["shape"], n["nodeId"]) for n in data["nodes"]] == [
        ("pending", "node-005"),
        ("stuck", "node-003"),
        ("offline_queued", "node-001"),
    ]


def test_a_named_node_that_does_not_exist_is_reported(monkeypatch) -> None:
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", lambda *a, **k: None)
    response = _client(_store(), _RecordingMockNet(), _RecordingMesh(), {}).post(
        "/api/v1/dev/sync/seed-divergence",
        json={"nodeIds": ["node-001", "WP-GHOST", "node-003"]},
    )
    assert response.status_code == 404
    assert "WP-GHOST" in response.text


def test_clearing_advertises_so_an_offline_node_can_register_again(monkeypatch) -> None:
    """A node that was taken offline is not in the poll set until it hears an
    advertisement and registers. Polling alone leaves it offline forever, and
    the next run inherits a node it did not stage."""
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", lambda *a, **k: None)
    mesh = _RecordingMesh()
    client = _client(_store(), _RecordingMockNet(), mesh, {})

    assert client.post("/api/v1/dev/sync/clear-divergence").status_code == 200
    assert "advertise" in mesh.events
    assert mesh.events.index("advertise") < len(mesh.events) - 1, "advertised after the last poll"


def test_too_small_a_fleet_is_refused_rather_than_partly_seeded(monkeypatch) -> None:
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", lambda *a, **k: None)
    response = _client(_store(count=2), _RecordingMockNet(), _RecordingMesh(), {}).post(
        "/api/v1/dev/sync/seed-divergence", json={}
    )
    assert response.status_code == 409
    assert "found 2" in response.text


def test_clearing_releases_the_freeze_and_brings_the_node_back(monkeypatch) -> None:
    monkeypatch.setattr("src.api.routers.dev_sync_routes.set_single_property", lambda *a, **k: None)
    mocknet = _RecordingMockNet()
    client = _client(_store(), mocknet, _RecordingMesh(), {})

    response = client.post("/api/v1/dev/sync/clear-divergence")
    assert response.status_code == 200, response.text
    assert sorted(mocknet.calls) == [
        ("AA:01", "restore_writes"),
        ("AA:01", "set_online"),
        ("AA:02", "restore_writes"),
        ("AA:02", "set_online"),
        ("AA:03", "restore_writes"),
        ("AA:03", "set_online"),
    ]
