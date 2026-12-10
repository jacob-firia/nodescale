# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Start the outbound connector inside the running gateway.

The connector's core imports no other part of the gateway, so this module hands it what it reads:
the gateway's identity, the heartbeat readings (node counts, alarm counts, the health roll-up),
the open alarms, and each alarm transition, through ``AlarmRegistry.add_transition_listener``.
Each reading is guarded on its own: one that fails is sent as ``null``.

The settings file is ``CONNECTOR_SETTINGS_PATH`` (``/data/connector.json`` in the image); the
queue sits beside it as ``<stem>-queue.jsonl`` and ``<stem>-queue.state``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.core.alarms.use_cases.alarm_record import alarm_record as shared_alarm_record
from src.core.alarms.use_cases.alarm_record import occurrence_severity, utc_iso
from src.core.connector.queue import EventQueue
from src.core.connector.service import ConnectorService
from src.core.connector.settings import SettingsFile
from src.core.shared.clock import now
from src.infrastructure.connector.http_transport import HttpTransport
from src.infrastructure.errors.error_reporting import ErrorStoreReporter
from src.infrastructure.tasks.supervised_task import create_supervised_task

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger(__name__)

_TRANSITIONS = {"alarm_triggered": "raise", "alarm_cleared": "clear", "alarm_acknowledged": "ack"}
_SITE_NAME_TTL_S = 60.0


def queue_path(settings_path: Path) -> Path:
    return settings_path.with_name(f"{settings_path.stem}-queue.jsonl")


def start_connector(app: Any, settings: Any, services: Any) -> ConnectorService | None:
    """Build the connector, subscribe it to alarm transitions and start its loop.

    Returns the service (the settings and status routes read it from ``app.state.connector``),
    or None when it could not start, which is recorded on the service registry and costs the
    gateway nothing else.
    """
    try:
        service, transport = _build(app, settings)
        registry = getattr(app.state, "alarm_registry", None)
        if registry is not None:
            registry.add_transition_listener(_alarm_listener(service, getattr(app.state, "store", None)))
        task = create_supervised_task(service.run(), component="connector", name="connector")
    except Exception as e:
        log.exception("The outbound connector did not start")
        services.mark_failed("connector", type(e).__name__)
        return None

    async def _stop() -> None:
        service.stop()
        try:
            await asyncio.wait_for(task, timeout=5)
        except (TimeoutError, asyncio.CancelledError):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await transport.aclose()

    services.register("connector", _stop)
    log.info("Outbound connector %s", "on" if service.settings.enabled else "off (no receiver set)")
    return service


def _build(app: Any, settings: Any) -> tuple[ConnectorService, HttpTransport]:
    path = Path(settings.CONNECTOR_SETTINGS_PATH)
    transport = HttpTransport(user_agent=f"nodescale-gateway/{settings.SW_VERSION}")
    error_store = getattr(app.state, "error_store", None)
    queue = EventQueue(queue_path(path))
    if queue.discarded:
        log.warning(
            "Connector: discarded %d queued events an earlier build wrote in another payload schema",
            queue.discarded,
        )
    service = ConnectorService(
        settings_file=SettingsFile(path),
        queue=queue,
        transport=transport,
        identity=_identity(app, settings),
        heartbeat=_heartbeat(app),
        open_alarms=lambda: _open_alarms(app),
        now_iso=lambda: utc_iso(now()) or "",
        allow_http=bool(settings.CONNECTOR_ALLOW_HTTP),
        health=getattr(app.state, "health_registry", None),
        errors=ErrorStoreReporter(error_store) if error_store is not None else None,
    )
    return service, transport


# ---- identity -------------------------------------------------------------------------------


