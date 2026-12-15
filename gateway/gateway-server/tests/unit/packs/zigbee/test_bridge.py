# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The bridge's session with Zigbee2MQTT: when it connects, what it keeps, and how it recovers."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.packs.zigbee import bridge as bridge_module
from src.packs.zigbee.bridge import BASE_TOPIC_ENV, ZigbeeBridge, ZigbeeUnavailableError, is_secret_key, scrub
from tests.unit.packs.zigbee.fake_broker import COORDINATOR, SENSOR, FakeBroker

pytestmark = pytest.mark.unit


def _bridge(broker: FakeBroker, **kwargs: Any) -> ZigbeeBridge:
    options: dict[str, Any] = {"settle_s": 0.5, "request_timeout_s": 0.5, "base_topic": broker.base, **kwargs}
    return ZigbeeBridge(url=lambda: "mqtt://127.0.0.1:1883", transport_factory=broker.factory, **options)


async def _until(condition: Any) -> None:
    for _ in range(400):
        if condition():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("never happened")


async def _no_wait(_seconds: float) -> None:
    await asyncio.sleep(0)


def test_scrub_drops_every_secret_at_any_depth() -> None:
    value = {"a": [{"network_key": [1], "b": {"password": "x", "c": 1}}], "network_key": "k"}
    assert scrub(value) == {"a": [{"b": {"c": 1}}]}


@pytest.mark.parametrize(
    "key",
    ["pin_code", "pinCode", "PIN", "pincode", "action_code", "usercode", "install_code", "network_key", "apiToken",
     "password", "mqtt_passwd", "client-secret", "pins", "user_pins", "codes", "passwords", "keys", "credentials",
     "action_rfid", "code", "user_code", "error_pin", "error_code_pin", "alarm_code", "response_code"],
)
def test_a_key_that_names_a_code_or_a_secret_is_secret(key: str) -> None:
    assert is_secret_key(key)


@pytest.mark.parametrize(
    "key",
    ["battery", "linkquality", "keypad_lockout", "action", "action_user", "users", "status", "lock_state", "1", "devices",
     "error_code", "fault_code", "countryCode", "date_code", "status_codes", "manufacturer_code"],
)
def test_an_ordinary_key_is_not_secret(key: str) -> None:
    assert not is_secret_key(key)


def test_a_locks_user_pins_are_scrubbed_inside_its_users_map() -> None:
    state = {"state": "LOCK", "users": {"1": {"status": "enabled", "pin_code": "4321"}, "2": {"pinCode": 9876}}}
    assert scrub(state) == {"state": "LOCK", "users": {"1": {"status": "enabled"}, "2": {}}}


async def test_nothing_connects_until_listen_or_a_request() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    assert broker.starts == 0
    assert not bridge.connected
    await bridge.devices()
    await bridge.devices()
    assert broker.starts == 1
    await bridge.close()


async def test_the_listener_connects_at_start_and_catches_reports_before_any_request() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    bridge.listen()
    await _until(lambda: bridge.connected)
    broker.send("zigbee2mqtt/motion_hall", {"battery": 87, "linkquality": 120})
    await asyncio.sleep(0)
    assert bridge.device_state("motion_hall") == {"battery": 87, "linkquality": 120}
    assert bridge.heard_at("motion_hall") is not None
    assert broker.starts == 1
    await bridge.close()


async def test_the_listener_retries_a_broker_that_is_down() -> None:
    broker = FakeBroker(reachable=False)
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        await asyncio.sleep(0)

    bridge = _bridge(broker, sleep=sleep, retry_s=30)
    bridge.listen()
    await _until(lambda: len(sleeps) >= 2)
    assert not bridge.connected
    broker.reachable = True
    await _until(lambda: bridge.connected)
    assert set(sleeps) == {30}
    await bridge.close()


async def test_a_lost_session_is_reopened_by_the_listener_and_the_reports_kept() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker, sleep=_no_wait)
    bridge.listen()
    await _until(lambda: bridge.connected)
    broker.send("zigbee2mqtt/motion_hall", {"battery": 87})
    await asyncio.sleep(0)
    assert broker.live is not None
    assert broker.live.on_lost is not None
    broker.live.on_lost()
    await _until(lambda: broker.starts == 2 and bridge.connected)
    assert bridge.device_state("motion_hall") == {"battery": 87}
    await bridge.close()


async def test_a_message_from_a_closed_session_is_dropped() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    await bridge.devices()
    old = broker.live
    assert old is not None
    assert old.on_lost is not None
    old.on_lost()
    await _until(lambda: not bridge.connected)
    old.deliver("zigbee2mqtt/motion_hall", {"battery": 1})
    await asyncio.sleep(0)
    assert bridge.device_state("motion_hall") is None
    await bridge.close()


