# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The ``/api/v1/zigbee`` routes against a fake Zigbee2MQTT: what they serve, send and never show.

No network: the bridge's transport is ``FakeBroker``'s, which answers as
Zigbee2MQTT's bridge API does. The routes are served over ASGI on the test's
own event loop, signed in with a role, so the real role checks decide.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from src.core.auth.roles import Role
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers
from src.packs.zigbee.bridge import ZigbeeBridge
from src.packs.zigbee.registration import zigbee_registration
from tests._signed_in import sign_in
from tests.unit.packs.zigbee.fake_broker import (
    BROKER_PASSWORD,
    COORDINATOR_IEEE,
    NETWORK_KEY,
    SENSOR,
    FakeBroker,
)

pytestmark = pytest.mark.unit

IEEE = SENSOR["ieee_address"]


def _bridge(broker: FakeBroker, **kwargs: Any) -> ZigbeeBridge:
    options: dict[str, Any] = {"settle_s": 0.5, "request_timeout_s": 0.5, "base_topic": broker.base, **kwargs}
    return ZigbeeBridge(url=lambda: "mqtt://127.0.0.1:1883", transport_factory=broker.factory, **options)


def _app(bridge: ZigbeeBridge, *, role: Role = Role.OWNER) -> FastAPI:
    app = sign_in(FastAPI(), role)
    app.add_exception_handler(ApiError, api_error_handler)
    register_domain_exception_handlers(app)
    for router in zigbee_registration(bridge).routers:
        app.include_router(router)
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw")


# ── Reads ────────────────────────────────────────────────────────────────


async def test_the_device_list_maps_zigbee2mqtts_devices_and_their_latest_reports() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        await client.get("/api/v1/zigbee/network")  # opens the session
        broker.send(
            "zigbee2mqtt/motion_hall",
            {"occupancy": False, "battery": 87, "linkquality": 120, "last_seen": "2026-01-02T15:40:00Z"},
        )
        await asyncio.sleep(0)
        response = await client.get("/api/v1/zigbee/devices")
    await bridge.close()

    assert response.status_code == 200
    assert response.json()["data"]["devices"] == [
        {
            "ieeeAddress": IEEE,
            "friendlyName": "motion_hall",
            "type": "EndDevice",
            "model": "EX-PIR1",
            "vendor": "Example Devices",
            "description": "Motion sensor",
            "supported": True,
            "powerSource": "Battery",
            "battery": 87.0,
            "linkQuality": 120,
            "lastSeen": "2026-01-02T15:40:00Z",
            "availability": "online",
            "interviewState": "SUCCESSFUL",
            "disabled": False,
        }
    ]


async def test_a_device_without_a_report_has_no_battery_or_last_seen() -> None:
    bridge = _bridge(FakeBroker())
    async with _client(_app(bridge)) as client:
        device = (await client.get("/api/v1/zigbee/devices")).json()["data"]["devices"][0]
    await bridge.close()
    assert device["battery"] is None
    assert device["linkQuality"] is None
    assert device["lastSeen"] is None


async def test_last_seen_in_epoch_milliseconds_is_read() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        await client.get("/api/v1/zigbee/devices")
        broker.send("zigbee2mqtt/motion_hall", {"last_seen": 1767368400000})
        await asyncio.sleep(0)
        device = (await client.get("/api/v1/zigbee/devices")).json()["data"]["devices"][0]
    await bridge.close()
    assert device["lastSeen"] == "2026-01-02T15:40:00Z"


async def test_device_detail_carries_its_raw_state_and_exposes() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        await client.get("/api/v1/zigbee/devices")
        broker.send("zigbee2mqtt/motion_hall", {"occupancy": True, "battery": 87, "tamper": False})
        broker.send("zigbee2mqtt/motion_hall/set", {"occupancy": False})  # a command, not a report
        await asyncio.sleep(0)
        detail = (await client.get(f"/api/v1/zigbee/devices/{IEEE}")).json()["data"]
        missing = await client.get("/api/v1/zigbee/devices/0x0000000000000009")
        malformed = await client.get("/api/v1/zigbee/devices/motion_hall")
    await bridge.close()

    assert detail["state"] == {"occupancy": True, "battery": 87, "tamper": False}
    assert detail["exposes"] == [{"type": "binary", "name": "occupancy", "property": "occupancy"}]
    assert missing.status_code == 404
    assert missing.json()["type"] == "urn:problem-type:zigbee-device-not-found"
    assert malformed.status_code == 422