def _identity(app: Any, settings: Any) -> Callable[[], dict[str, Any]]:
    from src.infrastructure.providers.gateway.hardware_id import get_gateway_serial

    product = os.environ.get("GATEWAY_PRODUCT") or None
    cache: dict[str, Any] = {"at": None, "name": None, "id": None}

    def identity() -> dict[str, Any]:
        # Read on the first send, not at start (the machine id can take a subprocess to read).
        if cache["id"] is None:
            cache["id"] = get_gateway_serial(dev_override=settings.DEV_GATEWAY_SITE_NAME or None)
        stamp = time.monotonic()
        if cache["at"] is None or stamp - cache["at"] > _SITE_NAME_TTL_S:
            cache["name"] = _site_name(app)
            cache["at"] = stamp
        return {"id": cache["id"], "name": cache["name"], "product": product, "version": settings.SW_VERSION}

    return identity


def _site_name(app: Any) -> str | None:
    from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel

    factory = getattr(app.state, "session_factory", None)
    if factory is None:
        return None
    try:
        with factory() as db:
            row = db.query(GatewaySettingsModel).first()
            return (row.site_name or None) if row is not None else None
    except Exception:  # noqa: BLE001 -- a name the gateway cannot read is sent as null
        return None


# ---- heartbeat ------------------------------------------------------------------------------


def _guard(read: Callable[[], Any]) -> Any:
    try:
        return read()
    except Exception:  # noqa: BLE001 -- one failed reading costs only its own field
        log.debug("Connector heartbeat reading failed", exc_info=True)
        return None


def _heartbeat(app: Any) -> Callable[[], dict[str, Any]]:
    def nodes() -> dict[str, int]:
        registry = app.state.node_registry
        return {"total": registry.count(), "online": registry.count_online()}

    def alarms() -> dict[str, Any]:
        return dict(app.state.alarms_diag_views.counts())

    def health() -> dict[str, Any]:
        registry = app.state.health_registry
        return {
            "state": registry.rollup(),
            "non_ok": [
                {"component": h.component, "state": h.state, "reason": h.reason}
                for h in registry.non_ok_components()
                if h.component != "connector"
            ],
        }

    def heartbeat() -> dict[str, Any]:
        return {"nodes": _guard(nodes), "alarms": _guard(alarms), "health": _guard(health)}

    return heartbeat


# ---- alarms ---------------------------------------------------------------------------------


class _Severity:
    """An alarm's tier, or None when it cannot be worked out, logged once per alarm.

    A connector event with ``severity: null`` costs a receiver less than a missing one: a lost
    raise or clear leaves the alarm open there for good.
    """

    _MAX_LOGGED = 1024

    def __init__(self) -> None:
        self._logged: set[str] = set()

    def __call__(self, alarm: Any) -> str | None:
        try:
            return occurrence_severity(alarm)
        except Exception:
            key = str(alarm.id)
            if key not in self._logged:
                if len(self._logged) >= self._MAX_LOGGED:
                    self._logged.clear()
                self._logged.add(key)
                log.exception("Connector could not classify alarm %s; it is sent with severity null", key)
            return None


_severity = _Severity()


def alarm_record(alarm: Any, store: Any) -> dict[str, Any]:
    """The connector's record of ``alarm``: the fields every outward wire shares, under the
    connector's own names (``uuid``), with the device's name."""
    from src.core.devices.node_queries import resolve_device_identity

    record = shared_alarm_record(alarm, _severity(alarm))
    record["uuid"] = record.pop("alarm_uuid")
    record["device_name"] = _guard(lambda: resolve_device_identity(store, alarm.node_id)[1])
    return record


def _alarm_listener(service: ConnectorService, store: Any) -> Callable[[str, Any], None]:
    def on_transition(event_type: str, alarm: Any) -> None:
        transition = _TRANSITIONS.get(event_type)
        if transition is not None and service.settings.enabled:
            service.on_alarm(transition, alarm_record(alarm, store))

    return on_transition


def _open_alarms(app: Any) -> list[dict[str, Any]]:
    registry = getattr(app.state, "alarm_registry", None)
    if registry is None:
        return []
    store = getattr(app.state, "store", None)
    return [
        alarm_record(alarm, store)
        for manager in list(registry.all_managers().values())
        for alarm in list(manager.active_alarms.values())
        if not alarm.returned_to_normal
    ]