async def test_with_no_broker_named_nothing_listens() -> None:
    broker = FakeBroker()
    bridge = ZigbeeBridge(url=lambda: None, transport_factory=broker.factory)
    bridge.listen()
    await asyncio.sleep(0.01)
    assert broker.starts == 0
    await bridge.close()


async def test_close_disconnects_and_refuses_new_sessions() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    await bridge.devices()
    await bridge.close()
    assert broker.stops == 1
    with pytest.raises(ZigbeeUnavailableError):
        await bridge.devices()
    await bridge.close()  # a second close is harmless


async def test_a_lost_connection_fails_waiting_requests_and_reconnects_on_the_next() -> None:
    broker = FakeBroker()
    broker.silent.add("permit_join")
    bridge = _bridge(broker, request_timeout_s=5)
    await bridge.devices()
    pending = asyncio.create_task(bridge.request("permit_join", {"time": 120}))
    while not broker.requests:
        await asyncio.sleep(0)
    assert broker.live is not None
    assert broker.live.on_lost is not None
    broker.live.on_lost()
    with pytest.raises(ZigbeeUnavailableError):
        await pending
    assert not bridge.connected
    await bridge.devices()
    assert broker.starts == 2
    await bridge.close()


async def test_an_unusable_broker_url_is_unavailable() -> None:
    bridge = ZigbeeBridge(url=lambda: "http://127.0.0.1:1883")
    with pytest.raises(ZigbeeUnavailableError, match="ZIGBEE_MQTT_URL is not usable"):
        await bridge.devices()
    await bridge.close()


async def test_an_unusable_broker_url_is_never_quoted_so_its_password_stays_hidden() -> None:
    bridge = ZigbeeBridge(url=lambda: "mqtts://zb:not-a-real-password@127.0.0.1:99999")
    with pytest.raises(ZigbeeUnavailableError) as raised:
        await bridge.devices()
    await bridge.close()
    assert "not-a-real-password" not in str(raised.value)
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__


async def test_a_zigbee2mqtt_that_says_offline_is_unavailable_though_its_device_list_is_retained() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker, request_timeout_s=5)
    await bridge.devices()
    broker.send(f"{broker.base}/bridge/state", {"state": "offline"})
    await asyncio.sleep(0)
    with pytest.raises(ZigbeeUnavailableError, match="offline"):
        await bridge.devices()
    with pytest.raises(ZigbeeUnavailableError, match="offline"):
        await bridge.request("permit_join", {"time": 120})
    assert broker.requests == []
    broker.send(f"{broker.base}/bridge/state", {"state": "online"})
    await asyncio.sleep(0)
    assert [d["friendly_name"] for d in await bridge.devices()] == ["Coordinator", "motion_hall"]
    await bridge.close()


async def test_the_base_topic_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(BASE_TOPIC_ENV, "site/zigbee")
    broker = FakeBroker(base="site/zigbee")
    bridge = ZigbeeBridge(url=lambda: "mqtt://127.0.0.1:1883", transport_factory=broker.factory, settle_s=0.5)
    assert bridge.base_topic == "site/zigbee"
    devices = await bridge.devices()
    await bridge.request("permit_join", {"time": 120})
    await bridge.close()
    assert [d["friendly_name"] for d in devices] == ["Coordinator", "motion_hall"]
    assert [name for name, _ in broker.requests] == ["permit_join"]


def test_the_base_topic_defaults_to_zigbee2mqtts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(BASE_TOPIC_ENV, raising=False)
    assert ZigbeeBridge().base_topic == "zigbee2mqtt"


# ── The cache holds only listed devices ─────────────────────────────────


async def test_a_new_device_list_drops_every_name_it_does_not_give() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    await bridge.devices()
    broker.send("zigbee2mqtt/motion_hall", {"battery": 87})
    broker.send("zigbee2mqtt/not_a_device", {"anything": 1})
    broker.send("zigbee2mqtt/not_a_device/availability", {"state": "online"})
    await asyncio.sleep(0)
    assert bridge.device_state("not_a_device") == {"anything": 1}
    broker.send("zigbee2mqtt/bridge/devices", [COORDINATOR, SENSOR])
    await asyncio.sleep(0)
    assert bridge.device_state("motion_hall") == {"battery": 87}
    assert bridge.device_state("not_a_device") is None
    assert bridge.availability("not_a_device") is None
    broker.send("zigbee2mqtt/bridge/devices", [COORDINATOR])  # the sensor left the network
    await asyncio.sleep(0)
    assert bridge.device_state("motion_hall") is None
    assert bridge.heard_at("motion_hall") is None
    assert bridge.availability("motion_hall") is None
    await bridge.close()