async def test_the_coordinator_is_not_a_listed_device() -> None:
    bridge = _bridge(FakeBroker())
    async with _client(_app(bridge)) as client:
        devices = (await client.get("/api/v1/zigbee/devices")).json()["data"]["devices"]
        coordinator = await client.get(f"/api/v1/zigbee/devices/{COORDINATOR_IEEE}")
    await bridge.close()
    assert [d["ieeeAddress"] for d in devices] == [IEEE]
    assert coordinator.status_code == 404


async def test_the_network_reads_bridge_info_and_state() -> None:
    bridge = _bridge(FakeBroker())
    async with _client(_app(bridge)) as client:
        network = (await client.get("/api/v1/zigbee/network")).json()["data"]
    await bridge.close()
    assert network["online"] is True
    assert network["version"] == "2.0.0"
    assert network["commit"] == "abc1234"
    assert network["channel"] == 25
    assert network["panId"] == 6754
    assert network["extendedPanId"] == "0xdddddddddddddddd"
    assert network["coordinatorType"] == "EmberZNet"
    assert network["coordinatorFirmware"] == "8.0.2 [GA]"
    assert network["permitJoin"] is False
    assert network["permitJoinEndsAt"] is None


async def test_an_open_network_says_when_joining_closes() -> None:
    broker = FakeBroker()
    broker.retained["zigbee2mqtt/bridge/info"] = {
        **broker.retained["zigbee2mqtt/bridge/info"],
        "permit_join": True,
        "permit_join_end": 1767368400000,
    }
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        network = (await client.get("/api/v1/zigbee/network")).json()["data"]
    await bridge.close()
    assert network["permitJoin"] is True
    assert network["permitJoinEndsAt"] == "2026-01-02T15:40:00Z"


async def test_a_bare_offline_state_reads_offline() -> None:
    broker = FakeBroker()
    broker.retained["zigbee2mqtt/bridge/state"] = b"offline"  # an older Zigbee2MQTT's bare word
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        network = (await client.get("/api/v1/zigbee/network")).json()["data"]
    await bridge.close()
    assert network["online"] is False


# ── The network key ──────────────────────────────────────────────────────


async def test_the_network_key_is_in_no_response() -> None:
    """bridge/info carries the key (and the broker password) in its config and here in the coordinator's
    meta; a device report carries it too. None of it reaches any route's answer."""
    broker = FakeBroker()
    bridge = _bridge(broker)
    secrets = (json.dumps(NETWORK_KEY), json.dumps(NETWORK_KEY, separators=(",", ":")), BROKER_PASSWORD, "network_key")
    async with _client(_app(bridge)) as client:
        await client.get("/api/v1/zigbee/devices")
        broker.send("zigbee2mqtt/motion_hall", {"battery": 50, "network_key": NETWORK_KEY})
        await asyncio.sleep(0)
        bodies = [
            (await client.get(path)).text
            for path in ("/api/v1/zigbee/network", "/api/v1/zigbee/devices", f"/api/v1/zigbee/devices/{IEEE}")
        ]
        bodies.append((await client.post("/api/v1/zigbee/permit-join")).text)
    await bridge.close()

    for body in bodies:
        for secret in secrets:
            assert secret not in body
    assert "8.0.2 [GA]" in bodies[0]  # the coordinator's meta still passes, less the key


async def test_a_code_typed_on_a_keypad_is_in_no_response() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        await client.get("/api/v1/zigbee/devices")
        broker.send("zigbee2mqtt/motion_hall", {"action": "arm_all_zones", "action_code": "135790"})
        await asyncio.sleep(0)
        detail = await client.get(f"/api/v1/zigbee/devices/{IEEE}")
    await bridge.close()

    assert detail.json()["data"]["state"] == {"action": "arm_all_zones"}
    assert "135790" not in detail.text


