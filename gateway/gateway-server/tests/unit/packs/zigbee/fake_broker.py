# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A fake Zigbee2MQTT behind a fake broker: an ``MqttTransport`` with no network.

It holds the retained bridge topics Zigbee2MQTT would, delivers them when a
session subscribes, and answers each ``bridge/request/<name>`` on
``bridge/response/<name>`` with the request's transaction, as Zigbee2MQTT 2.x
does. The devices, vendor and keys are made up.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

BASE = "zigbee2mqtt"
#: A made-up network key, in Zigbee2MQTT's form: sixteen bytes as a list.
NETWORK_KEY = [1, 3, 5, 7, 9, 11, 13, 15, 0, 2, 4, 6, 8, 10, 12, 13]
#: A made-up broker password, which Zigbee2MQTT's configuration carries.
BROKER_PASSWORD = "fake-broker-password"  # noqa: S105 -- a made-up test value
COORDINATOR_IEEE = "0x0011223344556601"

COORDINATOR = {
    "ieee_address": COORDINATOR_IEEE,
    "friendly_name": "Coordinator",
    "type": "Coordinator",
    "supported": True,
    "definition": None,
}
SENSOR = {
    "ieee_address": "0x0011223344556602",
    "friendly_name": "motion_hall",
    "type": "EndDevice",
    "supported": True,
    "power_source": "Battery",
    "interview_state": "SUCCESSFUL",
    "disabled": False,
    "definition": {
        "model": "EX-PIR1",
        "vendor": "Example Devices",
        "description": "Motion sensor",
        "exposes": [{"type": "binary", "name": "occupancy", "property": "occupancy"}],
    },
}
INFO = {
    "version": "2.0.0",
    "commit": "abc1234\n",
    "coordinator": {
        "ieee_address": COORDINATOR_IEEE,
        "type": "EmberZNet",
        "meta": {"revision": "8.0.2 [GA]", "ezsp": 13, "network_key": NETWORK_KEY},
    },
    "network": {"channel": 25, "pan_id": 6754, "extended_pan_id": "0xdddddddddddddddd"},
    "permit_join": False,
    "config": {
        "advanced": {"network_key": NETWORK_KEY, "pan_id": 6754},
        "mqtt": {"password": BROKER_PASSWORD},
    },
}


class FakeBroker:
    """The transport factory and the transports it builds share this broker's state.

    Args:
        reachable: False: every start raises ``ConnectionError``.
        z2m_running: False: no retained topics and no answers.
        base: Zigbee2MQTT's base topic.
    """

    def __init__(self, *, reachable: bool = True, z2m_running: bool = True, base: str = BASE) -> None:
        self.reachable = reachable
        self.base = base
        self.retained: dict[str, Any] = (
            {
                f"{base}/bridge/devices": [COORDINATOR, SENSOR],
                f"{base}/bridge/info": INFO,
                f"{base}/bridge/state": {"state": "online"},
                f"{base}/motion_hall/availability": {"state": "online"},
            }
            if z2m_running
            else {}
        )
        self.answers: dict[str, dict[str, Any]] = {}
        self.silent: set[str] = set() if z2m_running else {"*"}
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self.starts = 0
        self.stops = 0
        self.urls: list[str] = []
        self.live: FakeTransport | None = None

    def factory(self, url: str) -> FakeTransport:
        self.urls.append(url)
        return FakeTransport(self)

    def send(self, topic: str, value: Any) -> None:
        """Publish ``value`` to the open session, as Zigbee2MQTT would."""
        assert self.live is not None
        self.live.deliver(topic, value)


class FakeTransport:
    def __init__(self, broker: FakeBroker) -> None:
        self._broker = broker
        self._on_message: Callable[[str, bytes], None] | None = None
        self.on_lost: Callable[[], None] | None = None

    def start(self, topics: list[str], on_message: Callable[[str, bytes], None], on_lost: Callable[[], None]) -> None:
        if not self._broker.reachable:
            raise ConnectionError("127.0.0.1:1883: connection refused")
        assert topics == [f"{self._broker.base}/#"]
        self._broker.starts += 1
        self._broker.live = self
        self._on_message = on_message
        self.on_lost = on_lost
        for topic, value in self._broker.retained.items():
            self.deliver(topic, value)

    def deliver(self, topic: str, value: Any) -> None:
        assert self._on_message is not None
        payload = value if isinstance(value, bytes) else json.dumps(value).encode()
        self._on_message(topic, payload)

    def publish(self, topic: str, payload: bytes, qos: int = 0) -> None:  # noqa: ARG002 -- the transport's signature
        body = json.loads(payload)
        name = topic.removeprefix(f"{self._broker.base}/bridge/request/")
        self._broker.requests.append((name, body))
        if "*" in self._broker.silent or name in self._broker.silent:
            return
        answer = self._broker.answers.get(name, {"status": "ok", "data": dict(body.items())})
        self.deliver(f"{self._broker.base}/bridge/response/{name}", {**answer, "transaction": body["transaction"]})

    def stop(self) -> None:
        self._broker.stops += 1
        if self._broker.live is self:
            self._broker.live = None
