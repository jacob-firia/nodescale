# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Structured-channel observers for the four in-memory rings/repos.

Each emitter subscribes to its source's append hook and emits one JSON log
line per record on a typed logger name. Failures inside the emitter are
swallowed (logged at DEBUG via the ``logging.ring_emitters`` logger) so a
crashing emitter never bubbles into the producer's hot path.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.observability.severity import Severity
from src.core.observability.use_cases.event_kind import CommandStatus, EventKind
from src.core.observability.use_cases.source_taxonomy import SourceKind
from src.infrastructure.logging.envelope_loggers import (
    audit_action_to_logger_name,
    error_code_to_logger_name,
    event_kind_to_logger_name,
)

if TYPE_CHECKING:
    from src.core.devices.use_cases.commands.command import Command
    from src.core.observability.error_record import ErrorRecord
    from src.core.observability.use_cases.device_event import DeviceEvent

__all__ = [
    "AuditLogEmitter",
    "CommandLifecycleEmitter",
    "DeviceEventEmitter",
    "ErrorStoreEmitter",
]

_STATUS_LEVEL = {
    CommandStatus.PENDING: logging.DEBUG,
    CommandStatus.IN_PROGRESS: logging.DEBUG,
    CommandStatus.COMPLETED: logging.INFO,
    CommandStatus.CANCELLED: logging.INFO,
    CommandStatus.PARTIAL: logging.WARNING,
    CommandStatus.FAILED: logging.WARNING,
}

_INTERNAL_LOG = logging.getLogger("logging.ring_emitters")


def _severity_to_level(severity: Severity) -> int:
    if severity in (Severity.HIGH, Severity.CRITICAL):
        return logging.ERROR
    return logging.WARNING


class ErrorStoreEmitter:
    """Observer that emits a structured ``error.<code>`` line per ErrorStore record."""

    def on_error_recorded(self, record: ErrorRecord | None) -> None:
        try:
            if record is None:
                return
            logger_name = error_code_to_logger_name(record.error_code)
            payload: dict = {
                "component": record.component,
                "severity": record.severity.name,
                "message": record.message,
            }
            if record.request_id:
                payload["request_id"] = record.request_id
            if record.context:
                payload["context"] = record.context
            logging.getLogger(logger_name).log(_severity_to_level(record.severity), payload)
        except Exception as exc:  # noqa: BLE001 — emitter must never raise
            _INTERNAL_LOG.debug("ErrorStoreEmitter failed: %s", type(exc).__name__)


class AuditLogEmitter:
    """Observer for AuditLogRepository writes. One ``audit.<action>`` line per row."""

    def on_audit_written(
        self,
        *,
        action: str,
        target: str,
        user: str,
        details: dict,
    ) -> None:
        try:
            logger_name = audit_action_to_logger_name(action)
            payload = {
                "action": action,
                "target": target,
                "user": user,
                "details": details,
            }
            logging.getLogger(logger_name).info(payload)
        except Exception as exc:  # noqa: BLE001 — emitter must never raise
            _INTERNAL_LOG.debug("AuditLogEmitter failed: %s", type(exc).__name__)


class CommandLifecycleEmitter:
    """Observer for CommandRing status transitions.

    Emits one log line per ``(prev_status -> new_status)`` change on either
    ``audit.command_lifecycle`` (OPERATOR-sourced) or ``event.command_lifecycle``
    (anything else). Level driven by the terminal status.
    """

    def on_status_change(
        self,
        command: Command,
        prev_status: CommandStatus | None,
        new_status: CommandStatus,
    ) -> None:
        try:
            pillar = "audit" if command.source_kind is SourceKind.OPERATOR else "event"
            payload: dict = {
                "command_id": str(command.command_id),
                "kind": command.kind.value,
                "status": new_status.value,
                "prev_status": prev_status.value if prev_status else None,
                "source_kind": command.source_kind.value,
                "source_subsystem": (
                    command.source_subsystem.value
                    if hasattr(command.source_subsystem, "value")
                    else command.source_subsystem
                ),
                "source_actor": command.source_actor,
                "client_ip": command.client_ip,
                "auth_source": command.auth_source,
                "target_set": list(command.target_set),
            }
            if getattr(command, "message", None):
                payload["error_message"] = command.message
            logging.getLogger(f"{pillar}.command_lifecycle").log(_STATUS_LEVEL[new_status], payload)
        except Exception as exc:  # noqa: BLE001 — emitter must never raise
            _INTERNAL_LOG.debug("CommandLifecycleEmitter failed: %s", type(exc).__name__)


class DeviceEventEmitter:
    """Observer for the DeviceEventRing.

    Maps each ``DeviceEvent`` to a structured log line on
    ``audit.*`` / ``event.*`` / ``error.*`` per the routing table in
    :mod:`src.infrastructure.logging.envelope_loggers`. Suppressed events
    (``REPORTED_CHANGE``) emit nothing — they roll into ``telemetry.sync_stats``.

    The device-event log itself is in memory; these lines are its lasting
    record.
    """

    def on_device_event(self, event: DeviceEvent) -> None:
        try:
            logger_name = event_kind_to_logger_name(event.event_kind, event.source_kind)
            if logger_name is None:
                return  # suppressed
            level = self._level_for(event)
            payload: dict = {
                "device_id": event.device_id,
                "source_kind": event.source_kind.value,
                "source_subsystem": (
                    event.source_subsystem.value if hasattr(event.source_subsystem, "value") else event.source_subsystem
                ),
                "outcome": event.outcome.value,
            }
            if event.request_id is not None:
                payload["request_id"] = event.request_id
            if event.source_actor is not None:
                payload["source_actor"] = event.source_actor
            if event.client_ip is not None:
                payload["client_ip"] = event.client_ip
            if event.auth_source is not None:
                payload["auth_source"] = event.auth_source
            if event.feature_set is not None:
                payload["feature_set"] = event.feature_set
            if event.property_name is not None:
                payload["property_name"] = event.property_name
            if event.value is not None:
                payload["value"] = event.value
            if event.previous_value is not None:
                payload["previous_value"] = event.previous_value
            if event.message:
                payload["message"] = event.message
            logging.getLogger(logger_name).log(level, payload)
        except Exception as exc:  # noqa: BLE001 — emitter must never raise
            _INTERNAL_LOG.debug("DeviceEventEmitter failed: %s", type(exc).__name__)

    @staticmethod
    def _level_for(event: DeviceEvent) -> int:
        if event.event_kind is EventKind.COMMAND_FAILED:
            return logging.ERROR
        if event.event_kind is EventKind.PROPERTY_ERROR:
            return logging.WARNING
        # Steady-state property lifecycle is high-volume and rolls into
        # telemetry.sync_stats; emit at DEBUG so it doesn't ship to cloud
        # by default but stays available locally.
        if event.event_kind in (
            EventKind.PROPERTY_SENT,
            EventKind.PROPERTY_SYNCED,
        ):
            return logging.DEBUG
        return logging.INFO