async def test_a_removed_device_is_forgotten_when_its_removal_is_answered() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    await bridge.devices()
    broker.send("zigbee2mqtt/motion_hall", {"battery": 87})
    await asyncio.sleep(0)
    await bridge.request("device/remove", {"id": SENSOR["ieee_address"], "force": True, "block": False})
    assert bridge.device_state("motion_hall") is None
    assert bridge.availability("motion_hall") is None
    await bridge.close()


async def test_a_new_device_given_a_removed_ones_name_starts_with_no_state() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    await bridge.devices()
    broker.send("zigbee2mqtt/motion_hall", {"battery": 12, "occupancy": True})
    await asyncio.sleep(0)
    broker.send("zigbee2mqtt/bridge/devices", [COORDINATOR])
    newcomer = {**SENSOR, "ieee_address": "0x0011223344556603"}
    broker.send("zigbee2mqtt/bridge/devices", [COORDINATOR, newcomer])
    await asyncio.sleep(0)
    assert bridge.device_state("motion_hall") is None
    await bridge.close()


async def test_the_cache_is_bounded_and_stray_names_go_before_listed_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bridge_module, "MAX_CACHED_NAMES", 8)
    broker = FakeBroker()
    bridge = _bridge(broker)
    await bridge.devices()
    broker.send("zigbee2mqtt/motion_hall", {"battery": 87})  # the oldest, and listed
    for n in range(50):
        broker.send(f"zigbee2mqtt/stray_{n}", {"n": n})
    await asyncio.sleep(0)
    cached = [f"stray_{n}" for n in range(50) if bridge.device_state(f"stray_{n}") is not None]
    assert cached == [f"stray_{n}" for n in range(43, 50)]  # the newest 7, and motion_hall: 8 names
    assert bridge.device_state("motion_hall") == {"battery": 87}
    await bridge.close()


async def test_a_rename_whose_device_list_comes_before_its_answer_keeps_the_report() -> None:
    """Zigbee2MQTT publishes the renamed device list, then answers the rename: the report follows it."""
    broker = FakeBroker()
    broker.silent.add("device/rename")
    bridge = _bridge(broker, request_timeout_s=5)
    await bridge.devices()
    broker.send("zigbee2mqtt/motion_hall", {"battery": 64})
    await asyncio.sleep(0)
    heard = bridge.heard_at("motion_hall")
    pending = asyncio.create_task(bridge.request("device/rename", {"from": "motion_hall", "to": "motion_porch"}))
    while not broker.requests:
        await asyncio.sleep(0)
    broker.send("zigbee2mqtt/bridge/devices", [COORDINATOR, {**SENSOR, "friendly_name": "motion_porch"}])
    txn = broker.requests[0][1]["transaction"]
    broker.send("zigbee2mqtt/bridge/response/device/rename", {"status": "ok", "data": {}, "transaction": txn})
    await pending
    assert bridge.device_state("motion_porch") == {"battery": 64}
    assert bridge.heard_at("motion_porch") == heard
    assert bridge.availability("motion_porch") == "online"
    assert bridge.device_state("motion_hall") is None
    await bridge.close()


async def test_a_rename_made_outside_the_gateway_keeps_the_report() -> None:
    broker = FakeBroker()
    bridge = _bridge(broker)
    await bridge.devices()
    broker.send("zigbee2mqtt/motion_hall", {"battery": 64})
    broker.send("zigbee2mqtt/bridge/devices", [COORDINATOR, {**SENSOR, "friendly_name": "hall_sensor"}])
    await asyncio.sleep(0)
    assert bridge.device_state("hall_sensor") == {"battery": 64}
    assert bridge.device_state("motion_hall") is None
    await bridge.close()


async def test_names_that_chain_between_two_lists_keep_their_own_reports() -> None:
    """While the gateway missed a list, the sensor went motion_hall to door and the door went door to porch."""
    broker = FakeBroker()
    door = {**SENSOR, "ieee_address": "0x0011223344556603", "friendly_name": "door"}
    broker.retained["zigbee2mqtt/bridge/devices"] = [COORDINATOR, SENSOR, door]
    bridge = _bridge(broker)
    await bridge.devices()
    broker.send("zigbee2mqtt/motion_hall", {"battery": 11})
    broker.send("zigbee2mqtt/door", {"battery": 22})
    broker.send(
        "zigbee2mqtt/bridge/devices",
        [COORDINATOR, {**SENSOR, "friendly_name": "door"}, {**door, "friendly_name": "porch"}],
    )
    await asyncio.sleep(0)
    assert bridge.device_state("door") == {"battery": 11}
    assert bridge.device_state("porch") == {"battery": 22}
    await bridge.close()
