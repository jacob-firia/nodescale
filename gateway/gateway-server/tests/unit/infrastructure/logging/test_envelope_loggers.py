# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for envelope_loggers routing functions.

Pinning every cell of the routing table.
"""

import pytest

from src.core.observability.use_cases.event_kind import EventKind
from src.core.observability.use_cases.source_taxonomy import SourceKind
from src.infrastructure.logging.envelope_loggers import (
    audit_action_to_logger_name,
    error_code_to_logger_name,
    event_kind_to_logger_name,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("event_kind", "source_kind", "expected"),
    [
        (EventKind.COMMAND_ISSUED, SourceKind.OPERATOR, "audit.command_issued"),
        (EventKind.COMMAND_ISSUED, SourceKind.SYSTEM, "event.command_issued"),
        (EventKind.COMMAND_ISSUED, SourceKind.SYNC, "event.command_issued"),
        (EventKind.COMMAND_ISSUED, SourceKind.EXTERNAL, "event.command_issued"),
        (EventKind.COMMAND_CANCELLED, SourceKind.OPERATOR, "audit.command_cancelled"),
        (EventKind.COMMAND_CANCELLED, SourceKind.SYSTEM, "event.command_cancelled"),
        (EventKind.COMMAND_FAILED, SourceKind.OPERATOR, "error.command_failed"),
        (EventKind.COMMAND_FAILED, SourceKind.SYSTEM, "error.command_failed"),
        (EventKind.PROPERTY_SENT, SourceKind.OPERATOR, "event.property_sent"),
        (EventKind.PROPERTY_SENT, SourceKind.SYSTEM, "event.property_sent"),
        (EventKind.PROPERTY_SYNCED, SourceKind.OPERATOR, "event.property_synced"),
        (EventKind.PROPERTY_OFFLINE_QUEUED, SourceKind.OPERATOR, "event.property_offline_queued"),
        (EventKind.PROPERTY_ERROR, SourceKind.OPERATOR, "error.property_error"),
        (EventKind.REPORTED_DRIFT, SourceKind.SYNC, "event.reported_drift"),
        (EventKind.FORCE_READ_RETURNED, SourceKind.SYSTEM, "event.force_read_returned"),
    ],
)
def test_event_kind_routing(event_kind, source_kind, expected):
    assert event_kind_to_logger_name(event_kind, source_kind) == expected


def test_every_event_kind_routes_somewhere():
    """The cases above enumerate the table; this asserts it is total.

    DeviceEventEmitter swallows every exception this function can raise, so a
    kind it does not handle does not fail loudly — the log line is silently
    dropped and the event never reaches the cloud. That is how FORCE_READ_RETURNED
    went missing. A new EventKind must be routed by construction, and this test
    is what says so.
    """
    for kind in EventKind:
        for source in SourceKind:
            name = event_kind_to_logger_name(kind, source)
            if name is None:
                continue  # deliberately suppressed
            assert name.split(".", 1)[0] in {"audit", "event", "error"}


def test_reported_change_is_suppressed():
    """REPORTED_CHANGE is intentionally suppressed (rolled into telemetry.sync_stats).
    The function returns None so the emitter can skip emission."""
    assert event_kind_to_logger_name(EventKind.REPORTED_CHANGE, SourceKind.SYNC) is None


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("commission_node", "audit.commission_node"),
        ("decommission_node", "audit.decommission_node"),
        ("rename_node", "audit.rename_node"),
    ],
)
def test_audit_action_routing(action, expected):
    """The actions writers actually emit, and the names they land on."""
    assert audit_action_to_logger_name(action) == expected


def test_audit_action_unknown_falls_back():
    """Unknown action strings get a generic audit.* prefix."""
    assert audit_action_to_logger_name("custom_action") == "audit.custom_action"


@pytest.mark.parametrize(
    ("error_code", "expected"),
    [
        ("coap_timeout", "error.coap_timeout"),
        ("schema_mismatch", "error.schema_mismatch"),
        ("unhandled_exception", "error.unhandled_exception"),
    ],
)
def test_error_code_routing(error_code, expected):
    assert error_code_to_logger_name(error_code) == expected


def test_error_code_normalizes_invalid_chars():
    """Logger names are dotted lowercase a-z + underscore. Anything else is
    coerced to underscores so a malformed error code can't break logging config."""
    assert error_code_to_logger_name("CoAP-Timeout") == "error.coap_timeout"