#: A lock's report as Zigbee2MQTT publishes it: each user slot's status and PIN, plus the code
#: typed at its keypad and a converter's camelCase PIN. Made-up codes, distinct so each is findable.
LOCK_REPORT = {
    "state": "LOCK",
    "battery": 90,
    "users": {"1": {"status": "enabled", "pin_code": "246813"}, "2": {"status": "enabled", "pinCode": 975310}},
    "action": "keypad_unlock",
    "action_code": "864213",
}
LOCK_CODES = ("246813", "975310", "864213", "pin_code", "pinCode", "action_code")


@pytest.mark.parametrize("role", [Role.VIEWER, Role.OPERATOR, Role.OWNER])
async def test_no_route_gives_any_role_a_locks_pins(role: Role) -> None:
    """Every route's answer, for every role that may call it: no PIN or typed code, owners included,
    as no response carries a secret. The codes reach the bridge in a device report, a request's
    answer and the coordinator's meta, every way a value enters it."""
    broker = FakeBroker()
    info = broker.retained["zigbee2mqtt/bridge/info"]
    broker.retained["zigbee2mqtt/bridge/info"] = {
        **info,
        "coordinator": {**info["coordinator"], "meta": {**info["coordinator"]["meta"], "install_code": "864213"}},
    }
    broker.answers["device/rename"] = {"status": "ok", "data": {"from": "motion_hall", "to": "lock", **LOCK_REPORT}}
    bridge = _bridge(broker)
    async with _client(_app(bridge, role=role)) as client:
        await client.get("/api/v1/zigbee/devices")
        broker.send("zigbee2mqtt/motion_hall", LOCK_REPORT)
        await asyncio.sleep(0)
        responses = [
            await client.get(path)
            for path in ("/api/v1/zigbee/devices", f"/api/v1/zigbee/devices/{IEEE}", "/api/v1/zigbee/network")
        ]
        detail = responses[1].json()["data"]
        responses += [
            await client.post(path, json=body)
            for path, body in (
                ("/api/v1/zigbee/permit-join", None),
                (f"/api/v1/zigbee/devices/{IEEE}/rename", {"name": "lock"}),
                (f"/api/v1/zigbee/devices/{IEEE}/interview", None),
                (f"/api/v1/zigbee/devices/{IEEE}/reconfigure", None),
                (f"/api/v1/zigbee/devices/{IEEE}/remove", {"force": True}),
            )
        ]
    await bridge.close()

    assert [r.status_code for r in responses[:3]] == [200, 200, 200]
    assert {r.status_code for r in responses[3:]} == ({403} if role is Role.VIEWER else {200})
    for response in responses:
        for code in LOCK_CODES:
            assert code not in response.text, (response.request.url, code)
    assert detail["state"]["users"] == {"1": {"status": "enabled"}, "2": {"status": "enabled"}}
    assert detail["battery"] == 90.0


# ── Writes ───────────────────────────────────────────────────────────────


async def test_permit_join_opens_for_120_s_by_transaction() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        response = await client.post("/api/v1/zigbee/permit-join")
    await bridge.close()

    assert response.status_code == 200
    assert response.json()["data"]["seconds"] == 120
    assert response.json()["data"]["endsAt"]
    [(name, body)] = broker.requests
    assert name == "permit_join"
    assert body["time"] == 120
    assert body["transaction"]


async def test_a_response_to_another_transaction_is_not_the_answer() -> None:
    broker = FakeBroker()
    broker.silent.add("permit_join")
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        await client.get("/api/v1/zigbee/devices")

        async def answer_late() -> None:
            while not broker.requests:
                await asyncio.sleep(0.01)
            broker.send("zigbee2mqtt/bridge/response/permit_join", {"status": "ok", "transaction": "someone-else"})
            await asyncio.sleep(0.05)
            txn = broker.requests[0][1]["transaction"]
            broker.send("zigbee2mqtt/bridge/response/permit_join", {"status": "ok", "data": {}, "transaction": txn})

        responder = asyncio.create_task(answer_late())
        response = await client.post("/api/v1/zigbee/permit-join")
        await responder
    await bridge.close()
    assert response.status_code == 200


