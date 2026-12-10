# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the network rename routes.

``POST /meshes/{radio}/network/rename`` starts a rename as a NETWORK_RENAME command, ``GET
/meshes/{radio}/network/rename`` and ``/meshes/{radio}/network/rename/devices`` follow it, and ``POST
/meshes/{radio}/network/rename/cancel`` cancels it. These run the real rename service and
CommandService over a fake mesh and radio, so they check the HTTP contract
and the wiring between them: who may call, the confirmation, the name rule,
the radio the path names, the status codes and problem types, and that the
command follows the rename.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional, cast
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from fastapi import APIRouter, FastAPI, Request
from httpx import ASGITransport, AsyncClient

from src.api.dependencies import (
    get_command_service,
    get_current_user,
    get_meshes,
    get_network_rename,
    get_network_switch,
    get_wisun_network_sources,
    get_wisun_operations,
)
from src.core.devices.use_cases.commands.command_ring_status_port import CommandRingStatusPort
from src.core.devices.use_cases.commands.command_service import CommandService
from src.core.devices.use_cases.commands.handlers.network_rename_handler import NetworkRenameHandler
from src.core.gateway.exceptions import WisunPreconditionError, WsbrdBusyError
from src.core.gateway.ports import RadioInspection, WsbrdConfigRead
from src.core.gateway.use_cases.queries.get_wisun_network import WisunNetworkSources
from src.core.gateway.use_cases.schemas.gateway_schemas import WisunOperationView
from src.core.gateway.use_cases.services.network_rename import NetworkRename
from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
from src.core.observability.use_cases.command_ring import CommandRing
from src.core.observability.use_cases.device_event_ring import DeviceEventRing
from src.core.observability.use_cases.event_kind import CommandKind, CommandStatus
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers
from src.mesh.border_router.radios import Mesh as RadioMesh

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable

    from src.core.gateway.ports import WsbrdConfigWriterPort

pytestmark = pytest.mark.unit

ADMIN = {"username": "admin", "is_admin": True}
VIEWER = {"username": "viewer", "role": "viewer"}
OPERATOR = {"username": "operator", "role": "operator"}

RENAME = "/api/v1/gateway/meshes/subghz/network/rename"


class _Node:
    def __init__(self, mac: str, *, online: bool = True) -> None:
        self.mac = mac
        self.online = online
        self.last_response_time: Optional[float] = None


class _Mesh:
    def __init__(self, nodes: list[_Node]) -> None:
        self.nodes = {n.mac: n for n in nodes}
        self.calls: list[tuple[str, str]] = []

    def get_discovered_nodes(self) -> list[_Node]:
        return list(self.nodes.values())

    def get_node(self, device_id: str) -> Optional[_Node]:
        return self.nodes.get(device_id)

    async def send_command_in_poll_slot(self, device_id: str, command: str) -> str:
        self.calls.append((device_id, command))
        await asyncio.sleep(0)
        return f'Network name set to "{command.split()[2]}" (saved to NVM3, reboot to apply)\r\n'


@dataclass(frozen=True)
class _Running:
    network_name: Optional[str] = "Lab-Net-3"
    size: Optional[str] = "MEDIUM"


class _Radio:
    def __init__(self) -> None:
        self.status = "running"

    async def inspect(self) -> RadioInspection:
        return RadioInspection(status=self.status, restarting=False, restart_count=0, started_at=None, exit_code=0)


class _Files:
    def read_config(self) -> WsbrdConfigRead:
        return WsbrdConfigRead(status="ok", text="network_name = Lab-Net-3\nsize = MEDIUM\n")

    def read_br_info(self) -> Optional[str]:
        return "network_name = Lab\\x2dNet\\x2d3\n"


class _Writer:
    def folders_not_writable(self) -> list[str]:
        return []


class _Records:
    def __init__(self) -> None:
        self.record: Optional[dict[str, Any]] = None

    def load(self) -> Optional[dict[str, Any]]:
        return self.record

    def save(self, record: dict[str, Any]) -> None:
        self.record = record


