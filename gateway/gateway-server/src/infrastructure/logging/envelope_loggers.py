# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Single source of truth for envelope-type → logger-name routing.

These pure functions translate domain enums (EventKind, SourceKind) and string
identifiers (audit action, error code) into the logger names that the cloud
filters on (`audit.*`, `event.*`, `error.*`).
"""

from __future__ import annotations

import re

from src.core.observability.use_cases.event_kind import EventKind
from src.core.observability.use_cases.source_taxonomy import SourceKind

__all__ = [
    "audit_action_to_logger_name",
    "error_code_to_logger_name",
    "event_kind_to_logger_name",
]

_NAME_SANITIZER = re.compile(r"[^a-z0-9_]+")

# Only operator-initiated command intents surface under audit.*; property
# lifecycle events (sync state transitions) are always event.* regardless
# of the originating source.
_AUDIT_ELIGIBLE_KINDS = frozenset({EventKind.COMMAND_ISSUED, EventKind.COMMAND_CANCELLED})


def event_kind_to_logger_name(event_kind: EventKind, source_kind: SourceKind) -> str | None:
    """Return the logger name for a DeviceEvent, or None if the kind is suppressed
    (rolled into a periodic telemetry envelope instead)."""
    if event_kind is EventKind.REPORTED_CHANGE:
        return None  # suppressed — see telemetry.sync_stats

    if event_kind is EventKind.COMMAND_FAILED:
        return "error.command_failed"
    if event_kind is EventKind.PROPERTY_ERROR:
        return "error.property_error"

    pillar = "audit" if (source_kind is SourceKind.OPERATOR and event_kind in _AUDIT_ELIGIBLE_KINDS) else "event"

    # The enum value is the suffix, derived rather than listed: a table of kinds
    # would add no information and one failure mode — a kind missing from it
    # would raise KeyError, and DeviceEventEmitter swallows every exception, so
    # the line would be dropped with nothing said. Deriving the name means a new
    # kind is routed the moment it is defined.
    return f"{pillar}.{event_kind.value}"


def audit_action_to_logger_name(action: str) -> str:
    """Return the logger name for an AuditLogRepository row.

    Every action gets `audit.<sanitized_action>`, with no table of prettier
    names in front: the actions writers emit are ``commission_node``,
    ``decommission_node``, ``rename_node`` and friends, and each reads
    well as it is.
    """
    sanitized = _NAME_SANITIZER.sub("_", action.lower()).strip("_")
    return f"audit.{sanitized}"


def error_code_to_logger_name(error_code: str) -> str:
    """Return the logger name for an ErrorStore record."""
    sanitized = _NAME_SANITIZER.sub("_", error_code.lower()).strip("_")
    return f"error.{sanitized}"
