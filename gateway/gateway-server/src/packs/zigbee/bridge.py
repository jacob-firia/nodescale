# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's session with Zigbee2MQTT, over its MQTT bridge API.

Zigbee2MQTT publishes what it knows on retained topics under its base topic
(``<base>/bridge/devices``, ``bridge/info``, ``bridge/state``), each device's
latest state on ``<base>/<friendly name>`` and its availability on
``<base>/<friendly name>/availability``. It takes requests on
``bridge/request/<name>`` and answers each on ``bridge/response/<name>``,
echoing the request's ``transaction``. That is the whole interface: the bridge
never reads Zigbee2MQTT's files or talks to the radio.

The bridge listens from the gateway's start (``listen``) for as long as it
runs, and reconnects every ``retry_s`` while the broker is down. Zigbee2MQTT
publishes a device's state only when the device reports, retains none of it,
and answers no request for its cached state, so a session opened only when the
console asked would show no battery, link quality or last seen until the next
report. The bridge keeps the retained topics and each device's latest message
across sessions, so a console that polls reads memory. A request with no
session open connects at once. Without ``ZIGBEE_MQTT_URL`` (a gateway without
the Zigbee compose overlay) nothing listens and every call raises
``ZigbeeUnavailableError``; so does one while the broker does not answer.
Nothing else in the gateway notices either way.

The network key is in Zigbee2MQTT's configuration, which ``bridge/info``
carries, and a device's own messages can carry codes a person set or typed (a
lock's user PINs, a keypad's code). Nothing that leaves this module carries
them: ``scrub`` drops every key that names a secret (``is_secret_key``) from
whatever is passed through, at any depth and for every role, and the network
read is built field by field.

The cache of device messages holds only devices Zigbee2MQTT lists: each new
``bridge/devices`` carries a renamed device's messages to its new name (by its
IEEE address) and drops every other name, a removed device's messages go when
its removal is answered, and at most ``MAX_CACHED_NAMES`` names are kept
between lists, so messages under names that are no device cannot grow it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.infrastructure.mqtt.transport import PahoTransport, parse_broker_url

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from src.infrastructure.mqtt.transport import MqttTransport

log = logging.getLogger(__name__)

#: The environment variable naming the broker (``mqtt://[user[:password]@]host[:port]``).
URL_ENV = "ZIGBEE_MQTT_URL"
#: The environment variable naming Zigbee2MQTT's base topic.
BASE_TOPIC_ENV = "ZIGBEE_BASE_TOPIC"
#: Zigbee2MQTT's own default base topic.
DEFAULT_BASE_TOPIC = "zigbee2mqtt"
#: How long the listener waits before reconnecting to a broker that is down.
RETRY_S = 30.0
#: How long a request waits for Zigbee2MQTT's response.
REQUEST_TIMEOUT_S = 10.0
#: How long a new session waits for the retained device list.
SETTLE_S = 2.0
#: Words that make a key secret when the key holds one as a word of its own, singular or plural
#: (``network_key``, ``passwords``, ``apiToken``, ``rfid``: a card that opens a lock).
SECRET_WORDS = frozenset({"key", "password", "passwd", "passphrase", "secret", "token", "credential", "rfid"})
#: Endings that make a word of a key secret, singular or plural: a code or PIN a person set or
#: typed on a device, whatever the converter calls it (``pin_code``, ``action_code``, ``pinCode``,
#: ``usercode``, ``pins``).
SECRET_ENDINGS = ("code", "pin")
#: Words that, just before ``code``, name a code that is no secret: what a device reports about
#: itself (``error_code``, ``fault_code``, ``status_code``, ``country_code``, ``date_code``). Never
#: a word a code to act with could carry (``alarm_code`` is a keypad's PIN, ``response_code`` a
#: challenge's answer).
HARMLESS_CODE_KINDS = frozenset(
    {"error", "fault", "status", "result", "reason", "return", "country", "region", "language", "locale", "date",
     "manufacturer", "product", "model", "firmware", "hardware", "software"}
)
#: The words of a key: snake_case, kebab-case and camelCase alike.
_KEY_WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[0-9]+")
#: The most device names whose messages the cache holds between two device lists.
MAX_CACHED_NAMES = 1024
#: The device subtopics that are commands to Zigbee2MQTT, not reports from it.
_COMMAND_SUFFIXES = ("/set", "/get")


