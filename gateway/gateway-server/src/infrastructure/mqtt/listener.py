# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A long-lived MQTT subscription: connect, subscribe, and reconnect while the broker is away.

``MqttListener`` keeps one session to the broker its URL names, retrying every
``retry_s`` while the broker is down and after the connection is lost. Each
message goes to ``on_message(topic, payload)`` on the transport's own thread,
so a listener that must make a message durable before the broker's
acknowledgement (an outbox it forwards from) can do it there; one that wants
the event loop hops there itself.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from src.infrastructure.mqtt.transport import MqttTransport, PahoTransport, parse_broker_url

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)

RETRY_S = 30.0


class MqttListener:
    """Subscribes to ``topics`` until ``close``.

    Args:
        name: Names the listener in the log.
        topics: The topic filters.
        on_message: Called on the transport's thread with each message's topic and payload.
        url: The broker's URL, read on each connect; ``None`` means no broker, so nothing listens.
        transport_factory: Builds the transport for a URL.
        sleep: Awaited between connection checks.
        retry_s: Seconds between connection attempts.
        publishes: Connect even with no topic, for a session that also publishes (``publish``).
    """

    def __init__(
        self,
        name: str,
        topics: list[str],
        on_message: Callable[[str, bytes], None],
        *,
        url: Callable[[], str | None],
        transport_factory: Callable[[str], MqttTransport] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        retry_s: float = RETRY_S,
        publishes: bool = False,
    ) -> None:
        self._name = name
        self._publishes = publishes
        self._topics = sorted(set(topics))
        self._on_message = on_message
        self._url = url
        self._transport_factory = transport_factory or (lambda u: PahoTransport(parse_broker_url(u)))
        self._sleep = sleep
        self._retry_s = retry_s
        self._transport: MqttTransport | None = None
        self._session = 0
        self._task: asyncio.Task[None] | None = None
        self._stopping = False

    @property
    def connected(self) -> bool:
        return self._transport is not None

    def start(self) -> None:
        """Listen until ``close``; a no-op with no broker named, or no topic unless it ``publishes``."""
        if self._task is not None or not (self._topics or self._publishes) or not self._url():
            return
        self._task = asyncio.create_task(self._run(), name=f"mqtt-{self._name}")

    async def _run(self) -> None:
        down = False
        while not self._stopping:
            if self._transport is None:
                try:
                    await self._connect()
                    if down:
                        log.info("%s: the broker answers again", self._name)
                    down = False
                except ConnectionError as exc:
                    if not down:
                        log.warning(
                            "%s: broker unreachable (%s); retrying every %.0f s", self._name, exc, self._retry_s
                        )
                    down = True
            await self._sleep(self._retry_s)

    async def _connect(self) -> None:
        url = self._url()
        if not url:
            raise ConnectionError("no broker named")
        try:
            transport = self._transport_factory(url)
        except ValueError as exc:
            raise ConnectionError(f"broker URL not usable: {exc}") from exc
        self._session += 1
        session = self._session
        loop = asyncio.get_running_loop()

        def on_message(topic: str, payload: bytes) -> None:
            if session == self._session:
                self._on_message(topic, payload)

        def on_lost() -> None:
            loop.call_soon_threadsafe(self._on_lost, session)

        await asyncio.to_thread(transport.start, self._topics, on_message, on_lost)
        self._transport = transport
        log.info("%s: listening on %s", self._name, ", ".join(self._topics) or "no topic (publishing only)")

    def publish(self, topic: str, payload: bytes, qos: int = 0) -> None:
        """Publish on the session, not retained; ``ConnectionError`` while the broker is away."""
        transport = self._transport
        if transport is None:
            raise ConnectionError("not connected to the broker")
        transport.publish(topic, payload, qos)

    def _on_lost(self, session: int) -> None:
        if session != self._session or self._transport is None:
            return
        log.warning("%s: the broker connection was lost", self._name)
        transport, self._transport = self._transport, None
        self._session += 1
        asyncio.get_running_loop().run_in_executor(None, transport.stop)

    async def close(self) -> None:
        self._stopping = True
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.wait({task})
        transport, self._transport = self._transport, None
        self._session += 1
        if transport is not None:
            await asyncio.to_thread(transport.stop)
