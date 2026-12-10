# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The MQTT connection a pack speaks through: a seam, and paho-mqtt behind it.

A pack that talks to the gateway's broker (a bridge to a Zigbee2MQTT network,
a listener for alarm triggers) speaks through ``MqttTransport``, three calls
wide, so its tests run against a fake broker with no network.
``PahoTransport`` is the real one. paho-mqtt is imported when a transport is
started, which happens only when the module's environment names a broker: a
gateway with no broker never loads it.
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger(__name__)

#: How long a connect waits for the broker's answer.
CONNECT_TIMEOUT_S = 5.0
#: The MQTT keepalive: a broker that goes quiet this long is gone.
KEEPALIVE_S = 30


@dataclass(frozen=True)
class BrokerAddress:
    """Where the broker is, from ``mqtt://[user[:password]@]host[:port]``."""

    host: str
    port: int = 1883
    username: str | None = None
    password: str | None = None


def parse_broker_url(url: str) -> BrokerAddress:
    """The broker ``url`` names.

    Raises:
        ValueError: Not an ``mqtt://`` URL with a host.
    """
    parts = urlsplit(url)
    if parts.scheme != "mqtt" or not parts.hostname:
        raise ValueError(f"not an mqtt://host[:port] URL: {url!r}")
    return BrokerAddress(
        host=parts.hostname,
        port=parts.port or 1883,
        username=parts.username,
        password=parts.password,
    )


class MqttTransport(Protocol):
    """One MQTT session: connected by ``start``, ended by ``stop``.

    ``start`` and ``stop`` block, so the bridge runs them in a worker thread.
    The callbacks given to ``start`` are called from the transport's own
    thread.
    """

    def start(
        self,
        topics: list[str],
        on_message: Callable[[str, bytes], None],
        on_lost: Callable[[], None],
    ) -> None:
        """Connect and subscribe to ``topics``.

        Raises:
            ConnectionError: The broker cannot be reached or refused the session.
        """
        ...

    def publish(self, topic: str, payload: bytes, qos: int = 0) -> None: ...

    def stop(self) -> None: ...


class PahoTransport:
    """``MqttTransport`` over paho-mqtt 2, its network loop on its own thread.

    Args:
        address: The broker.
        client_prefix: The start of the session's client id, which names the module in the broker's log.
        retained: False: retained messages (the broker's replay of a topic's
            last message at each subscribe) are dropped, for a listener that
            acts on each message as an event.
        session: A persistent session's client id. With it the session is not
            clean and subscribes at QoS 1, so the broker keeps the messages
            published while this listener is away (a gateway-server restart)
            and hands them over at the next connect. Without it, each connect
            is a fresh session under a random id.
    """

    def __init__(
        self,
        address: BrokerAddress,
        *,
        client_prefix: str = "gateway",
        retained: bool = True,
        session: str | None = None,
    ) -> None:
        self._address = address
        self._client_prefix = client_prefix
        self._retained = retained
        self._session = session
        self._client: Any = None
        self._stopping = False

    def start(
        self,
        topics: list[str],
        on_message: Callable[[str, bytes], None],
        on_lost: Callable[[], None],
    ) -> None:
        import paho.mqtt.client as mqtt
        from paho.mqtt.enums import CallbackAPIVersion

        connected = threading.Event()
        refused: list[str] = []
        client = mqtt.Client(
            CallbackAPIVersion.VERSION2,
            client_id=self._session or f"{self._client_prefix}-{uuid.uuid4().hex[:8]}",
            clean_session=self._session is None,
            reconnect_on_failure=False,
        )
        qos = 1 if self._session else 0
        if self._address.username is not None:
            client.username_pw_set(self._address.username, self._address.password)

        def _on_connect(client: Any, _userdata: Any, _flags: Any, reason: Any, _props: Any) -> None:
            if reason.is_failure:
                refused.append(str(reason))
            elif topics:
                client.subscribe([(topic, qos) for topic in topics])
            connected.set()

        def _on_disconnect(_client: Any, _userdata: Any, _flags: Any, _reason: Any, _props: Any) -> None:
            if not self._stopping:
                on_lost()

        client.on_connect = _on_connect
        client.on_disconnect = _on_disconnect

        def _on_message(_client: Any, _userdata: Any, message: Any) -> None:
            if self._retained or not message.retain:
                on_message(message.topic, message.payload)

        client.on_message = _on_message
        try:
            client.connect(self._address.host, self._address.port, keepalive=KEEPALIVE_S)
        except OSError as exc:
            raise ConnectionError(f"{self._address.host}:{self._address.port}: {exc}") from exc
        client.loop_start()
        if not connected.wait(CONNECT_TIMEOUT_S) or refused:
            self._stopping = True
            client.loop_stop()
            client.disconnect()
            raise ConnectionError(
                f"{self._address.host}:{self._address.port}: "
                + (f"refused ({refused[0]})" if refused else "no answer from the broker")
            )
        self._client = client

    def publish(self, topic: str, payload: bytes, qos: int = 0) -> None:
        if self._client is None:
            raise ConnectionError("not connected")
        self._client.publish(topic, payload, qos=qos)

    def stop(self) -> None:
        client, self._client = self._client, None
        if client is None:
            return
        self._stopping = True
        client.disconnect()
        client.loop_stop()