async def test_a_request_zigbee2mqtt_does_not_answer_is_504() -> None:
    broker = FakeBroker()
    broker.silent.add("device/interview")
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        response = await client.post(f"/api/v1/zigbee/devices/{IEEE}/interview")
    await bridge.close()
    assert response.status_code == 504
    assert response.json()["type"] == "urn:problem-type:zigbee-timeout"


async def test_a_request_zigbee2mqtt_refuses_is_502_with_its_words() -> None:
    broker = FakeBroker()
    broker.answers["device/remove"] = {
        "status": "error",
        "data": {},
        "error": "Device 'motion_hall' is not responding",
    }
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        response = await client.post(f"/api/v1/zigbee/devices/{IEEE}/remove", json={"force": False})
    await bridge.close()
    assert response.status_code == 502
    assert "not responding" in response.json()["detail"]


async def test_the_device_actions_send_zigbee2mqtts_requests() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        for path, body in (
            ("rename", {"name": "motion_porch"}),
            ("remove", {"force": True}),
            ("interview", None),
            ("reconfigure", None),
        ):
            response = await client.post(f"/api/v1/zigbee/devices/{IEEE}/{path}", json=body)
            assert response.status_code == 200, response.text
    await bridge.close()

    sent = {name: {k: v for k, v in body.items() if k != "transaction"} for name, body in broker.requests}
    assert sent == {
        "device/rename": {"from": "motion_hall", "to": "motion_porch", "homeassistant_rename": False},
        "device/remove": {"id": IEEE, "force": True, "block": False},
        "device/interview": {"id": IEEE},
        "device/configure": {"id": IEEE},
    }


async def test_a_rename_carries_the_devices_latest_report_to_its_new_name() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        await client.get("/api/v1/zigbee/devices")
        broker.send("zigbee2mqtt/motion_hall", {"battery": 64})
        await asyncio.sleep(0)
        await client.post(f"/api/v1/zigbee/devices/{IEEE}/rename", json={"name": "motion_porch"})
    await bridge.close()
    assert bridge.device_state("motion_porch") == {"battery": 64}
    assert bridge.device_state("motion_hall") is None
    assert bridge.availability("motion_porch") == "online"


@pytest.mark.parametrize(
    "name",
    [
        "hall/motion",  # a topic level of its own
        "motion/set",  # read as a command to the device
        "motion/availability",  # read as the device's availability
        "lamp/2",  # read by Zigbee2MQTT as an endpoint
        "/motion",
        "motion+",
        "#",
        "bad\x00name",
        "tab\tname",
        "next\x85line",
        "non\ufdd0char",
        "bridge",
        " motion",
        "motion ",
    ],
)
async def test_a_name_that_cannot_be_a_topic_is_422_and_never_sent(name: str) -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        response = await client.post(f"/api/v1/zigbee/devices/{IEEE}/rename", json={"name": name})
    await bridge.close()
    assert response.status_code == 422, response.text
    assert response.json()["type"] == "urn:problem-type:zigbee-bad-name"
    assert broker.requests == []


async def test_a_name_with_spaces_and_letters_beyond_ascii_is_sent() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        response = await client.post(f"/api/v1/zigbee/devices/{IEEE}/rename", json={"name": "Küche Bewegung 2"})
    await bridge.close()
    assert response.status_code == 200, response.text
    assert [body["to"] for name, body in broker.requests if name == "device/rename"] == ["Küche Bewegung 2"]


async def test_a_devices_own_name_is_200_and_never_sent() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        response = await client.post(f"/api/v1/zigbee/devices/{IEEE}/rename", json={"name": "motion_hall"})
    await bridge.close()
    assert response.status_code == 200, response.text
    assert response.json()["data"]["message"] == "Already named motion_hall."
    assert broker.requests == []


@pytest.mark.parametrize("own", [IEEE, IEEE.upper().replace("0X", "0x")])
async def test_a_devices_own_address_is_422_and_never_sent(own: str) -> None:
    """Zigbee2MQTT looks a new name up as a device and finds the device itself, so it refuses."""
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        response = await client.post(f"/api/v1/zigbee/devices/{IEEE}/rename", json={"name": own})
    await bridge.close()
    assert response.status_code == 422, response.text
    assert "own address" in response.json()["detail"]
    assert broker.requests == []