class ZigbeeUnavailableError(Exception):
    """Zigbee2MQTT cannot be reached: no broker configured, or none answering."""


class ZigbeeTimeoutError(Exception):
    """Zigbee2MQTT did not answer a request in time."""


class ZigbeeRequestError(Exception):
    """Zigbee2MQTT answered a request with an error, in its own words."""


def is_secret_key(key: Any) -> bool:
    """Whether a key names a secret: one of its words is in ``SECRET_WORDS`` or ends in one of ``SECRET_ENDINGS``.

    The test is by pattern, not by a list of names, because each Zigbee2MQTT
    converter names its codes its own way. A ``code`` right after a word in
    ``HARMLESS_CODE_KINDS`` is what a device reports about itself and passes;
    any other harmless key that matches is dropped too, the safe way to err.
    """
    if not isinstance(key, str):
        return False
    words = [w.lower() for w in _KEY_WORDS.findall(key)]
    for i, word in enumerate(words):
        stem = word[:-1] if word.endswith("s") else word
        if stem == "code" and i > 0 and words[i - 1] in HARMLESS_CODE_KINDS:
            continue
        if any(w in SECRET_WORDS or w.endswith(SECRET_ENDINGS) for w in {word, stem}):
            return True
    return False


def scrub(value: Any) -> Any:
    """``value`` with every key that names a secret (``is_secret_key``) removed, at any depth."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if not is_secret_key(k)}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


def _decode(payload: bytes) -> Any:
    """A message's JSON, or its text when it is not JSON (an older Zigbee2MQTT's bare ``online``)."""
    text = payload.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


def _state_word(value: Any) -> str | None:
    """``online``/``offline`` from a state message, JSON (``{"state": ...}``) or bare."""
    if isinstance(value, dict):
        value = value.get("state")
    return value if isinstance(value, str) else None


def _env_base_topic() -> str:
    return os.environ.get(BASE_TOPIC_ENV) or DEFAULT_BASE_TOPIC


class ZigbeeBridge:
    """Zigbee2MQTT's bridge API, over an MQTT session to the broker it publishes on.

    Args:
        url: The broker's URL, read on each connect; ``ZIGBEE_MQTT_URL`` by default.
        transport_factory: Builds the transport for a broker URL; paho-mqtt by default.
        sleep: Awaited between the listener's reconnects.
        retry_s: How long the listener waits before reconnecting.
        request_timeout_s: How long a request waits for its response.
        settle_s: How long a new session waits for the retained device list.
        base_topic: Zigbee2MQTT's base topic; ``ZIGBEE_BASE_TOPIC``, else ``zigbee2mqtt``.
    """

    def __init__(
        self,
        *,
        url: Callable[[], str | None] = lambda: os.environ.get(URL_ENV) or None,
        transport_factory: Callable[[str], MqttTransport] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        retry_s: float = RETRY_S,
        request_timeout_s: float = REQUEST_TIMEOUT_S,
        settle_s: float = SETTLE_S,
        base_topic: str | None = None,
    ) -> None:
        self._url = url
        self._transport_factory = transport_factory or (
            lambda u: PahoTransport(parse_broker_url(u), client_prefix="gateway-zigbee")
        )
        self._sleep = sleep
        self._retry_s = retry_s
        self._request_timeout_s = request_timeout_s
        self._settle_s = settle_s
        self._base = base_topic or _env_base_topic()
        self._connect_lock = asyncio.Lock()
        self._transport: MqttTransport | None = None
        # Each session's number: a message from a session already closed is dropped.
        self._session = 0
        self._listener: asyncio.Task[None] | None = None
        self._stopping = False
        # The cache outlives a session: a device's last report is still its
        # last after the broker restarts, and Zigbee2MQTT does not resend it.
        self._devices: list[dict[str, Any]] | None = None
        self._devices_seen = asyncio.Event()
        self._info: dict[str, Any] | None = None
        self._bridge_state: str | None = None
        self._states: dict[str, dict[str, Any]] = {}
        self._heard: dict[str, datetime] = {}
        self._availability: dict[str, str] = {}
        # Every cached name, least recently heard first: the order ``_touch`` evicts in.
        self._recent: dict[str, None] = {}
        self._waiters: dict[str, asyncio.Future[dict[str, Any]]] = {}

    @property
    def connected(self) -> bool:
        return self._transport is not None

    @property
    def base_topic(self) -> str:
        return self._base

    # ── Reads ────────────────────────────────────────────────────────────

    async def devices(self) -> list[dict[str, Any]]:
        """The devices Zigbee2MQTT lists (``bridge/devices``), scrubbed.

        Raises:
            ZigbeeUnavailableError: No session, Zigbee2MQTT has published no
                device list, or it says it is offline (it is not running).
        """
        await self._use()
        self._require_running()
        if self._devices is None:
            raise ZigbeeUnavailableError(
                "Zigbee2MQTT has published no device list: it is not running, or the radio does not run Zigbee."
            )
        return scrub(self._devices)  # type: ignore[no-any-return]

    async def info(self) -> tuple[dict[str, Any] | None, str | None]:
        """``bridge/info`` (unscrubbed: the caller picks its fields) and ``bridge/state``'s word."""
        await self._use()
        return self._info, self._bridge_state

    def device_state(self, friendly_name: str) -> dict[str, Any] | None:
        """The device's latest state message since the gateway started, scrubbed; None before its first."""
        state = self._states.get(friendly_name)
        return None if state is None else scrub(state)

    def heard_at(self, friendly_name: str) -> datetime | None:
        """When the bridge last had a message from the device."""
        return self._heard.get(friendly_name)

    def availability(self, friendly_name: str) -> str | None:
        """``online``/``offline`` from the device's availability topic; None when it publishes none."""
        return self._availability.get(friendly_name)

    # ── Requests ─────────────────────────────────────────────────────────

    async def request(self, name: str, payload: dict[str, Any]) -> Any:
        """Send ``bridge/request/<name>`` and return its response's ``data``, scrubbed.

        Raises:
            ZigbeeUnavailableError: No session, or Zigbee2MQTT says it is offline.
            ZigbeeTimeoutError: No response in ``request_timeout_s``.
            ZigbeeRequestError: Zigbee2MQTT answered with an error.
        """
        await self._use()
        self._require_running()
        transport = self._transport
        if transport is None:
            raise ZigbeeUnavailableError("The Zigbee broker connection closed.")
        transaction = uuid.uuid4().hex
        answer: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._waiters[transaction] = answer
        try:
            transport.publish(
                f"{self._base}/bridge/request/{name}",
                json.dumps({**payload, "transaction": transaction}).encode(),
            )
            try:
                async with asyncio.timeout(self._request_timeout_s):
                    response = await answer
            except TimeoutError as exc:
                raise ZigbeeTimeoutError(
                    f"Zigbee2MQTT did not answer {name} within {self._request_timeout_s:g} s."
                ) from exc
        finally:
            self._waiters.pop(transaction, None)
        if response.get("status") != "ok":
            raise ZigbeeRequestError(str(response.get("error") or f"Zigbee2MQTT refused {name}."))
        if name == "device/rename":
            self._move_state(payload.get("from"), payload.get("to"))
        elif name == "device/remove":
            self._forget(self._name_of(payload.get("id")))
        return scrub(response.get("data"))

    def _require_running(self) -> None:
        """Raise while ``bridge/state`` says offline.

        Zigbee2MQTT publishes it, retained, as it stops, and the broker keeps
        its retained device list after that; so a radio switched away from
        Zigbee reads as unavailable, not as its last device list.
        """
        if self._bridge_state == "offline":
            raise ZigbeeUnavailableError("Zigbee2MQTT is offline: it is not running, or the radio does not run Zigbee.")

    def _move_state(self, old: Any, new: Any) -> None:
        """Carry a renamed device's cached state to its new name.

        Zigbee2MQTT publishes the new device list before it answers the
        rename, so the list (by IEEE address) usually moves it first, and a
        rename made outside the gateway moves it the same way; the answer
        moves whatever is left.
        """
        if not isinstance(old, str) or not isinstance(new, str):
            return
        for cache in self._caches():
            if old in cache:
                cache[new] = cache.pop(old)

    def _caches(self) -> tuple[dict[str, Any], ...]:
        return (self._states, self._heard, self._availability, self._recent)

    def _name_of(self, device: Any) -> str | None:
        """The friendly name of the listed device whose IEEE address or name is ``device``."""
        if not isinstance(device, str):
            return None
        for raw in self._devices or []:
            if device in (raw.get("ieee_address"), raw.get("friendly_name")):
                name = raw.get("friendly_name") or raw.get("ieee_address")
                return name if isinstance(name, str) else None
        return device

    def _forget(self, name: str | None) -> None:
        """Drop everything cached under ``name``."""
        for cache in self._caches():
            cache.pop(name, None)

    def _rename_all(self, moves: dict[str, str]) -> None:
        """Carry each old name's cached messages to its new name, all at once, so names that swap or chain
        (a to b while b goes to c) never take each other's."""
        for cache in self._caches():
            taken = {old: cache.pop(old) for old in moves if old in cache}
            for old, value in taken.items():
                cache[moves[old]] = value

    def _names_by_address(self) -> dict[str, str]:
        """Each listed device's name, by its IEEE address."""
        names: dict[str, str] = {}
        for raw in self._devices or []:
            address, name = raw.get("ieee_address"), raw.get("friendly_name") or raw.get("ieee_address")
            if isinstance(address, str) and isinstance(name, str):
                names[address] = name
        return names

    def _listed(self) -> set[str]:
        """The names the latest device list gives, by friendly name and, for an unnamed device, IEEE address."""
        names: set[str] = set()
        for raw in self._devices or []:
            name = raw.get("friendly_name") or raw.get("ieee_address")
            if isinstance(name, str):
                names.add(name)
        return names

    def _prune(self) -> None:
        """Drop every cached name the device list does not give: removed devices, devices that left, stray topics."""
        listed = self._listed()
        for cache in self._caches():
            for name in [n for n in cache if n not in listed]:
                del cache[name]

    def _touch(self, name: str) -> None:
        """Mark ``name`` as the latest heard and keep the cache within ``MAX_CACHED_NAMES``.

        A name over the bound goes oldest first, a name the device list does
        not give before any it does, so a flood of stray topics never pushes
        out a quiet sensor's last report.
        """
        self._recent.pop(name, None)
        self._recent[name] = None
        if len(self._recent) <= MAX_CACHED_NAMES:
            return
        listed = self._listed()
        while len(self._recent) > MAX_CACHED_NAMES:
            victim = next((n for n in self._recent if n not in listed), next(iter(self._recent)))
            self._forget(victim)

    # ── The session ──────────────────────────────────────────────────────

    def listen(self) -> None:
        """Connect now and stay connected, reconnecting while the broker is down; a no-op with no broker named.

        Called once, from the running loop, when the gateway starts.
        """
        if self._stopping or self._listener is not None or not self._url():
            return
        self._listener = asyncio.create_task(self._listen(), name="zigbee-listener")

    async def _listen(self) -> None:
        down = False
        while not self._stopping:
            if self._transport is None:
                try:
                    await self._connect()
                    down = False
                except ZigbeeUnavailableError as exc:
                    if not down:
                        log.warning("Zigbee: %s Retrying every %.0f s.", exc, self._retry_s)
                    down = True
            await self._sleep(self._retry_s)

    async def _use(self) -> None:
        """Connect first if no session is open."""
        if self._transport is None:
            await self._connect()

    async def _connect(self) -> None:
        async with self._connect_lock:
            if self._transport is not None:
                return
            if self._stopping:
                raise ZigbeeUnavailableError("The gateway is stopping.")
            url = self._url()
            if not url:
                raise ZigbeeUnavailableError(f"No Zigbee broker is configured ({URL_ENV} is not set).")
            try:
                transport = self._transport_factory(url)
            except ValueError:
                # The parser's message quotes the URL, which may hold the broker's password.
                raise ZigbeeUnavailableError(
                    f"{URL_ENV} is not usable: it must be mqtt://[user[:password]@]host[:port]."
                ) from None
            self._session += 1
            self._devices_seen = asyncio.Event()
            session = self._session
            loop = asyncio.get_running_loop()

            def on_message(topic: str, payload: bytes) -> None:
                loop.call_soon_threadsafe(self._on_message, session, topic, payload)

            def on_lost() -> None:
                loop.call_soon_threadsafe(self._on_lost, session)

            try:
                await asyncio.to_thread(transport.start, [f"{self._base}/#"], on_message, on_lost)
            except ConnectionError as exc:
                log.warning("Zigbee broker unreachable: %s", exc)
                raise ZigbeeUnavailableError(f"The Zigbee broker does not answer ({exc}).") from exc
            self._transport = transport
            log.info("Zigbee: connected to the broker")
            # The retained device list arrives right after subscribing; a
            # Zigbee2MQTT that is not running never sends one.
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(self._settle_s):
                    await self._devices_seen.wait()

    def _on_message(self, session: int, topic: str, payload: bytes) -> None:
        # The retained topics arrive while the session is still starting, so
        # the test is the session's number, not whether it is open yet.
        if session != self._session:
            return
        prefix = f"{self._base}/"
        if not topic.startswith(prefix):
            return
        rest = topic[len(prefix) :]
        if rest.startswith("bridge/"):
            self._on_bridge(rest[len("bridge/") :], payload)
            return
        if rest.endswith(_COMMAND_SUFFIXES) or "/set/" in rest:
            return
        if rest.endswith("/availability"):
            word = _state_word(_decode(payload))
            if word is not None:
                name = rest[: -len("/availability")]
                self._availability[name] = word
                self._touch(name)
            return
        value = _decode(payload)
        if isinstance(value, dict):
            self._states[rest] = value
            self._heard[rest] = datetime.now(UTC)
            self._touch(rest)

    def _on_bridge(self, what: str, payload: bytes) -> None:
        if what == "devices":
            value = _decode(payload)
            if isinstance(value, list):
                before = self._names_by_address()
                self._devices = [d for d in value if isinstance(d, dict)]
                self._rename_all(
                    {before[a]: name for a, name in self._names_by_address().items() if before.get(a, name) != name}
                )
                self._prune()
                self._devices_seen.set()
        elif what == "info":
            value = _decode(payload)
            if isinstance(value, dict):
                self._info = value
        elif what == "state":
            self._bridge_state = _state_word(_decode(payload))
        elif what.startswith("response/"):
            value = _decode(payload)
            if isinstance(value, dict):
                answer = self._waiters.get(str(value.get("transaction")))
                if answer is not None and not answer.done():
                    answer.set_result(value)

    def _on_lost(self, session: int) -> None:
        """The broker dropped the session: end it; the listener, or the next request, opens another."""
        if session != self._session or self._transport is None:
            return
        log.warning("Zigbee: the broker connection was lost")
        transport, self._transport = self._transport, None
        self._session += 1
        self._fail_waiters()
        asyncio.get_running_loop().run_in_executor(None, transport.stop)

    def _fail_waiters(self) -> None:
        for answer in self._waiters.values():
            if not answer.done():
                answer.set_exception(ZigbeeUnavailableError("The Zigbee broker connection closed."))

    async def close(self) -> None:
        """Disconnect for good: the gateway is stopping."""
        self._stopping = True
        task, self._listener = self._listener, None
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()
            await asyncio.wait({task})
        async with self._connect_lock:
            transport, self._transport = self._transport, None
            self._session += 1
            self._fail_waiters()
            if transport is not None:
                await asyncio.to_thread(transport.stop)