class _Spawner:
    def __init__(self) -> None:
        self.tasks: list[asyncio.Task[Any]] = []

    def spawn(self, coro: Awaitable[Any], *, name: str) -> asyncio.Task[Any]:
        task = asyncio.ensure_future(coro)
        task.set_name(name)
        self.tasks.append(task)
        return task

    async def settle(self) -> None:
        while pending := [t for t in self.tasks if not t.done()]:
            await asyncio.wait(pending, timeout=5)


class _Operations:
    def current(self) -> None:
        return None


class _Switch:
    """Stands in for NetworkSwitch: answers with an operation, or raises, and records calls."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.raises: Optional[Exception] = None

    async def check_while_stopped(self, new_name: str) -> str:
        self.calls.append(f"check {new_name}")
        if self.raises is not None:
            raise self.raises
        return "Lab-Net-3"

    def launch_while_stopped(self, job_id: str, old_name: str, new_name: str) -> None:
        del job_id
        self.calls.append(f"launch {old_name} to {new_name}")

    async def start_rename_switch(self, new_name: str) -> WisunOperationView:
        return self._started("rename_switch", new_name)

    async def use_saved_name_and_start(self, name: str) -> WisunOperationView:
        return self._started("use_saved_name", name)

    async def restore_stored_name_and_start(self, name: str) -> WisunOperationView:
        return self._started("restore_stored_name", name)

    def _started(self, kind: Any, name: str) -> WisunOperationView:
        self.calls.append(name if kind == "rename_switch" else f"{kind} {name}")
        if self.raises is not None:
            raise self.raises
        from datetime import UTC, datetime

        return WisunOperationView(
            id="op-9",
            kind=kind,
            name=name,
            step="stop",
            steps=[],
            progress=0,
            started_at=datetime(2026, 10, 7, 9, 0, tzinfo=UTC),
            finished_at=None,
            result=None,
            tone=None,
            headline=None,
            detail=None,
            error=None,
        )


def _radio_mesh(radio: str, technology: str) -> RadioMesh:
    border_router = MagicMock()
    border_router.capabilities.technology = technology
    return RadioMesh(radio, border_router)  # type: ignore[arg-type]


class _Rig:
    def __init__(self, nodes: list[_Node]) -> None:
        #: The gateway's meshes: one Wi-SUN mesh, on the sub-GHz radio.
        self.meshes: tuple[RadioMesh, ...] = (_radio_mesh("subghz", "wisun"),)
        self.gate = WsbrdGate()
        self.mesh = _Mesh(nodes)
        self.radio = _Radio()
        self.records = _Records()
        self.spawner = _Spawner()
        self.switch = _Switch()
        self.rename = self.build_rename()
        self.rename.attach_switch(self.switch)
        self.ring = CommandRing(capacity=50)
        self.commands = CommandService(
            handlers={
                CommandKind.NETWORK_RENAME: NetworkRenameHandler(
                    service=self.rename, status_port=CommandRingStatusPort(self.ring)
                )
            },
            command_ring=self.ring,
            device_event_ring=DeviceEventRing(capacity=200),
        )

    def build_rename(self) -> NetworkRename:
        async def read_running() -> _Running:
            return _Running()

        return NetworkRename(
            gate=self.gate,
            mesh=self.mesh,
            describe=lambda mac: (f"R-{mac}", "env_sensor"),
            radio=self.radio,
            read_running=read_running,
            writer=cast("WsbrdConfigWriterPort", _Writer()),
            records=self.records,
            spawner=self.spawner,
        )

    def app(self, user: Optional[dict[str, Any]]) -> FastAPI:
        from src.api.routers.gateway_wisun_routes import router as gateway_wisun_router

        app = FastAPI()
        app.add_exception_handler(ApiError, api_error_handler)
        register_domain_exception_handlers(app)
        gateway = APIRouter(prefix="/api/v1/gateway")
        gateway.include_router(gateway_wisun_router)
        app.include_router(gateway)

        @app.middleware("http")
        async def _signed_in(request: Request, call_next: Any) -> Any:
            request.state.user = user
            return await call_next(request)

        async def read_running() -> _Running:
            return _Running()

        sources = WisunNetworkSources(files=_Files(), radio=self.radio, read_running=read_running)
        app.dependency_overrides[get_wisun_network_sources] = lambda: sources
        app.dependency_overrides[get_wisun_operations] = _Operations
        app.dependency_overrides[get_network_rename] = lambda: self.rename
        app.dependency_overrides[get_network_switch] = lambda: self.switch
        app.dependency_overrides[get_command_service] = lambda: self.commands
        app.dependency_overrides[get_meshes] = lambda: self.meshes
        if user is not None:
            app.dependency_overrides[get_current_user] = lambda: user
        return app

    def command(self, job_id: str) -> Any:
        command = self.commands.get_command(UUID(job_id))
        assert command is not None
        return command


@pytest.fixture
def rig() -> _Rig:
    return _Rig([_Node("aa"), _Node("bb"), _Node("cc", online=False)])


@pytest.fixture
async def admin(rig: _Rig) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=rig.app(ADMIN)), base_url="http://test") as client:
        yield client


async def _start(client: AsyncClient, name: str = "Lab-Net-4") -> Any:
    return await client.post(RENAME, json={"newName": name, "confirm": True})


async def test_before_any_rename_it_says_what_one_would_take(admin: AsyncClient) -> None:
    response = await admin.get(RENAME)
    assert response.status_code == 200
    assert response.json()["data"] == {"job": None, "connectedDevices": 2, "estimate": "about 1 to 2 minutes"}


async def test_starts_a_rename_as_a_command_and_answers_202(rig: _Rig, admin: AsyncClient) -> None:
    response = await _start(admin)
    assert response.status_code == 202
    job = response.json()["data"]["job"]
    assert (job["oldName"], job["newName"], job["state"], job["active"]) == ("Lab-Net-3", "Lab-Net-4", "pushing", True)

    command = rig.command(job["id"])
    assert command.kind == CommandKind.NETWORK_RENAME
    assert command.target_set == ("aa", "bb")
    assert command.parameters == {"new_name": "Lab-Net-4", "old_name": "Lab-Net-3"}
    assert command.source_actor == "admin"
    assert command.status == CommandStatus.IN_PROGRESS

    await rig.spawner.settle()
    data = (await admin.get(RENAME)).json()["data"]
    assert data["job"]["state"] == "ready_to_switch"
    assert data["job"]["counts"]["confirmed"] == 2
    assert [d["label"] for d in data["job"]["missedDevices"]] == ["R-cc"]
    assert sorted(rig.mesh.calls) == [("aa", "wisun name Lab-Net-4"), ("bb", "wisun name Lab-Net-4")]


async def test_lists_every_device_in_the_rename(rig: _Rig, admin: AsyncClient) -> None:
    assert (await admin.get(f"{RENAME}/devices")).json()["data"] == []
    await _start(admin)
    await rig.spawner.settle()
    devices = (await admin.get(f"{RENAME}/devices")).json()["data"]
    assert [(d["id"], d["result"], d["typeLabel"]) for d in devices] == [
        ("aa", "confirmed", "Environmental sensor"),
        ("bb", "confirmed", "Environmental sensor"),
        ("cc", "offline", "Environmental sensor"),
    ]


async def test_a_second_rename_is_409_operation_in_progress(rig: _Rig, admin: AsyncClient) -> None:
    await _start(admin)
    await rig.spawner.settle()
    response = await _start(admin, "Lab-Net-5")
    assert response.status_code == 409
    assert response.json()["type"] == "urn:problem-type:operation-in-progress"
    assert "network rename" in response.json()["detail"]


async def test_a_failed_check_is_409_with_the_operators_text(rig: _Rig, admin: AsyncClient) -> None:
    rig.radio.status = "exited"
    response = await _start(admin)
    assert response.status_code == 409
    assert response.json()["type"] == "urn:problem-type:wisun-precondition-failed"
    assert response.json()["detail"].startswith("The mesh radio is not running")
    assert not rig.gate.is_held()
    assert rig.ring.get_recent(limit=10) == []


async def test_without_confirm_it_is_400_and_nothing_starts(rig: _Rig, admin: AsyncClient) -> None:
    response = await admin.post(RENAME, json={"newName": "Lab-Net-4", "confirm": False})
    assert response.status_code == 400
    assert response.json()["type"] == "urn:problem-type:confirmation-required"
    assert rig.rename.status().job is None


@pytest.mark.parametrize("name", ["My Net", "", "UNCONFIGURED", "x" * 33, "WP/Net", "Ünï"])
async def test_a_name_outside_the_rule_is_422(rig: _Rig, admin: AsyncClient, name: str) -> None:
    response = await _start(admin, name)
    assert response.status_code == 422
    assert rig.rename.status().job is None


async def test_an_operator_can_start_and_cancel_a_rename(rig: _Rig) -> None:
    # Renaming the network is operator work; size and the radio stay owner.
    async with AsyncClient(transport=ASGITransport(app=rig.app(OPERATOR)), base_url="http://test") as operator:
        assert (await _start(operator)).status_code == 202
        await rig.spawner.settle()
        assert (await operator.post(f"{RENAME}/cancel", json={"confirm": True})).status_code == 202


async def test_a_viewer_can_follow_but_not_start_or_cancel(rig: _Rig) -> None:
    async with AsyncClient(transport=ASGITransport(app=rig.app(VIEWER)), base_url="http://test") as viewer:
        assert (await viewer.get(RENAME)).status_code == 200
        assert (await _start(viewer)).status_code == 403
        assert (await viewer.post(f"{RENAME}/cancel", json={"confirm": True})).status_code == 403
    assert rig.rename.status().job is None


async def test_cancel_sends_the_old_name_back_and_cancels_the_command(rig: _Rig, admin: AsyncClient) -> None:
    job_id = (await _start(admin)).json()["data"]["job"]["id"]
    await rig.spawner.settle()

    response = await admin.post(f"{RENAME}/cancel", json={"confirm": True})
    assert response.status_code == 202
    assert response.json()["data"]["job"]["state"] == "cancelling"
    assert rig.command(job_id).status == CommandStatus.CANCELLED

    await rig.spawner.settle()
    job = (await admin.get(RENAME)).json()["data"]["job"]
    assert (job["state"], job["active"], job["tone"], job["headline"]) == (
        "cancelled",
        False,
        "success",
        "Rename cancelled",
    )
    assert ("aa", "wisun name Lab-Net-3") in rig.mesh.calls
    assert not rig.gate.is_held()


async def test_cancel_needs_confirm(rig: _Rig, admin: AsyncClient) -> None:
    await _start(admin)
    await rig.spawner.settle()
    response = await admin.post(f"{RENAME}/cancel", json={"confirm": False})
    assert response.status_code == 400
    assert rig.rename.is_active()


async def test_cancel_with_nothing_running_is_409(admin: AsyncClient) -> None:
    response = await admin.post(f"{RENAME}/cancel", json={"confirm": True})
    assert response.status_code == 409
    assert response.json()["type"] == "urn:problem-type:wisun-precondition-failed"
    assert response.json()["detail"] == "There is no network rename to cancel."


async def test_cancel_reaches_a_rename_restored_after_a_restart() -> None:
    before = _Rig([_Node("aa"), _Node("bb"), _Node("cc", online=False)])
    async with AsyncClient(transport=ASGITransport(app=before.app(ADMIN)), base_url="http://test") as client:
        await _start(client)
        await before.spawner.settle()
    await before.rename.stop()

    # gateway-server restarts: the command ring starts empty, the record is kept.
    after = _Rig([_Node("aa"), _Node("bb"), _Node("cc", online=False)])
    after.records.record = before.records.record
    await after.rename.restore()
    async with AsyncClient(transport=ASGITransport(app=after.app(ADMIN)), base_url="http://test") as client:
        response = await client.post(f"{RENAME}/cancel", json={"confirm": True})
        assert response.status_code == 202
        await after.spawner.settle()
        assert (await client.get(RENAME)).json()["data"]["job"]["state"] == "cancelled"
    assert sorted(after.mesh.calls) == [("aa", "wisun name Lab-Net-3"), ("bb", "wisun name Lab-Net-3")]


async def test_the_card_offers_no_buttons_while_a_rename_runs(rig: _Rig, admin: AsyncClient) -> None:
    await _start(admin)
    await rig.spawner.settle()
    rig.radio.status = "exited"
    notice = (await admin.get("/api/v1/gateway/meshes/subghz/network")).json()["data"]["notice"]
    assert notice["verdict"] == "radio_stopped"
    assert notice["actions"] == []


# ── The switch ───────────────────────────────────────────────────────────

SWITCH = "/api/v1/gateway/meshes/subghz/network/rename/switch"


async def test_switch_starts_and_answers_202_with_the_operation(rig: _Rig, admin: AsyncClient) -> None:
    response = await admin.post(SWITCH, json={"newName": "Lab-Net-4", "confirm": True})
    assert response.status_code == 202
    operation = response.json()["data"]["operation"]
    assert (operation["id"], operation["kind"], operation["name"]) == ("op-9", "rename_switch", "Lab-Net-4")
    assert rig.switch.calls == ["Lab-Net-4"]


async def test_switch_needs_confirm(rig: _Rig, admin: AsyncClient) -> None:
    response = await admin.post(SWITCH, json={"newName": "Lab-Net-4", "confirm": False})
    assert response.status_code == 400
    assert response.json()["type"] == "urn:problem-type:confirmation-required"
    assert rig.switch.calls == []


async def test_a_viewer_cannot_switch(rig: _Rig) -> None:
    async with AsyncClient(transport=ASGITransport(app=rig.app(VIEWER)), base_url="http://test") as client:
        response = await client.post(SWITCH, json={"newName": "Lab-Net-4", "confirm": True})
    assert response.status_code == 403
    assert rig.switch.calls == []


async def test_switch_refused_is_409_with_the_operators_text(rig: _Rig, admin: AsyncClient) -> None:
    rig.switch.raises = WisunPreconditionError("There is no rename to Lab-Net-4 waiting to switch.")
    response = await admin.post(SWITCH, json={"newName": "Lab-Net-4", "confirm": True})
    assert response.status_code == 409
    body = response.json()
    assert body["type"] == "urn:problem-type:wisun-precondition-failed"
    assert body["detail"] == "There is no rename to Lab-Net-4 waiting to switch."


async def test_switch_to_a_name_outside_the_rule_is_422(rig: _Rig, admin: AsyncClient) -> None:
    response = await admin.post(SWITCH, json={"newName": "Lab Net 4", "confirm": True})
    assert response.status_code == 422
    assert rig.switch.calls == []


# ── A rename while the radio is stopped ──────────────────────────────────


async def test_a_rename_while_stopped_sends_nothing_and_starts_switching(rig: _Rig, admin: AsyncClient) -> None:
    response = await admin.post(RENAME, json={"newName": "Lab-Net-4", "confirm": True, "whileStopped": True})
    assert response.status_code == 202
    job = response.json()["data"]["job"]
    assert (job["oldName"], job["state"], job["counts"]["devices"]) == ("Lab-Net-3", "switching", 0)
    assert rig.switch.calls == ["check Lab-Net-4", "launch Lab-Net-3 to Lab-Net-4"]
    assert rig.command(job["id"]).target_set == ()
    assert rig.mesh.calls == []


async def test_a_rename_while_stopped_that_is_refused_is_409(rig: _Rig, admin: AsyncClient) -> None:
    rig.switch.raises = WisunPreconditionError("The mesh radio is running now, so the rename sends the new name first.")
    response = await admin.post(RENAME, json={"newName": "Lab-Net-4", "confirm": True, "whileStopped": True})
    assert response.status_code == 409
    assert response.json()["detail"] == "The mesh radio is running now, so the rename sends the new name first."
    assert (await admin.get(RENAME)).json()["data"]["job"] is None


# ── Recovery of a radio that cannot start ────────────────────────────────

RECOVERIES = [
    ("/api/v1/gateway/meshes/subghz/network/start-with-saved-name", "use_saved_name"),
    ("/api/v1/gateway/meshes/subghz/network/start-with-stored-name", "restore_stored_name"),
]


@pytest.mark.parametrize(("path", "kind"), RECOVERIES)
async def test_a_recovery_starts_and_answers_202(rig: _Rig, admin: AsyncClient, path: str, kind: str) -> None:
    response = await admin.post(path, json={"name": "Lab Net 3", "confirm": True})
    assert response.status_code == 202
    operation = response.json()["data"]["operation"]
    assert (operation["kind"], operation["name"]) == (kind, "Lab Net 3")
    assert rig.switch.calls == [f"{kind} Lab Net 3"], "a stored name is taken as shown, whatever its characters"


@pytest.mark.parametrize(("path", "kind"), RECOVERIES)
async def test_a_recovery_needs_confirm(rig: _Rig, admin: AsyncClient, path: str, kind: str) -> None:
    del kind
    response = await admin.post(path, json={"name": "Lab-Net-5", "confirm": False})
    assert response.status_code == 400
    assert rig.switch.calls == []


@pytest.mark.parametrize(("path", "kind"), RECOVERIES)
async def test_a_recovery_is_admin_only(rig: _Rig, path: str, kind: str) -> None:
    del kind
    async with AsyncClient(transport=ASGITransport(app=rig.app(VIEWER)), base_url="http://test") as client:
        response = await client.post(path, json={"name": "Lab-Net-5", "confirm": True})
    assert response.status_code == 403
    assert rig.switch.calls == []


@pytest.mark.parametrize(("path", "kind"), RECOVERIES)
async def test_a_recovery_refused_or_busy_is_409(rig: _Rig, admin: AsyncClient, path: str, kind: str) -> None:
    del kind
    rig.switch.raises = WisunPreconditionError("The saved network name is no longer Lab-Net-5.")
    refused = await admin.post(path, json={"name": "Lab-Net-5", "confirm": True})
    assert refused.status_code == 409
    assert refused.json()["type"] == "urn:problem-type:wisun-precondition-failed"
    assert refused.json()["detail"] == "The saved network name is no longer Lab-Net-5."

    rig.switch.raises = WsbrdBusyError("a network rename")
    busy = await admin.post(path, json={"name": "Lab-Net-5", "confirm": True})
    assert busy.status_code == 409
    assert busy.json()["type"] == "urn:problem-type:operation-in-progress"


# ── The radio the path names ──────────────────────────────────────────────

_ROUTES = [
    ("GET", "/api/v1/gateway/meshes/{radio}/network/rename", None),
    ("GET", "/api/v1/gateway/meshes/{radio}/network/rename/devices", None),
    ("POST", "/api/v1/gateway/meshes/{radio}/network/rename", {"newName": "Lab-Net-4", "confirm": True}),
    ("POST", "/api/v1/gateway/meshes/{radio}/network/rename/switch", {"newName": "Lab-Net-4", "confirm": True}),
    ("POST", "/api/v1/gateway/meshes/{radio}/network/rename/cancel", {"confirm": True}),
    ("POST", "/api/v1/gateway/meshes/{radio}/network/start-with-saved-name", {"name": "Lab-Net-5", "confirm": True}),
    ("POST", "/api/v1/gateway/meshes/{radio}/network/start-with-stored-name", {"name": "Lab-Net-5", "confirm": True}),
]


def _nothing_started(rig: _Rig) -> None:
    assert rig.mesh.calls == []
    assert rig.switch.calls == []
    assert rig.records.record is None


@pytest.mark.parametrize(("method", "path", "body"), _ROUTES)
async def test_a_radio_running_no_mesh_is_404(
    rig: _Rig, admin: AsyncClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    response = await admin.request(method, path.format(radio="2p4ghz"), json=body)
    await rig.spawner.settle()
    assert response.status_code == 404
    assert response.json()["type"] == "urn:problem-type:mesh-not-found"
    _nothing_started(rig)


@pytest.mark.parametrize(("method", "path", "body"), _ROUTES)
async def test_a_thread_radio_is_409_unsupported(
    rig: _Rig, admin: AsyncClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    rig.meshes = (*rig.meshes, _radio_mesh("2p4ghz", "thread"))
    response = await admin.request(method, path.format(radio="2p4ghz"), json=body)
    await rig.spawner.settle()
    assert response.status_code == 409
    assert response.json()["type"] == "urn:problem-type:mesh-operation-unsupported"
    _nothing_started(rig)


@pytest.mark.parametrize(("method", "path", "body"), [r for r in _ROUTES if r[0] == "POST"])
async def test_the_role_is_checked_before_the_radio(rig: _Rig, method: str, path: str, body: dict[str, Any]) -> None:
    """A viewer is refused a write with 403 whatever radio the path names, never told 404 first."""
    async with AsyncClient(transport=ASGITransport(app=rig.app(VIEWER)), base_url="http://test") as client:
        response = await client.request(method, path.format(radio="x"), json=body)
    assert response.status_code == 403
    _nothing_started(rig)