@pytest.mark.parametrize("taken", ["Coordinator", "0x0011223344556601", "0X0011223344556601"])
async def test_a_name_another_device_already_has_is_409_and_never_sent(taken: str) -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        response = await client.post(f"/api/v1/zigbee/devices/{IEEE}/rename", json={"name": taken})
    await bridge.close()
    assert response.status_code == 409, response.text
    assert response.json()["type"] == "urn:problem-type:zigbee-name-in-use"
    assert broker.requests == []


@pytest.mark.parametrize(
    ("path", "body"),
    [
        # Pairing and removing change the network, renaming moves a device's MQTT topic,
        # and the rest are commands to one device: all operator, so a viewer is refused.
        ("/api/v1/zigbee/permit-join", None),
        (f"/api/v1/zigbee/devices/{IEEE}/remove", {"force": True}),
        (f"/api/v1/zigbee/devices/{IEEE}/rename", {"name": "x"}),
        (f"/api/v1/zigbee/devices/{IEEE}/interview", None),
        (f"/api/v1/zigbee/devices/{IEEE}/reconfigure", None),
    ],
)
async def test_a_viewer_reads_but_sends_nothing(path: str, body: Any) -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    async with _client(_app(bridge, role=Role.VIEWER)) as client:
        write = await client.post(path, json=body)
        read = await client.get("/api/v1/zigbee/devices")
    await bridge.close()
    assert write.status_code == 403
    assert read.status_code == 200
    assert broker.requests == []


# ── Unavailable ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", ["/api/v1/zigbee/devices", "/api/v1/zigbee/network", f"/api/v1/zigbee/devices/{IEEE}"])
async def test_no_broker_configured_is_503(path: str) -> None:
    broker = FakeBroker()
    bridge = ZigbeeBridge(url=lambda: None, transport_factory=broker.factory)
    async with _client(_app(bridge)) as client:
        response = await client.get(path)
        write = await client.post("/api/v1/zigbee/permit-join")
    assert response.status_code == 503
    assert response.json()["type"] == "urn:problem-type:zigbee-unavailable"
    assert "ZIGBEE_MQTT_URL" in response.json()["detail"]
    assert write.status_code == 503
    assert broker.urls == []


async def test_an_unreachable_broker_is_503_and_retried_on_the_next_request() -> None:
    broker = FakeBroker(reachable=False)
    bridge = _bridge(broker)
    async with _client(_app(bridge)) as client:
        first = await client.get("/api/v1/zigbee/devices")
        broker.reachable = True
        second = await client.get("/api/v1/zigbee/devices")
    await bridge.close()
    assert first.status_code == 503
    assert "does not answer" in first.json()["detail"]
    assert second.status_code == 200


async def test_zigbee2mqtt_not_running_is_503_for_devices() -> None:
    bridge = _bridge(FakeBroker(z2m_running=False))
    async with _client(_app(bridge)) as client:
        devices = await client.get("/api/v1/zigbee/devices")
        network = await client.get("/api/v1/zigbee/network")
    await bridge.close()
    assert devices.status_code == 503
    assert network.status_code == 200
    assert network.json()["data"]["online"] is False


# ── What a viewer is not shown ───────────────────────────────────────────


@pytest.mark.parametrize("role", [Role.VIEWER, Role.OPERATOR, Role.OWNER])
async def test_a_viewer_gets_no_coordinator_address(role: Role) -> None:
    """The coordinator is the gateway's own radio: its IEEE address is hidden from a viewer only."""
    bridge = _bridge(FakeBroker())
    async with _client(_app(bridge, role=role)) as client:
        response = await client.get("/api/v1/zigbee/network")
    await bridge.close()
    assert response.status_code == 200
    network = response.json()["data"]
    expected = "••••••" if role is Role.VIEWER else COORDINATOR_IEEE
    assert network["coordinatorIeeeAddress"] == expected
    assert network["channel"] == 25
    assert network["panId"] == 6754
