# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The bridge's session with Zigbee2MQTT: when it connects, what it keeps, and how it recovers."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.packs.zigbee.bridge import BASE_TOPIC_ENV, ZigbeeBridge, ZigbeeUnavailableError, scrub
from tests.unit.packs.zigbee.fake_broker import FakeBroker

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
